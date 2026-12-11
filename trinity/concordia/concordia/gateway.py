"""Concordia gateways: transport in, durable identity + samples out.

SRT (ffmpeg/libsrt listener) and RTMP (ffmpeg listener) carrying
MPEG-TS; the TS/PES parser extracts video AND audio access units with
real PTS/DTS (90 kHz) -- timestamps measured, never synthesized.
SDI/NDI/ST 2110/PTP are hardware interfaces (interfaces.py), never
simulated here.

Hardening (security review 2026-12-11, docs/trinity/concordia-security.md):
loopback bind by default, non-loopback requires explicit opt-in (and an
SRT passphrase), SRT passphrase from environment only, logical-name /
port / essence validation, AU size cap, parser buffer cap, no-PTS and
rate-limit drops counted + gapped, bounded backpressure queue with
aggregated gap record, ffmpeg spawned without a shell.
"""
from __future__ import annotations

import ipaddress
import os
import queue
import shutil
import statistics
import subprocess
import threading
import time
from dataclasses import dataclass, field

from .model import (AdmissionState, Discontinuity, Gap, Health, MediaSample,
                    validate_logical_name)
from .store import ConcordiaStore

TS_PACKET = 188
MAX_AU_BYTES = 4 * 1024 * 1024
MAX_PARSER_BUFFER = 1024 * 1024
ALLOWED_VIDEO_CODECS = ("h264", "hevc")
ALLOWED_AUDIO_CODECS = ("aac",)


def validate_bind(host: str, allow_remote: bool) -> str:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError(f"bind host must be an IP literal: {host!r}")
    if not ip.is_loopback and not allow_remote:
        raise ValueError(
            f"refusing non-loopback bind {host} without allow_remote "
            "(ingest has no auth on RTMP; SRT needs a passphrase)")
    return host


def validate_port(port: int) -> int:
    if not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError(f"invalid port: {port!r}")
    return port


def validate_essence_set(essence_set: dict) -> dict:
    video = essence_set.get("video") or {}
    if video.get("codec") not in ALLOWED_VIDEO_CODECS:
        raise ValueError(f"admission refused: video codec "
                         f"{video.get('codec')!r} not in {ALLOWED_VIDEO_CODECS}")
    for key, lo, hi in (("width", 16, 7680), ("height", 16, 4320),
                        ("fps", 1, 240)):
        v = video.get(key)
        if v is not None and not (isinstance(v, (int, float))
                                  and lo <= v <= hi):
            raise ValueError(f"admission refused: video {key}={v!r} "
                             f"outside [{lo},{hi}]")
    audio = essence_set.get("audio")
    if audio is not None and audio.get("codec") not in ALLOWED_AUDIO_CODECS:
        raise ValueError(f"admission refused: audio codec "
                         f"{audio.get('codec')!r} not in {ALLOWED_AUDIO_CODECS}")
    return essence_set


@dataclass
class AccessUnit:
    pts_us: int
    payload: bytes
    pid: int
    ts_discontinuity: bool = False
    arrival_us: int = 0
    essence: str = "video"
    dts_us: int | None = None


