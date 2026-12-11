"""Durable Concordia registry + frame store (SQLite, stdlib only).

One database file holds:
- ``sources``  : the durable registry. A worker may die; the registry,
  the identity and the history survive a process restart.
- ``epochs``   : every epoch transition with its reason.
- ``samples``  : frame store indexed by (source_id, epoch, media_time_us),
  payload stored as blob, addressed by FrameCursor.
- ``gaps``     : explicit holes (drops, discontinuities, evictions).

Eviction is bounded per source (max frames and/or max bytes, oldest
first) and always leaves an explicit gap record plus a watermark, so a
reader can tell "evicted" from "never existed".
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid

from .model import (AdmissionState, Discontinuity, FrameCursor, Gap, Health,
                    MediaSample, SourceRef, format_hash)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
  source_id TEXT PRIMARY KEY,
  logical_name TEXT UNIQUE NOT NULL,
  epoch INTEGER NOT NULL,
  clock_domain TEXT NOT NULL,
  format_hash TEXT NOT NULL,
  essence_set TEXT NOT NULL,
  transport TEXT NOT NULL,
  redundant_legs TEXT NOT NULL DEFAULT '[]',
  admission_state TEXT NOT NULL,
  health TEXT NOT NULL,
  jitter_us REAL,
  last_seen_wall_us INTEGER,
  evicted_up_to_media_time_us INTEGER,
  created_wall_us INTEGER NOT NULL,
  updated_wall_us INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS epochs (
  source_id TEXT NOT NULL, epoch INTEGER NOT NULL,
  reason TEXT NOT NULL, format_hash TEXT NOT NULL,
  started_wall_us INTEGER NOT NULL,
  PRIMARY KEY (source_id, epoch)
);
CREATE TABLE IF NOT EXISTS samples (
  source_id TEXT NOT NULL, epoch INTEGER NOT NULL,
  media_time_us INTEGER NOT NULL, sequence INTEGER NOT NULL,
  duration_us INTEGER NOT NULL, format_hash TEXT NOT NULL,
  discontinuity TEXT NOT NULL, payload BLOB NOT NULL,
  payload_sha256 TEXT NOT NULL, arrival_wall_us INTEGER NOT NULL,
  PRIMARY KEY (source_id, epoch, media_time_us)
);
CREATE INDEX IF NOT EXISTS idx_samples_seq ON samples(source_id, epoch, sequence);
CREATE TABLE IF NOT EXISTS gaps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT NOT NULL, epoch INTEGER NOT NULL,
  after_sequence INTEGER NOT NULL, missing_count INTEGER NOT NULL,
  media_time_us INTEGER NOT NULL, reason TEXT NOT NULL
);
"""


def _now_us() -> int:
    return int(time.time() * 1_000_000)


