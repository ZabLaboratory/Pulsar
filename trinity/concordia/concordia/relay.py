"""Concordia relay: ingest -> durable identity + frame store -> egress.

This is the engine integration path: the frame store is IN the live
path, not a side archive. Ingest (RTMP/SRT gateway) stores every
sample; the egress thread live-follows the store by insertion cursor
(``read_after``), re-muxes stored payloads to MPEG-TS and serves them
on a loopback TCP listener that Pulsar's ``ffmpeg_source`` input
consumes (``tcp://127.0.0.1:<port>``). Pulsar therefore produces from
Concordia-addressed media: kill/restart the engine and it rejoins the
same source identity; replay reads the same store by FrameCursor.

Egress pacing: media-time paced playout. First forwarded sample sets
the wall origin; each sample is sent at origin + media_time offset
(+ configured jitter-buffer delay). Added latency per sample is
measured (egress wall - arrival wall) and reported, never estimated.
Epoch change mid-relay: muxer reset + PAT/PMT re-sent, counted.
"""
from __future__ import annotations

import socket
import statistics
import threading
import time

from .gateway import FfmpegGateway, validate_bind, validate_port
from .model import validate_logical_name
from .store import ConcordiaStore
from .tsmux import TsMuxer


class RelayEgress:
    """TCP TS server fed by live-following the frame store."""

    def __init__(self, db_path: str, logical_name: str, port: int,
                 host: str = "127.0.0.1", allow_remote: bool = False,
                 jitter_buffer_ms: int = 300, start_at: str = "live",
                 video_codec: str = "h264", with_audio: bool = True):
        validate_logical_name(logical_name)
        validate_port(port)
        validate_bind(host, allow_remote)
        if start_at not in ("live", "beginning"):
            raise ValueError(f"start_at must be live|beginning: {start_at}")
        self.db_path = db_path
        self.logical_name = logical_name
        self.port = port
        self.host = host
        self.jitter_buffer_us = jitter_buffer_ms * 1000
        self.start_at = start_at
        self.video_codec = video_codec
        self.with_audio = with_audio
        self.stats = {
            "clients": 0, "forwarded": 0, "forwarded_video": 0,
            "forwarded_audio": 0, "bytes_out": 0, "epoch_transitions": 0,
            "late_samples": 0, "added_latency_us": [],
            "first_forward_wall_us": None, "last_forward_wall_us": None,
            "source_id": None, "epochs_seen": [],
        }
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._srv: socket.socket | None = None

    def start(self) -> None:
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind((self.host, self.port))
        self._srv.listen(1)
        self._srv.settimeout(0.5)
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._srv is not None:
            try:
                self._srv.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5)

    def summary(self) -> dict:
        lat = sorted(self.stats["added_latency_us"])
        out = {k: v for k, v in self.stats.items()
               if k != "added_latency_us"}
        out["added_latency_p50_us"] = lat[len(lat) // 2] if lat else None
        out["added_latency_p95_us"] = lat[int(len(lat) * 0.95)] if lat else None
        out["added_latency_max_us"] = lat[-1] if lat else None
        out["added_latency_mean_us"] = statistics.fmean(lat) if lat else None
        return out

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except (socket.timeout, OSError):
                continue
            self.stats["clients"] += 1
            try:
                self._stream_to(conn)
            except (OSError, BrokenPipeError):
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def _stream_to(self, conn: socket.socket) -> None:
        store = ConcordiaStore(self.db_path)
        try:
            ref = None
            while ref is None and not self._stop.is_set():
                ref = store.get_by_name(self.logical_name)
                if ref is None:
                    time.sleep(0.1)
            if ref is None:
                return
            self.stats["source_id"] = ref.source_id
            cursor = 0 if self.start_at == "beginning" \
                else store.max_rowid(ref.source_id)
            mux = TsMuxer(self.video_codec, self.with_audio)
            conn.sendall(mux.pat_pmt())
            origin_wall_us: int | None = None
            origin_media_us: int | None = None
            current_epoch: int | None = None
            since_tables = 0
            while not self._stop.is_set():
                rows = store.read_after(ref.source_id, cursor, limit=128)
                if not rows:
                    time.sleep(0.005)
                    continue
                for rowid, sample, payload in rows:
                    cursor = rowid
                    if current_epoch is None:
                        current_epoch = sample.epoch
                        self.stats["epochs_seen"].append(sample.epoch)
                    elif sample.epoch != current_epoch:
                        # Explicit discontinuity on the wire.
                        current_epoch = sample.epoch
                        self.stats["epochs_seen"].append(sample.epoch)
                        self.stats["epoch_transitions"] += 1
                        mux.reset()
                        conn.sendall(mux.pat_pmt())
                        origin_wall_us = None
                    if origin_wall_us is None:
                        origin_media_us = sample.media_time_us
                        origin_wall_us = int(time.monotonic() * 1_000_000) \
                            + self.jitter_buffer_us
                    target_us = origin_wall_us + \
                        (sample.media_time_us - origin_media_us)
                    now_us = int(time.monotonic() * 1_000_000)
                    if target_us > now_us:
                        time.sleep(min((target_us - now_us) / 1_000_000, 2.0))
                    elif now_us - target_us > 1_000_000:
                        self.stats["late_samples"] += 1
                    if since_tables >= 30:
                        conn.sendall(mux.pat_pmt())
                        since_tables = 0
                    data = mux.mux_sample(sample.essence,
                                          sample.media_time_us,
                                          sample.dts_us, payload)
                    conn.sendall(data)
                    sent_us = int(time.monotonic() * 1_000_000)
                    self.stats["forwarded"] += 1
                    self.stats[f"forwarded_{sample.essence}"] += 1
                    self.stats["bytes_out"] += len(data)
                    since_tables += 1
                    if sample.arrival_wall_us:
                        # arrival_wall_us is monotonic-based in gateway.
                        self.stats["added_latency_us"].append(
                            sent_us - sample.arrival_wall_us)
                    if self.stats["first_forward_wall_us"] is None:
                        self.stats["first_forward_wall_us"] = sent_us
                    self.stats["last_forward_wall_us"] = sent_us
        finally:
            store.close()


def run_relay(db_path: str, logical_name: str, ingest: str,
              ingest_port: int, egress_port: int, max_seconds: float,
              essence_set: dict, fps: int = 30, ffmpeg: str = "ffmpeg",
              host: str = "127.0.0.1", allow_remote: bool = False,
              jitter_buffer_ms: int = 300,
              max_frames_per_source: int = 0,
              low_latency: bool = False) -> dict:
    """Full relay in one process: gateway ingest thread + egress server
    fed by the store. Blocks for the ingest session, returns stats."""
    store = ConcordiaStore(db_path,
                           max_frames_per_source=max_frames_per_source)
    egress = RelayEgress(db_path, logical_name, egress_port, host=host,
                         allow_remote=allow_remote,
                         jitter_buffer_ms=jitter_buffer_ms,
                         start_at="beginning",
                         video_codec=(essence_set.get("video") or {})
                         .get("codec", "h264"),
                         with_audio="audio" in essence_set)
    egress.start()
    gw = FfmpegGateway(store, logical_name, essence_set,
                       nominal_duration_us=round(1_000_000 / fps))
    try:
        if ingest == "srt":
            ingest_stats = gw.run_srt_listener(
                ingest_port, max_seconds=max_seconds, ffmpeg=ffmpeg,
                host=host, allow_remote=allow_remote,
                low_latency=low_latency)
        elif ingest == "rtmp":
            ingest_stats = gw.run_rtmp_listener(
                ingest_port, max_seconds=max_seconds, ffmpeg=ffmpeg,
                host=host, allow_remote=allow_remote,
                low_latency=low_latency)
        else:
            raise ValueError(f"unknown ingest transport: {ingest}")
        # Let egress drain the store tail before closing.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if egress.stats["forwarded"] >= ingest_stats["stored"]:
                break
            time.sleep(0.05)
        audit = store.audit(ingest_stats["source_id"])
    finally:
        egress.stop()
        store.close()
    return {"ingest": ingest_stats, "egress": egress.summary(),
            "audit": audit}