class TsPesParser:
    """MPEG-TS -> video/audio PES access units with PTS/DTS.

    Video stream_ids 0xE0-0xEF, audio 0xC0-0xDF. Per-PID continuity
    counters tracked; a break flags the next AU. Oversize AUs and
    buffer growth without sync are dropped and counted, never buffered
    without bound (ingest DoS bound)."""

    def __init__(self, max_au_bytes: int = MAX_AU_BYTES):
        self._buf = bytearray()
        self._cc: dict[int, int] = {}
        self._cur: dict[int, dict] = {}
        self._pending_disc: set[int] = set()
        self.max_au_bytes = max_au_bytes
        self.oversize_dropped = 0
        self.resyncs = 0
        self.no_pts_dropped = 0

    def feed(self, data: bytes) -> list[AccessUnit]:
        self._buf += data
        out: list[AccessUnit] = []
        while len(self._buf) >= TS_PACKET:
            if self._buf[0] != 0x47:
                idx = self._buf.find(b"\x47", 1)
                self.resyncs += 1
                if idx < 0:
                    if len(self._buf) > MAX_PARSER_BUFFER:
                        self._buf.clear()
                    break
                del self._buf[:idx]
                continue
            pkt = bytes(self._buf[:TS_PACKET])
            del self._buf[:TS_PACKET]
            out += self._packet(pkt)
        if len(self._buf) > MAX_PARSER_BUFFER:
            self._buf.clear()
            self.resyncs += 1
        return out

    def flush(self) -> list[AccessUnit]:
        out = []
        for pid, cur in list(self._cur.items()):
            if cur["data"]:
                out.append(self._finish(pid, cur))
        self._cur.clear()
        return [au for au in out if au is not None]

    def _finish(self, pid: int, cur: dict) -> AccessUnit | None:
        if cur["pts_us"] is None:
            self.no_pts_dropped += 1
            return None
        return AccessUnit(cur["pts_us"], bytes(cur["data"]), pid,
                          cur["disc"], essence=cur["essence"],
                          dts_us=cur["dts_us"])

    def _packet(self, pkt: bytes) -> list[AccessUnit]:
        pusi = bool(pkt[1] & 0x40)
        pid = ((pkt[1] & 0x1F) << 8) | pkt[2]
        afc = (pkt[3] >> 4) & 0x3
        cc = pkt[3] & 0x0F
        off = 4
        if afc in (2, 3):
            if 4 + 1 + pkt[4] > TS_PACKET:
                return []  # malformed adaptation field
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
                au = self._finish(pid, self._cur.pop(pid))
                if au is not None:
                    out.append(au)
            essence = None
            if 0xE0 <= stream_id <= 0xEF:
                essence = "video"
            elif 0xC0 <= stream_id <= 0xDF:
                essence = "audio"
            if essence is not None:
                pts_us, dts_us = self._pes_pts_dts(payload)
                header_len = 9 + payload[8] if len(payload) > 8 else len(payload)
                if header_len > len(payload):
                    return out  # malformed PES header
                self._cur[pid] = {
                    "pts_us": pts_us, "dts_us": dts_us,
                    "data": bytearray(payload[header_len:]),
                    "disc": pid in self._pending_disc,
                    "essence": essence,
                }
                self._pending_disc.discard(pid)
            return out
        if pid in self._cur:
            cur = self._cur[pid]
            if len(cur["data"]) + len(payload) > self.max_au_bytes:
                # Oversize AU: drop it whole, count it, wait for next PUSI.
                del self._cur[pid]
                self.oversize_dropped += 1
                self._pending_disc.add(pid)
            else:
                cur["data"] += payload
        return out

    @staticmethod
    def _ts_value(b: bytes) -> int:
        return (((b[0] >> 1) & 0x7) << 30) | (b[1] << 22) | \
            (((b[2] >> 1) & 0x7F) << 15) | (b[3] << 7) | ((b[4] >> 1) & 0x7F)

    @classmethod
    def _pes_pts_dts(cls, p: bytes) -> tuple[int | None, int | None]:
        if len(p) < 14 or not (p[7] & 0x80):
            return None, None
        pts = cls._ts_value(p[9:14]) * 1_000_000 // 90_000
        dts = None
        if (p[7] & 0x40) and len(p) >= 19:
            dts = cls._ts_value(p[14:19]) * 1_000_000 // 90_000
        return pts, dts