class ConcordiaStore:
    def __init__(self, db_path: str, max_frames_per_source: int = 0,
                 max_bytes_per_source: int = 0):
        """max_* = 0 means unbounded (tests set explicit bounds)."""
        self.db_path = db_path
        self.max_frames = max_frames_per_source
        self.max_bytes = max_bytes_per_source
        self.db = sqlite3.connect(db_path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        # NORMAL: durable across process restart (the Concordia contract);
        # only an OS crash can lose the last transactions. FULL would
        # fsync per frame and cap ingest far below broadcast rates.
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(_SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # -- registry ---------------------------------------------------------
    def register_source(self, logical_name: str, clock_domain: str,
                        essence_set: dict, transport: str,
                        redundant_legs: list | None = None) -> SourceRef:
        """Idempotent by logical_name: re-registering the same source from
        another worker/port/protocol returns the SAME source_id. A format
        change bumps the epoch instead of minting a new identity."""
        fh = format_hash(essence_set)
        row = self.db.execute(
            "SELECT * FROM sources WHERE logical_name=?", (logical_name,)
        ).fetchone()
        now = _now_us()
        if row is None:
            sid = uuid.uuid4().hex
            self.db.execute(
                "INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, logical_name, 0, clock_domain, fh,
                 json.dumps(essence_set, sort_keys=True), transport,
                 json.dumps(redundant_legs or []),
                 AdmissionState.ADMITTED.value, Health.UNKNOWN.value,
                 None, now, None, now, now))
            self.db.execute("INSERT INTO epochs VALUES (?,?,?,?,?)",
                            (sid, 0, "initial", fh, now))
            self.db.commit()
            return self.get_source(sid)
        sid = row["source_id"]
        if row["format_hash"] != fh:
            self._bump_epoch(sid, Discontinuity.FORMAT_CHANGE.value,
                             essence_set, fh)
        self.db.execute(
            "UPDATE sources SET transport=?, clock_domain=?, "
            "admission_state=?, updated_wall_us=? WHERE source_id=?",
            (transport, clock_domain, AdmissionState.ADMITTED.value, now, sid))
        self.db.commit()
        return self.get_source(sid)

    def _bump_epoch(self, source_id: str, reason: str,
                    essence_set: dict | None = None,
                    fh: str | None = None) -> int:
        row = self.db.execute("SELECT epoch, format_hash, essence_set "
                              "FROM sources WHERE source_id=?",
                              (source_id,)).fetchone()
        new_epoch = row["epoch"] + 1
        fh = fh or row["format_hash"]
        essence = json.dumps(essence_set, sort_keys=True) if essence_set \
            else row["essence_set"]
        self.db.execute(
            "UPDATE sources SET epoch=?, format_hash=?, essence_set=?, "
            "updated_wall_us=? WHERE source_id=?",
            (new_epoch, fh, essence, _now_us(), source_id))
        self.db.execute("INSERT INTO epochs VALUES (?,?,?,?,?)",
                        (source_id, new_epoch, reason, fh, _now_us()))
        self.db.commit()
        return new_epoch

    def bump_epoch(self, source_id: str, reason: Discontinuity) -> int:
        """Non-reconcilable discontinuity: new epoch, same identity."""
        return self._bump_epoch(source_id, reason.value)

    def get_source(self, source_id: str) -> SourceRef | None:
        row = self.db.execute("SELECT * FROM sources WHERE source_id=?",
                              (source_id,)).fetchone()
        return self._row_to_ref(row) if row else None

    def get_by_name(self, logical_name: str) -> SourceRef | None:
        row = self.db.execute("SELECT * FROM sources WHERE logical_name=?",
                              (logical_name,)).fetchone()
        return self._row_to_ref(row) if row else None

    def list_sources(self) -> list[SourceRef]:
        return [self._row_to_ref(r) for r in
                self.db.execute("SELECT * FROM sources ORDER BY logical_name")]

    @staticmethod
    def _row_to_ref(row: sqlite3.Row) -> SourceRef:
        return SourceRef(
            source_id=row["source_id"], logical_name=row["logical_name"],
            epoch=row["epoch"], clock_domain=row["clock_domain"],
            format_hash=row["format_hash"],
            essence_set=json.loads(row["essence_set"]),
            transport=row["transport"],
            redundant_legs=json.loads(row["redundant_legs"]),
            admission_state=AdmissionState(row["admission_state"]),
            health=Health(row["health"]))

    def epoch_history(self, source_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT epoch, reason, format_hash, started_wall_us FROM epochs "
            "WHERE source_id=? ORDER BY epoch", (source_id,))]

    def update_health(self, source_id: str, health: Health,
                      jitter_us: float | None = None,
                      admission: AdmissionState | None = None) -> None:
        self.db.execute(
            "UPDATE sources SET health=?, jitter_us=?, last_seen_wall_us=?, "
            "admission_state=COALESCE(?, admission_state), updated_wall_us=? "
            "WHERE source_id=?",
            (health.value, jitter_us, _now_us(),
             admission.value if admission else None, _now_us(), source_id))
        self.db.commit()

    # -- frame store ------------------------------------------------------
    def put_sample(self, sample: MediaSample, payload: bytes) -> MediaSample:
        """Store one sample; returns it with locator/hash filled.
        Duplicate (source, epoch, media_time) is rejected, not overwritten."""
        sha = hashlib.sha256(payload).hexdigest()
        try:
            self.db.execute(
                "INSERT INTO samples VALUES (?,?,?,?,?,?,?,?,?,?)",
                (sample.source_id, sample.epoch, sample.media_time_us,
                 sample.sequence, sample.duration_us, sample.format_hash,
                 sample.discontinuity.value, payload, sha,
                 sample.arrival_wall_us))
        except sqlite3.IntegrityError as e:
            raise ValueError(
                f"duplicate sample {sample.cursor().to_dict()}") from e
        self.db.commit()
        sample.payload_sha256 = sha
        sample.payload_bytes = len(payload)
        sample.payload_locator = (
            f"sqlite://samples/{sample.source_id}/{sample.epoch}/"
            f"{sample.media_time_us}")
        self._evict(sample.source_id)
        return sample

    def get_sample(self, cursor: FrameCursor) -> tuple[MediaSample, bytes] | None:
        row = self.db.execute(
            "SELECT * FROM samples WHERE source_id=? AND epoch=? "
            "AND media_time_us=?",
            (cursor.source_id, cursor.epoch, cursor.media_time_us)).fetchone()
        return self._row_to_sample(row) if row else None

    def read_range(self, source_id: str, epoch: int, from_us: int,
                   to_us: int) -> list[tuple[MediaSample, bytes]]:
        rows = self.db.execute(
            "SELECT * FROM samples WHERE source_id=? AND epoch=? "
            "AND media_time_us BETWEEN ? AND ? ORDER BY media_time_us",
            (source_id, epoch, from_us, to_us))
        return [self._row_to_sample(r) for r in rows]

    def next_cursor(self, cursor: FrameCursor) -> FrameCursor | None:
        row = self.db.execute(
            "SELECT media_time_us FROM samples WHERE source_id=? AND epoch=? "
            "AND media_time_us>? ORDER BY media_time_us LIMIT 1",
            (cursor.source_id, cursor.epoch, cursor.media_time_us)).fetchone()
        return FrameCursor(cursor.source_id, cursor.epoch,
                           row["media_time_us"]) if row else None

    def count_samples(self, source_id: str, epoch: int | None = None) -> int:
        if epoch is None:
            return self.db.execute(
                "SELECT COUNT(*) c FROM samples WHERE source_id=?",
                (source_id,)).fetchone()["c"]
        return self.db.execute(
            "SELECT COUNT(*) c FROM samples WHERE source_id=? AND epoch=?",
            (source_id, epoch)).fetchone()["c"]

    @staticmethod
    def _row_to_sample(row: sqlite3.Row) -> tuple[MediaSample, bytes]:
        payload = bytes(row["payload"])
        s = MediaSample(
            source_id=row["source_id"], epoch=row["epoch"],
            media_time_us=row["media_time_us"], sequence=row["sequence"],
            duration_us=row["duration_us"], format_hash=row["format_hash"],
            discontinuity=Discontinuity(row["discontinuity"]),
            payload_locator=(f"sqlite://samples/{row['source_id']}/"
                             f"{row['epoch']}/{row['media_time_us']}"),
            payload_sha256=row["payload_sha256"],
            payload_bytes=len(payload),
            arrival_wall_us=row["arrival_wall_us"])
        return s, payload

    # -- gaps / eviction --------------------------------------------------
    def record_gap(self, gap: Gap) -> None:
        self.db.execute(
            "INSERT INTO gaps (source_id, epoch, after_sequence, "
            "missing_count, media_time_us, reason) VALUES (?,?,?,?,?,?)",
            (gap.source_id, gap.epoch, gap.after_sequence, gap.missing_count,
             gap.media_time_us, gap.reason))
        self.db.commit()

    def gaps(self, source_id: str, epoch: int | None = None) -> list[Gap]:
        q = "SELECT * FROM gaps WHERE source_id=?"
        args: list = [source_id]
        if epoch is not None:
            q += " AND epoch=?"
            args.append(epoch)
        return [Gap(r["source_id"], r["epoch"], r["after_sequence"],
                    r["missing_count"], r["media_time_us"], r["reason"])
                for r in self.db.execute(q + " ORDER BY id", args)]

    def detect_sequence_gaps(self, source_id: str, epoch: int) -> list[Gap]:
        """Derive explicit gaps from stored sequences (audit path; the
        gateway also records gaps live as they happen)."""
        rows = list(self.db.execute(
            "SELECT sequence, media_time_us, duration_us FROM samples "
            "WHERE source_id=? AND epoch=? ORDER BY sequence",
            (source_id, epoch)))
        out = []
        for prev, cur in zip(rows, rows[1:]):
            missing = cur["sequence"] - prev["sequence"] - 1
            if missing > 0:
                out.append(Gap(source_id, epoch, prev["sequence"], missing,
                               prev["media_time_us"] + prev["duration_us"],
                               "sequence_skip"))
        return out

    def _evict(self, source_id: str) -> int:
        """Bounded eviction, oldest first, across epochs. Leaves a gap
        record + watermark; returns number evicted."""
        evicted = 0
        while True:
            row = self.db.execute(
                "SELECT COUNT(*) c, COALESCE(SUM(LENGTH(payload)),0) b "
                "FROM samples WHERE source_id=?", (source_id,)).fetchone()
            over_frames = self.max_frames and row["c"] > self.max_frames
            over_bytes = self.max_bytes and row["b"] > self.max_bytes
            if not (over_frames or over_bytes):
                return evicted
            victim = self.db.execute(
                "SELECT epoch, media_time_us, sequence FROM samples "
                "WHERE source_id=? ORDER BY epoch, media_time_us LIMIT 1",
                (source_id,)).fetchone()
            self.db.execute(
                "DELETE FROM samples WHERE source_id=? AND epoch=? "
                "AND media_time_us=?",
                (source_id, victim["epoch"], victim["media_time_us"]))
            self.db.execute(
                "UPDATE sources SET evicted_up_to_media_time_us=? "
                "WHERE source_id=?", (victim["media_time_us"], source_id))
            self.db.execute(
                "INSERT INTO gaps (source_id, epoch, after_sequence, "
                "missing_count, media_time_us, reason) VALUES (?,?,?,?,?,?)",
                (source_id, victim["epoch"], victim["sequence"] - 1, 1,
                 victim["media_time_us"], "eviction"))
            self.db.commit()
            evicted += 1
