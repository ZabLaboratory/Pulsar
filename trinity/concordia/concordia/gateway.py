"""Concordia gateways: transport in, durable identity + samples out.

MVP gateway: SRT (real, via ffmpeg/libsrt listener) carrying MPEG-TS.
The TS/PES parser here extracts video access units with their real PTS
(90 kHz) -- timestamps are measured from the stream, never synthesized.
SDI / NDI / ST 2110 / PTP hardware gateways are out of MVP scope: they
need hardware and must not be simulated (see docs/trinity/concordia-mvp.md).

Backpressure: a bounded queue sits between the transport reader and the
frame-store writer. When full, samples are dropped *explicitly* --
counted and recorded as gaps -- never silently, never unbounded memory.
"""
from __future__ import annotations

import queue
import statistics
import subprocess
import threading
import time
from dataclasses import dataclass, field

from .model import (AdmissionState, Discontinuity, Gap, Health, MediaSample)
from .store import ConcordiaStore

TS_PACKET = 188


@dataclass
class AccessUnit:
    pts_us: int
    payload: bytes
    pid: int
    ts_discontinuity: bool = False
    arrival_us: int = 0  # monotonic arrival, stamped by the reader thread


class TsPesParser:
    """Minimal MPEG-TS -> video PES access units with PTS.

    Handles PAT/PMT-agnostic PES reassembly: video stream_ids 0xE0-0xEF.
    Tracks per-PID continuity counters; a break flags the next AU.
    """

    def __init__(self):
        self._buf = bytearray()
        self._cc: dict[int, int] = {}
        self._cur: dict[int, dict] = {}   # pid -> {pts_us, data, disc}
        self._pending_disc: set[int] = set()

    def feed(self, data: bytes) -> list[AccessUnit]:
        self._buf += data
        out: list[AccessUnit] = []
        while len(self._buf) >= TS_PACKET:
            if self._buf[0] != 0x47:  # resync
                idx = self._buf.find(b"\x47", 1)
                if idx < 0:
                    self._buf.clear()
                    break
                del self._buf[:idx]
                continue
            pkt = bytes(self._buf[:TS_PACKET])
            del self._buf[:TS_PACKET]
            out += self._packet(pkt)
        return out

    def flush(self) -> list[AccessUnit]:
        out = []
        for pid, cur in list(self._cur.items()):
            if cur["data"]:
                out.append(AccessUnit(cur["pts_us"], bytes(cur["data"]),
                                      pid, cur["disc"]))
        self._cur.clear()
        return out

    def _packet(self, pkt: bytes) -> list[AccessUnit]:
        pusi = bool(pkt[1] & 0x40)
        pid = ((pkt[1] & 0x1F) << 8) | pkt[2]
        afc = (pkt[3] >> 4) & 0x3
        cc = pkt[3] & 0x0F
        off = 4
        if afc in (2, 3):
            off += 1 + pkt[4]
            if pkt[4] >= 1 and (pkt[5] & 0x80):
                self._pending_disc.add(pid)
        if afc == 2 or off >= TS_PACKET:
            return []
        payload = pkt[off:]
        if pid in self._cc and afc in (1, 3):
            expected = (self._cc[pid] + 1) & 0x0F
            if cc != expected and cc != self._cc[pid]:
                self._pending_disc.add(pid)
        if afc in (1, 3):
            self._cc[pid] = cc
        out: list[AccessUnit] = []
        if pusi and payload[:3] == b"\x00\x00\x01":
            stream_id = payload[3]
            if pid in self._cur and self._cur[pid]["data"]:
                cur = self._cur.pop(pid)
                out.append(AccessUnit(cur["pts_us"], bytes(cur["data"]),
                                      pid, cur["disc"]))
            if 0xE0 <= stream_id <= 0xEF:  # video PES
                pts_us = self._pes_pts(payload)
                header_len = 9 + payload[8] if len(payload) > 8 else len(payload)
                self._cur[pid] = {
                    "pts_us": pts_us if pts_us is not None else -1,
                    "data": bytearray(payload[header_len:]),
                    "disc": pid in self._pending_disc,
                }
                self._pending_disc.discard(pid)
            return out
        if pid in self._cur:
            self._cur[pid]["data"] += payload
        return out

    @staticmethod
    def _pes_pts(p: bytes) -> int | None:
        if len(p) < 14 or not (p[7] & 0x80):  # PTS_DTS flags
            return None
        b = p[9:14]
        pts = (((b[0] >> 1) & 0x7) << 30) | (b[1] << 22) | \
              (((b[2] >> 1) & 0x7F) << 15) | (b[3] << 7) | ((b[4] >> 1) & 0x7F)
        return pts * 1_000_000 // 90_000