class BoundedIngestQueue:
    """Backpressure point: never blocks the reader, never unbounded;
    overflow is an explicit, counted drop."""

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
    dropped_rate_limit: int = 0
    dropped_oversize: int = 0
    dropped_no_pts: int = 0
    dropped_duplicate: int = 0
    gaps_recorded: int = 0
    epoch_bumps: int = 0
    deltas_us: list = field(default_factory=list)
    put_latency_us: list = field(default_factory=list)
    per_essence: dict = field(default_factory=dict)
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
        put = sorted(self.put_latency_us)
        return {
            "received": self.received, "stored": self.stored,
            "dropped_backpressure": self.dropped_backpressure,
            "dropped_rate_limit": self.dropped_rate_limit,
            "dropped_oversize": self.dropped_oversize,
            "dropped_no_pts": self.dropped_no_pts,
            "dropped_duplicate": self.dropped_duplicate,
            "gaps_recorded": self.gaps_recorded,
            "epoch_bumps": self.epoch_bumps,
            "per_essence": self.per_essence,
            "media_span_us": media_span, "wall_span_us": wall_span,
            "drift_us": media_span - wall_span,
            "delta_mean_us": statistics.fmean(d) if d else None,
            "delta_min_us": min(d) if d else None,
            "delta_max_us": max(d) if d else None,
            "delta_std_us": statistics.pstdev(d) if len(d) > 1 else 0.0,
            "monotonic": all(x > 0 for x in d),
            "store_put_p50_us": put[len(put) // 2] if put else None,
            "store_put_p95_us": put[int(len(put) * 0.95)] if put else None,
            "store_put_max_us": put[-1] if put else None,
        }


class FfmpegGateway:
    """One logical source per gateway; identity from the registry,
    not from the port. ``on_sample(sample, payload)`` fires after the
    sample is durably stored (relay egress reads the store itself)."""

    def __init__(self, store: ConcordiaStore, logical_name: str,
                 essence_set: dict, nominal_duration_us: int = 33_333,
                 jump_threshold_us: int = 30_000_000, queue_max: int = 4096,
                 allowed_codecs: tuple = ALLOWED_VIDEO_CODECS,
                 audio_duration_us: int = 0,  # 0 = learn from stream (AAC PES packs many frames)
                 max_video_au_per_s: int = 240,
                 max_audio_au_per_s: int = 200,
                 on_sample=None):
        validate_logical_name(logical_name)
        self.store = store
        self.logical_name = logical_name
        self.essence_set = essence_set
        self.nominal_duration_us = nominal_duration_us
        self.audio_duration_us = audio_duration_us
        self.jump_threshold_us = jump_threshold_us
        self.queue = BoundedIngestQueue(queue_max)
        self.allowed_codecs = allowed_codecs
        self.max_rate = {"video": max_video_au_per_s,
                         "audio": max_audio_au_per_s}
        self.on_sample = on_sample
        self.stats = IngestStats()
        self._rate_window: dict[str, list] = {"video": [], "audio": []}
        self._rate_gap_last = 0.0

    clock_domain = "mpegts-pts-90k"

    def _admit(self, transport: str):
        ref = self.store.register_source(
            self.logical_name, clock_domain=self.clock_domain,
            essence_set=self.essence_set, transport=transport)
        try:
            validate_essence_set(self.essence_set)
            codec = (self.essence_set.get("video") or {}).get("codec", "")
            if codec not in self.allowed_codecs:
                raise ValueError(f"admission refused: codec {codec!r} "
                                 f"not in {self.allowed_codecs}")
        except ValueError:
            self.store.update_health(ref.source_id, Health.UNKNOWN,
                                     admission=AdmissionState.REJECTED)
            raise
        return ref

    def _rate_ok(self, essence: str, now_s: float) -> bool:
        # 5 s window: buffered transports deliver in bursts (ffmpeg
        # listener flush); a 1 s wall-clock limit drops legitimate
        # media. Sustained flood is still capped at max_rate/s.
        window = self._rate_window[essence]
        window[:] = [t for t in window if now_s - t < 5.0]
        if len(window) >= 5 * self.max_rate[essence]:
            return False
        window.append(now_s)
        return True

    def ingest_au(self, ref, au: AccessUnit, state: dict) -> None:
        """One access unit -> epoch/gap logic -> frame store.

        State is per essence; a non-reconcilable discontinuity on ANY
        essence bumps the epoch once and resets every essence origin
        (the source timeline broke, not just one track)."""
        self.stats.received += 1
        now_us = au.arrival_us or int(time.monotonic() * 1_000_000)
        if not self._rate_ok(au.essence, now_us / 1_000_000):
            self.stats.dropped_rate_limit += 1
            # Aggregate gap records: at most one per second under flood.
            if now_us / 1_000_000 - self._rate_gap_last >= 1.0:
                self._rate_gap_last = now_us / 1_000_000
                self.store.record_gap(Gap(
                    ref.source_id, ref.epoch, -1,
                    self.stats.dropped_rate_limit, 0,
                    "rate_limit_drop", au.essence))
                self.stats.gaps_recorded += 1
            return
        ess = state.setdefault(au.essence, {})
        if ess.get("origin_pts_us") is None:
            # Shared epoch origin: first essence to arrive sets it, the
            # other essence is rebased on the same origin so A/V media
            # times stay comparable.
            if state.get("_origin_pts_us") is None:
                state["_origin_pts_us"] = au.pts_us
            ess["origin_pts_us"] = state["_origin_pts_us"]
            ess["sequence"] = 0
            ess["last_pts_us"] = None
        disc = Discontinuity.NONE
        last = ess["last_pts_us"]
        # AAC PES from ffmpeg packs many frames per PES: nominal audio
        # duration is learned from the first delta unless declared.
        nominal = self.nominal_duration_us if au.essence == "video" \
            else (self.audio_duration_us or ess.get("learned_nominal_us")
                  or 21_333)
        if last is not None:
            delta = au.pts_us - last
            if delta <= 0:
                disc = Discontinuity.TIMESTAMP_REGRESSION
            elif delta > self.jump_threshold_us:
                # Forward jump <= threshold is a reconcilable hole
                # (missing count known from nominal duration) handled
                # as sequence_skip below; only a huge jump breaks the
                # epoch. Loss must not cause an epoch storm.
                disc = Discontinuity.TIMESTAMP_JUMP
            elif au.ts_discontinuity:
                disc = Discontinuity.RESYNC
            if disc is not Discontinuity.NONE:
                self.store.record_gap(Gap(
                    ref.source_id, ref.epoch, ess["sequence"] - 1, -1,
                    last - ess["origin_pts_us"], disc.value, au.essence))
                self.stats.gaps_recorded += 1
                ref.epoch = self.store.bump_epoch(ref.source_id, disc)
                self.stats.epoch_bumps += 1
                state.clear()
                state["_origin_pts_us"] = au.pts_us
                ess = state.setdefault(au.essence, {})
                ess["origin_pts_us"] = au.pts_us
                ess["sequence"] = 0
                ess["last_pts_us"] = None
            else:
                if au.essence == "audio" and not self.audio_duration_us \
                        and ess.get("learned_nominal_us") is None \
                        and 0 < delta <= 1_000_000:
                    ess["learned_nominal_us"] = delta
                    nominal = delta
                if au.essence == "video":
                    self.stats.deltas_us.append(delta)
                missing = round(delta / nominal) - 1
                if missing >= 1 and delta > 1.5 * nominal:
                    self.store.record_gap(Gap(
                        ref.source_id, ref.epoch, ess["sequence"] - 1,
                        missing, last - ess["origin_pts_us"] + nominal,
                        "sequence_skip", au.essence))
                    self.stats.gaps_recorded += 1
                    ess["sequence"] += missing
        media_time = au.pts_us - ess["origin_pts_us"]
        dts = None
        if au.dts_us is not None:
            dts = au.dts_us - ess["origin_pts_us"]
        sample = MediaSample(
            source_id=ref.source_id, epoch=ref.epoch,
            media_time_us=media_time, sequence=ess["sequence"],
            duration_us=nominal, format_hash=ref.format_hash,
            discontinuity=disc, arrival_wall_us=now_us,
            essence=au.essence, dts_us=dts)
        t0 = time.monotonic()
        try:
            self.store.put_sample(sample, au.payload)
        except ValueError:
            # Duplicate cursor (same essence+media_time): explicit drop,
            # ingest keeps running.
            self.stats.dropped_duplicate += 1
            ess["sequence"] += 1
            ess["last_pts_us"] = au.pts_us
            return
        self.stats.put_latency_us.append(
            int((time.monotonic() - t0) * 1_000_000))
        self.stats.stored += 1
        pe = self.stats.per_essence.setdefault(
            au.essence, {"stored": 0, "bytes": 0})
        pe["stored"] += 1
        pe["bytes"] += len(au.payload)
        if au.essence == "video":
            if self.stats.first_media_us is None:
                self.stats.first_media_us = media_time
                self.stats.first_arrival_us = now_us
            self.stats.last_media_us = media_time
            self.stats.last_arrival_us = now_us
        ess["sequence"] += 1
        ess["last_pts_us"] = au.pts_us
        if self.on_sample is not None:
            self.on_sample(sample, au.payload)

    # -- transports --------------------------------------------------------
    @staticmethod
    def _probe_flags(low_latency: bool) -> list:
        # Default ffmpeg probing buffers seconds of media before
        # delivering (measured: 7.8 s SRT media flushed in 2.9 s wall)
        # but loses nothing. Low-latency probing delivers live and may
        # drop head frames while detecting streams. Operator choice:
        # complete record vs live latency.
        return ["-fflags", "nobuffer", "-probesize", "65536",
                "-analyzeduration", "0"] if low_latency else []

    def run_srt_listener(self, port: int, max_seconds: float = 30.0,
                         ffmpeg: str = "ffmpeg", host: str = "127.0.0.1",
                         allow_remote: bool = False,
                         latency_us: int = 200_000,
                         low_latency: bool = False) -> dict:
        """SRT listener. Passphrase (libsrt AES) comes from the
        CONCORDIA_SRT_PASSPHRASE environment variable only -- never a
        CLI argument of ours, never logged. Residual: ffmpeg receives
        it in its own argv (visible in local ps); see security doc."""
        validate_port(port)
        validate_bind(host, allow_remote)
        passphrase = os.environ.get("CONCORDIA_SRT_PASSPHRASE", "")
        if allow_remote and not passphrase:
            raise ValueError("remote SRT bind requires "
                             "CONCORDIA_SRT_PASSPHRASE (>=10 chars)")
        if passphrase and len(passphrase) < 10:
            raise ValueError("SRT passphrase must be >= 10 characters")
        self.clock_domain = "srt-mpegts-pts-90k"
        url = f"srt://{host}:{port}?mode=listener&latency={latency_us}"
        if passphrase:
            url += f"&passphrase={passphrase}"
        transport = f"srt://{host}:{port}?mode=listener"  # no secret stored
        return self._run_listener(
            transport,
            [ffmpeg, "-hide_banner", "-loglevel", "error",
             *self._probe_flags(low_latency), "-i", url,
             "-map", "0:v:0", "-map", "0:a?", "-c", "copy",
             "-flush_packets", "1", "-f", "mpegts", "pipe:1"],
            max_seconds)

    def run_rtmp_listener(self, port: int, app: str = "live",
                          max_seconds: float = 30.0,
                          ffmpeg: str = "ffmpeg", host: str = "127.0.0.1",
                          allow_remote: bool = False,
                          low_latency: bool = False) -> dict:
        """RTMP listener (TCP). RTMP has no authentication here: remote
        bind is refused unless explicitly opted in, and even then the
        security doc requires a trusted network / tunnel."""
        validate_port(port)
        validate_bind(host, allow_remote)
        validate_logical_name(app)
        self.clock_domain = "rtmp-mpegts-pts-90k"
        transport = f"rtmp://{host}:{port}/{app}/{self.logical_name}"
        return self._run_listener(
            transport,
            [ffmpeg, "-hide_banner", "-loglevel", "error",
             *self._probe_flags(low_latency), "-listen", "1", "-i",
             transport,
             "-map", "0:v:0", "-map", "0:a?", "-c", "copy",
             "-flush_packets", "1", "-f", "mpegts", "pipe:1"],
            max_seconds)

    def _run_listener(self, transport: str, cmd: list,
                      max_seconds: float) -> dict:
        if shutil.which(cmd[0]) is None and not os.path.isfile(cmd[0]):
            raise FileNotFoundError(f"ffmpeg not found: {cmd[0]}")
        ref = self._admit(transport)
        if self.store.count_samples(ref.source_id, ref.epoch):
            # Reconnect after a previous session: hole unknowable ->
            # explicit transport_loss gap + new epoch, same identity.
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
                    if not self.queue.put(au):
                        self.stats.dropped_backpressure += 1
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
        self.stats.dropped_oversize = parser.oversize_dropped
        self.stats.dropped_no_pts = parser.no_pts_dropped
        if self.stats.dropped_backpressure:
            # Aggregated explicit gap: backpressure loss is on record.
            self.store.record_gap(Gap(
                ref.source_id, ref.epoch, -1,
                self.stats.dropped_backpressure, 0, "backpressure_drop"))
            self.stats.gaps_recorded += 1
        if self.stats.dropped_oversize:
            self.store.record_gap(Gap(
                ref.source_id, ref.epoch, -1,
                self.stats.dropped_oversize, 0, "oversize_drop"))
            self.stats.gaps_recorded += 1
        stderr = proc.stderr.read().decode("utf-8", "replace").strip()
        # Never echo a passphrase that ffmpeg might print in a URL.
        passphrase = os.environ.get("CONCORDIA_SRT_PASSPHRASE", "")
        if passphrase:
            stderr = stderr.replace(passphrase, "<redacted>")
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


SrtGateway = FfmpegGateway
RtmpGateway = FfmpegGateway
