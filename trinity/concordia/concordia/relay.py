"""Concordia relay: ingest -> durable identity + frame store -> egress.

This is the engine integration path: the frame store is IN the live
path, not a side archive. Ingest (RTMP/SRT gateway) stores every
sample; the egress live-follows the store by insertion cursor
(``read_after``), re-muxes stored payloads to MPEG-TS and serves them
on a loopback TCP listener that Pulsar's ``ffmpeg_source`` input
consumes (``tcp://127.0.0.1:<port>``). Pulsar therefore produces from
Concordia-addressed media: kill/restart the engine and it rejoins the
same source identity; replay reads the same store by FrameCursor.

Multi-client egress (2026-12-11, trinité max): the primary engine and
the Theseus hot-standby engine are fed by the SAME Concordia source,
concurrently, from one listener. One thread per client (bounded,
slow-client isolation via send timeout), each with its own store
cursor and TS muxer, but ONE shared playout clock per epoch: the
anchor (origin wall / origin media) is set once, by whichever client
sees the epoch first, from that sample's arrival + jitter buffer.
Every client therefore sends the same sample at the same wall instant
with the same PTS -- the two engines encode the same frames on the
same timeline, which is what makes a frame-accurate Theseus failover
possible (the 782 ms audio gap of the combined e2e came from the
standby being fed by a different, unaligned source).

Join policies (``start_at``):
- ``live-keyframe`` (relay default): join at the live edge, aligned
  to the next video keyframe; audio before that keyframe's media
  time is dropped (counted). A client connected before the first
  sample simply starts at the first keyframe. This is the
  primary/standby engine policy.
- ``beginning``: replay from the first stored sample (catch-up burst
  for samples whose playout instant is already past, counted late).
- ``live``: legacy live edge without keyframe alignment.

Epoch change mid-relay: muxer reset + PAT/PMT re-sent, counted, per
client; the shared clock re-anchors for the new epoch.
Added latency per sample is measured (egress wall - arrival wall)
and reported, never estimated.
"""
from __future__ import annotations

import socket
import statistics
import threading
import time

from .gateway import FfmpegGateway, validate_bind, validate_port
from .model import validate_logical_name
from .store import ConcordiaStore
from .tsmux import TsMuxer, is_keyframe_payload, split_adts_frames

MAX_CLIENTS_DEFAULT = 8
CLIENT_SEND_TIMEOUT_S = 2.0