class BoundedIngestQueue:
    """Backpressure point: put() never blocks the transport reader and
    never grows unbounded; overflow is an explicit, counted drop."""

    def __init__(self, maxsize: int):
        self.q: queue.Queue = queue.Queue(maxsize=maxsize)
        self.dropped = 0

    def put(self, item) -> bool:
        try:
            self.q.put_nowait(item)
            return True
        except queue.Full:
            self.dropped += 1
            return False

    def get(self, timeout: float):
        return self.q.get(timeout=timeout)


@dataclass
class IngestStats:
    received: int = 0
    stored: int = 0
    dropped_backpressure: int = 0
    gaps_recorded: int = 0
    epoch_bumps: int = 0
    deltas_us: list = field(default_factory=list)
    first_media_us: int | None = None
    last_media_us: int | None = None
    first_arrival_us: int | None = None
    last_arrival_us: int | None = None

    def summary(self) -> dict:
        d = self.deltas_us
        media_span = (self.last_media_us - self.first_media_us) \
            if self.first_media_us is not None else 0
        wall_span = (self.last_arrival_us - self.first_arrival_us) \
            if self.first_arrival_us is not None else 0
        return {
            "received": self.received, "stored": self.stored,
            "dropped_backpressure": self.dropped_backpressure,
            "gaps_recorded": self.gaps_recorded,
            "epoch_bumps": self.epoch_bumps,
            "media_span_us": media_span, "wall_span_us": wall_span,
            "drift_us": media_span - wall_span,
            "delta_mean_us": statistics.fmean(d) if d else None,
            "delta_min_us": min(d) if d else None,
            "delta_max_us": max(d) if d else None,
            "delta_std_us": statistics.pstdev(d) if len(d) > 1 else 0.0,
            "monotonic": all(x > 0 for x in d),
        }