class RelayEgress:
    """TCP TS server fed by live-following the frame store.

    Serves up to ``max_clients`` concurrent consumers of the same
    source identity (primary + standby engines, ISO recorders...),
    all on one shared playout clock.
    """

    def __init__(self, db_path: str, logical_name: str, port: int,
                 host: str = "127.0.0.1", allow_remote: bool = False,
                 jitter_buffer_ms: int = 300, start_at: str = "live-keyframe",
                 video_codec: str = "h264", with_audio: bool = True,
                 max_clients: int = MAX_CLIENTS_DEFAULT):
        validate_logical_name(logical_name)
        validate_port(port)
        validate_bind(host, allow_remote)
        if start_at not in ("live", "live-keyframe", "beginning"):
            raise ValueError(
                f"start_at must be live|live-keyframe|beginning: {start_at}")
        if not 1 <= max_clients <= 64:
            raise ValueError(f"max_clients out of range: {max_clients}")
        self.db_path = db_path
        self.logical_name = logical_name
        self.port = port
        self.host = host
        self.jitter_buffer_us = jitter_buffer_ms * 1000
        self.start_at = start_at
        self.video_codec = video_codec
        self.with_audio = with_audio
        self.max_clients = max_clients
        self.stats = {
            "clients": 0, "clients_peak": 0, "clients_refused": 0,
            "clients_dropped_slow": 0,
            "forwarded": 0, "forwarded_video": 0,
            "forwarded_audio": 0, "bytes_out": 0, "epoch_transitions": 0,
            "late_samples": 0, "join_dropped": 0, "added_latency_us": [],
            "first_forward_wall_us": None, "last_forward_wall_us": None,
            "source_id": None, "epochs_seen": [],
        }
        self._clients_detail: list[dict] = []
        self._lock = threading.Lock()
        # Shared playout clock: epoch -> (origin_wall_us, origin_media_us).
        self._anchors: dict[int, tuple[int, int]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._client_threads: list[threading.Thread] = []
        self._srv: socket.socket | None = None

    def start(self) -> None:
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind((self.host, self.port))
        self._srv.listen(self.max_clients)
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
        for t in self._client_threads:
            t.join(timeout=3)

    def summary(self) -> dict:
        with self._lock:
            lat = sorted(self.stats["added_latency_us"])
            out = {k: v for k, v in self.stats.items()
                   if k != "added_latency_us"}
            out["epochs_seen"] = list(self.stats["epochs_seen"])
            out["clients_detail"] = [dict(c) for c in self._clients_detail]
        out["added_latency_p50_us"] = lat[len(lat) // 2] if lat else None
        out["added_latency_p95_us"] = lat[int(len(lat) * 0.95)] if lat else None
        out["added_latency_max_us"] = lat[-1] if lat else None
        out["added_latency_mean_us"] = statistics.fmean(lat) if lat else None
        return out

    # -- shared playout clock -------------------------------------------
    def _playout_wall_us(self, sample) -> int:
        """Wall instant at which every client sends this sample.

        First sample of an epoch anchors the clock at its arrival +
        jitter buffer (or now + jitter if arrival is unknown/stale);
        later samples follow media time from that anchor. Identical
        for all clients by construction.
        """
        with self._lock:
            anchor = self._anchors.get(sample.epoch)
            if anchor is None:
                now_us = int(time.monotonic() * 1_000_000)
                base = sample.arrival_wall_us or now_us
                # A stale arrival (replay of an old store) must not
                # anchor playout in the past for live clients; a
                # beginning-replay client still catches up by burst
                # because its early samples precede the anchor media.
                origin_wall = max(base, now_us - 5_000_000) \
                    + self.jitter_buffer_us
                anchor = (origin_wall, sample.media_time_us)
                self._anchors[sample.epoch] = anchor
            origin_wall, origin_media = anchor
        return origin_wall + (sample.media_time_us - origin_media)

    # -- serving ---------------------------------------------------------
    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _addr = self._srv.accept()
            except (socket.timeout, OSError):
                continue
            with self._lock:
                # Prune dead client threads/details: reconnect churn
                # must not grow these lists (and the accept scan)
                # without bound on a long-running relay.
                self._client_threads = [t for t in self._client_threads
                                        if t.is_alive()]
                if len(self._clients_detail) > 128:
                    del self._clients_detail[:-128]
                active = len(self._client_threads)
                if active >= self.max_clients:
                    self.stats["clients_refused"] += 1
                    try:
                        conn.close()
                    except OSError:
                        pass
                    continue
                self.stats["clients"] += 1
                client_id = self.stats["clients"]
                self.stats["clients_peak"] = max(
                    self.stats["clients_peak"], active + 1)
                detail = {"client_id": client_id, "forwarded": 0,
                          "forwarded_video": 0, "forwarded_audio": 0,
                          "join_dropped": 0, "join_media_time_us": None,
                          "first_forward_wall_us": None,
                          "last_forward_wall_us": None,
                          "connected_wall_us":
                              int(time.monotonic() * 1_000_000),
                          "disconnected": False}
                self._clients_detail.append(detail)
            conn.settimeout(CLIENT_SEND_TIMEOUT_S)
            try:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            t = threading.Thread(target=self._stream_to,
                                 args=(conn, detail), daemon=True)
            self._client_threads.append(t)
            t.start()

    def _stream_to(self, conn: socket.socket, detail: dict) -> None:
        store = ConcordiaStore(self.db_path)
        try:
            ref = None
            while ref is None and not self._stop.is_set():
                ref = store.get_by_name(self.logical_name)
                if ref is None:
                    time.sleep(0.1)
            if ref is None:
                return
            with self._lock:
                self.stats["source_id"] = ref.source_id
            if self.start_at == "beginning":
                cursor = 0
                joined = True
                join_media_us = None
            else:
                cursor = store.max_rowid(ref.source_id)
                joined = self.start_at == "live"
                join_media_us = None
            mux = TsMuxer(self.video_codec, self.with_audio)
            conn.sendall(mux.pat_pmt())
            current_epoch: int | None = None
            since_tables = 0
            while not self._stop.is_set():
                rows = store.read_after(ref.source_id, cursor, limit=128)
                if not rows:
                    time.sleep(0.005)
                    continue
                for rowid, sample, payload in rows:
                    cursor = rowid
                    if not joined:
                        # live-keyframe: wait for a decodable entry
                        # point; drop (counted) everything before it.
                        if sample.essence == "video" and \
                                is_keyframe_payload(payload):
                            joined = True
                            join_media_us = sample.media_time_us
                            detail["join_media_time_us"] = join_media_us
                        else:
                            detail["join_dropped"] += 1
                            with self._lock:
                                self.stats["join_dropped"] += 1
                            continue
                    elif join_media_us is not None and \
                            sample.media_time_us < join_media_us:
                        # Audio stored after the join keyframe row but
                        # timestamped before it: not part of this
                        # client's timeline.
                        detail["join_dropped"] += 1
                        with self._lock:
                            self.stats["join_dropped"] += 1
                        continue
                    if current_epoch is None:
                        current_epoch = sample.epoch
                        with self._lock:
                            if sample.epoch not in self.stats["epochs_seen"]:
                                self.stats["epochs_seen"].append(sample.epoch)
                    elif sample.epoch != current_epoch:
                        # Explicit discontinuity on the wire.
                        current_epoch = sample.epoch
                        with self._lock:
                            if sample.epoch not in self.stats["epochs_seen"]:
                                self.stats["epochs_seen"].append(sample.epoch)
                            self.stats["epoch_transitions"] += 1
                        mux.reset()
                        conn.sendall(mux.pat_pmt())
                        # New epoch: rejoin on its first keyframe so a
                        # format change never feeds undecodable frames.
                        if self.start_at == "live-keyframe" and not (
                                sample.essence == "video" and
                                is_keyframe_payload(payload)):
                            joined = False
                            join_media_us = None
                            detail["join_dropped"] += 1
                            with self._lock:
                                self.stats["join_dropped"] += 1
                            continue
                    # Audio samples pack ~8 AAC frames per PES; egress
                    # emits one PES per ADTS frame at frame cadence
                    # (frame-accurate audio, OBS A/V sync). Video is
                    # already one access unit per sample.
                    if sample.essence == "audio":
                        sub = split_adts_frames(payload)
                    else:
                        sub = [payload]
                    step_us = (sample.duration_us // len(sub)
                               if len(sub) > 1 and sample.duration_us
                               else 0)
                    sent_us = int(time.monotonic() * 1_000_000)
                    data_len = 0
                    for idx, sub_payload in enumerate(sub):
                        sub_media_us = sample.media_time_us + idx * step_us
                        target_us = self._playout_wall_us(sample) \
                            + idx * step_us
                        now_us = int(time.monotonic() * 1_000_000)
                        if target_us > now_us:
                            # Sleep in slices so stop() stays responsive
                            # and a dead client is noticed on next send.
                            remaining = (target_us - now_us) / 1_000_000
                            while remaining > 0 and not self._stop.is_set():
                                time.sleep(min(remaining, 0.25))
                                remaining = (target_us - int(
                                    time.monotonic() * 1_000_000)) / 1_000_000
                        elif now_us - target_us > 1_000_000 and idx == 0:
                            with self._lock:
                                self.stats["late_samples"] += 1
                        if since_tables >= 30:
                            conn.sendall(mux.pat_pmt())
                            since_tables = 0
                        data = mux.mux_sample(sample.essence, sub_media_us,
                                              sample.dts_us, sub_payload)
                        try:
                            conn.sendall(data)
                        except (socket.timeout, TimeoutError):
                            # Slow/stuck consumer: drop THIS client, never
                            # stall the others sharing the clock.
                            with self._lock:
                                self.stats["clients_dropped_slow"] += 1
                            return
                        data_len += len(data)
                        since_tables += 1
                    sent_us = int(time.monotonic() * 1_000_000)
                    detail["forwarded"] += 1
                    detail[f"forwarded_{sample.essence}"] += 1
                    if detail["first_forward_wall_us"] is None:
                        detail["first_forward_wall_us"] = sent_us
                    detail["last_forward_wall_us"] = sent_us
                    with self._lock:
                        self.stats["forwarded"] += 1
                        self.stats[f"forwarded_{sample.essence}"] += 1
                        self.stats["bytes_out"] += data_len
                        if sample.arrival_wall_us:
                            # arrival_wall_us is monotonic-based in gateway.
                            lat = self.stats["added_latency_us"]
                            lat.append(sent_us - sample.arrival_wall_us)
                            if len(lat) > 20000:
                                del lat[:-10000]
                        if self.stats["first_forward_wall_us"] is None:
                            self.stats["first_forward_wall_us"] = sent_us
                        self.stats["last_forward_wall_us"] = sent_us
        except (OSError, BrokenPipeError):
            pass
        finally:
            detail["disconnected"] = True
            try:
                conn.close()
            except OSError:
                pass
            store.close()


def run_relay(db_path: str, logical_name: str, ingest: str,
              ingest_port: int, egress_port: int, max_seconds: float,
              essence_set: dict, fps: int = 30, ffmpeg: str = "ffmpeg",
              host: str = "127.0.0.1", allow_remote: bool = False,
              jitter_buffer_ms: int = 300,
              max_frames_per_source: int = 0,
              low_latency: bool = False,
              max_clients: int = MAX_CLIENTS_DEFAULT) -> dict:
    """Full relay in one process: gateway ingest thread + multi-client
    egress server fed by the store. Blocks for the ingest session,
    returns stats. Egress joins clients at the live keyframe edge so
    primary and standby engines share one timeline."""
    store = ConcordiaStore(db_path,
                           max_frames_per_source=max_frames_per_source)
    egress = RelayEgress(db_path, logical_name, egress_port, host=host,
                         allow_remote=allow_remote,
                         jitter_buffer_ms=jitter_buffer_ms,
                         start_at="live-keyframe",
                         video_codec=(essence_set.get("video") or {})
                         .get("codec", "h264"),
                         with_audio="audio" in essence_set,
                         max_clients=max_clients)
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