class FfmpegGateway:
    """SRT listener gateway. One logical source per gateway instance;
    identity comes from the registry, not from the port."""

    def __init__(self, store: ConcordiaStore, logical_name: str,
                 essence_set: dict, nominal_duration_us: int = 33_333,
                 jump_threshold_us: int = 1_000_000, queue_max: int = 512,
                 allowed_codecs: tuple = ("h264", "hevc")):
        self.store = store
        self.logical_name = logical_name
        self.essence_set = essence_set
        self.nominal_duration_us = nominal_duration_us
        self.jump_threshold_us = jump_threshold_us
        self.queue = BoundedIngestQueue(queue_max)
        self.allowed_codecs = allowed_codecs
        self.stats = IngestStats()

    clock_domain = "mpegts-pts-90k"

    def _admit(self, transport: str):
        codec = (self.essence_set.get("video") or {}).get("codec", "")
        ref = self.store.register_source(
            self.logical_name, clock_domain=self.clock_domain,
            essence_set=self.essence_set, transport=transport)
        if codec not in self.allowed_codecs:
            self.store.update_health(ref.source_id, Health.UNKNOWN,
                                     admission=AdmissionState.REJECTED)
            raise ValueError(f"admission refused: codec {codec!r} "
                             f"not in {self.allowed_codecs}")
        return ref

    def ingest_au(self, ref, au: AccessUnit, state: dict) -> None:
        """One access unit -> epoch/gap logic -> frame store."""
        self.stats.received += 1
        now_us = au.arrival_us or int(time.monotonic() * 1_000_000)
        disc = Discontinuity.NONE
        if state.get("origin_pts_us") is None:
            state["origin_pts_us"] = au.pts_us
            state["sequence"] = 0
            state["last_pts_us"] = None
        last = state["last_pts_us"]
        if last is not None:
            delta = au.pts_us - last
            if delta <= 0:
                disc = Discontinuity.TIMESTAMP_REGRESSION
            elif delta > self.jump_threshold_us:
                disc = Discontinuity.TIMESTAMP_JUMP
            elif au.ts_discontinuity:
                disc = Discontinuity.RESYNC
            if disc is not Discontinuity.NONE:
                self.store.record_gap(Gap(
                    ref.source_id, ref.epoch, state["sequence"] - 1, -1,
                    last - state["origin_pts_us"], disc.value))
                self.stats.gaps_recorded += 1
                ref.epoch = self.store.bump_epoch(ref.source_id, disc)
                self.stats.epoch_bumps += 1
                state["origin_pts_us"] = au.pts_us
                state["sequence"] = 0
            else:
                self.stats.deltas_us.append(delta)
                missing = round(delta / self.nominal_duration_us) - 1
                if missing >= 1 and delta > 1.5 * self.nominal_duration_us:
                    self.store.record_gap(Gap(
                        ref.source_id, ref.epoch, state["sequence"] - 1,
                        missing, last - state["origin_pts_us"]
                        + self.nominal_duration_us, "sequence_skip"))
                    self.stats.gaps_recorded += 1
                    state["sequence"] += missing
        media_time = au.pts_us - state["origin_pts_us"]
        sample = MediaSample(
            source_id=ref.source_id, epoch=ref.epoch,
            media_time_us=media_time, sequence=state["sequence"],
            duration_us=self.nominal_duration_us,
            format_hash=ref.format_hash, discontinuity=disc,
            arrival_wall_us=now_us)
        self.store.put_sample(sample, au.payload)
        self.stats.stored += 1
        if self.stats.first_media_us is None:
            self.stats.first_media_us = media_time
            self.stats.first_arrival_us = now_us
        self.stats.last_media_us = media_time
        self.stats.last_arrival_us = now_us
        state["sequence"] += 1
        state["last_pts_us"] = au.pts_us

    def run_srt_listener(self, port: int, max_seconds: float = 30.0,
                         ffmpeg: str = "ffmpeg") -> dict:
        """Listen on SRT, ingest until sender disconnects or timeout.
        NOTE: SRT is UDP; sandboxes that forbid UDP sockets block it
        before any Concordia code runs (measured 2026-12-11)."""
        self.clock_domain = "srt-mpegts-pts-90k"
        transport = f"srt://127.0.0.1:{port}?mode=listener"
        return self._run_listener(
            transport,
            [ffmpeg, "-hide_banner", "-loglevel", "error",
             "-i", f"srt://127.0.0.1:{port}?mode=listener&latency=200000",
             "-map", "0:v:0", "-c", "copy", "-flush_packets", "1", "-f", "mpegts", "pipe:1"],
            max_seconds)

    def run_rtmp_listener(self, port: int, app: str = "live",
                          max_seconds: float = 30.0,
                          ffmpeg: str = "ffmpeg") -> dict:
        """Listen on RTMP (TCP), ingest until sender disconnects."""
        self.clock_domain = "rtmp-mpegts-pts-90k"
        transport = f"rtmp://127.0.0.1:{port}/{app}/{self.logical_name}"
        return self._run_listener(
            transport,
            [ffmpeg, "-hide_banner", "-loglevel", "error",
             "-listen", "1", "-i", transport,
             "-map", "0:v:0", "-c", "copy", "-flush_packets", "1", "-f", "mpegts", "pipe:1"],
            max_seconds)

    def _run_listener(self, transport: str, cmd: list,
                      max_seconds: float) -> dict:
        ref = self._admit(transport)
        if self.store.count_samples(ref.source_id, ref.epoch):
            # Reconnect after a previous session: the hole between the two
            # sessions is unknowable, hence non-reconcilable -> new epoch,
            # same durable identity, explicit gap on the old epoch.
            last = self.store.read_range(ref.source_id, ref.epoch, 0,
                                         1 << 62)[-1][0]
            self.store.record_gap(Gap(ref.source_id, ref.epoch,
                                      last.sequence, -1,
                                      last.media_time_us,
                                      Discontinuity.TRANSPORT_LOSS.value))
            self.stats.gaps_recorded += 1
            ref.epoch = self.store.bump_epoch(
                ref.source_id, Discontinuity.RESYNC)
            self.stats.epoch_bumps += 1
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        parser = TsPesParser()
        state: dict = {}
        deadline = time.monotonic() + max_seconds
        reader_done = threading.Event()

        def reader():
            try:
                while True:
                    chunk = proc.stdout.read(65536)
                    if not chunk:
                        break
                    for au in parser.feed(chunk):
                        au.arrival_us = int(time.monotonic() * 1_000_000)
                        if not self.queue.put(au):
                            self.stats.dropped_backpressure += 1
            finally:
                for au in parser.flush():
                    au.arrival_us = int(time.monotonic() * 1_000_000)
                    self.queue.put(au)
                reader_done.set()

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        try:
            while True:
                try:
                    au = self.queue.get(timeout=0.2)
                    self.ingest_au(ref, au, state)
                except queue.Empty:
                    if reader_done.is_set() and self.queue.q.empty():
                        break
                    if time.monotonic() > deadline:
                        proc.terminate()
                        break
        finally:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        stderr = proc.stderr.read().decode("utf-8", "replace").strip()
        jitter = self.stats.summary()["delta_std_us"]
        health = Health.OK if self.stats.stored and \
            not self.stats.dropped_backpressure else Health.DEGRADED
        if not self.stats.stored:
            health = Health.LOST
        self.store.update_health(
            ref.source_id, health, jitter_us=jitter,
            admission=AdmissionState.ADMITTED if self.stats.stored
            else AdmissionState.LOST)
        out = self.stats.summary()
        out.update({"source_id": ref.source_id, "epoch": ref.epoch,
                    "transport": transport, "ffmpeg_stderr": stderr[:500]})
        return out


# Backwards-readable alias: the SRT gateway is the ffmpeg gateway run in
# SRT listener mode; RTMP is the same gateway in RTMP listener mode.
SrtGateway = FfmpegGateway
RtmpGateway = FfmpegGateway
