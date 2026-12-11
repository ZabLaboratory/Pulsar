#!/usr/bin/env python3
"""Proof harness: software PTP + software ST 2110-20 into Concordia.

Modes (each prints one JSON object; --out also writes it to a file):
  ptp-gm       software grandmaster (system clock, class 248)
  ptp-slave    PTP slave disciplining a virtual clock (injected
               offset/skew model an independent oscillator); works
               against ptp4l GM or ptp-gm
  send2110     ST 2110-20/RFC4175 sender, RTP ts from system clock
               (= GM time when the GM is ptp4l/python on that clock)
  recv2110     receiver -> Concordia store; optionally runs the PTP
               slave in-process (--ptp-iface-ip) so frame latency is
               measured on the disciplined virtual clock
  ptp4l-stats  parse a ptp4l slave log into offset/delay stats

Needs working UDP (the Muse VM blocks UDP sendto with EPERM; run on
the VPS test netns or any LAN host). Nothing here touches the host
system clock: the slave disciplines a virtual clock only.
"""
from __future__ import annotations

import argparse
import json
import queue
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from concordia.ptp_soft import (PtpGrandmaster, PtpSlave, VirtualClock,
                                parse_ptp4l_log)
from concordia.st2110 import (St2110Receiver, VideoFormat, build_sdp,
                              register_st2110_source, send_frames,
                              store_received_frame)
from concordia.store import ConcordiaStore


def emit(obj: dict, out: str | None) -> None:
    text = json.dumps(obj, indent=2, default=str)
    print(text)
    if out:
        Path(out).write_text(text + "\n")


def fmt_from(args) -> VideoFormat:
    return VideoFormat(width=args.width, height=args.height,
                       fps_num=args.fps, fps_den=1, depth=args.depth)


def add_fmt(p):
    p.add_argument("--width", type=int, default=320)
    p.add_argument("--height", type=int, default=240)
    p.add_argument("--fps", type=int, default=25)
    p.add_argument("--depth", type=int, default=10)


def cmd_ptp_gm(args):
    gm = PtpGrandmaster(args.iface_ip, domain=args.domain,
                        sync_interval_s=args.sync_interval,
                        priority1=args.priority1)
    emit({"mode": "ptp-gm", **gm.run(args.seconds)}, args.out)


def cmd_ptp_slave(args):
    clock = VirtualClock(
        initial_offset_ns=int(args.initial_offset_ms * 1e6),
        initial_skew_ppm=args.initial_skew_ppm)
    slave = PtpSlave(args.iface_ip, domain=args.domain, clock=clock)
    stats = slave.run(args.seconds)
    summary = stats.summary(settle_s=args.settle_s)
    # convergence: first sample after which |offset| stays < threshold
    conv = None
    if stats.samples:
        t0 = stats.samples[0].t_wall_ns
        for i, s in enumerate(stats.samples):
            if all(abs(x.offset_ns) < args.conv_threshold_us * 1000
                   for x in stats.samples[i:]):
                conv = (s.t_wall_ns - t0) / 1e9
                break
    emit({"mode": "ptp-slave",
          "injected_offset_ms": args.initial_offset_ms,
          "injected_skew_ppm": args.initial_skew_ppm,
          "kernel_rx_timestamps": slave.kernel_rx_ts,
          "virtual_clock_steps": clock.steps,
          "convergence_s_below_us": conv,
          "conv_threshold_us": args.conv_threshold_us,
          **summary}, args.out)


def cmd_send(args):
    fmt = fmt_from(args)
    result = send_frames(fmt, args.dest, args.port, args.frames,
                         multicast_iface_ip=args.multicast_iface_ip)
    emit({"mode": "send2110", "dest": args.dest, "port": args.port,
          "format": fmt.essence_set()["video"], **result}, args.out)


def cmd_recv(args):
    fmt = fmt_from(args)
    store = ConcordiaStore(args.db) if args.db else None
    ref = register_st2110_source(store, args.name, fmt,
                                 domain=args.domain) if store else None
    slave = None
    slave_thread = None
    clock = None
    if args.ptp_iface_ip:
        clock = VirtualClock(
            initial_offset_ns=int(args.initial_offset_ms * 1e6),
            initial_skew_ppm=args.initial_skew_ppm)
        slave = PtpSlave(args.ptp_iface_ip, domain=args.domain,
                         clock=clock)
        slave_thread = threading.Thread(
            target=slave.run,
            args=(args.ptp_warmup_s + args.seconds + 2,), daemon=True)
        slave_thread.start()
        time.sleep(args.ptp_warmup_s)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:  # rmem_max is often ~212 KB; FORCE needs CAP_NET_ADMIN (root)
        sock.setsockopt(socket.SOL_SOCKET, 33, 16 * 1024 * 1024)
    except OSError:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF,
                        16 * 1024 * 1024)
    sock.bind(("" if args.multicast_iface_ip else args.bind_ip,
               args.port))
    if args.multicast_iface_ip:
        mreq = socket.inet_aton(args.bind_ip) + socket.inet_aton(
            args.multicast_iface_ip)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                        mreq)
    sock.settimeout(0.5)
    rx = St2110Receiver(fmt)
    stored = 0
    store_errors = []
    store_q: queue.Queue = queue.Queue(maxsize=64)

    def store_worker():
        # Own SQLite connection: ConcordiaStore is not thread-shared.
        nonlocal stored
        wstore = ConcordiaStore(args.db)
        wref = register_st2110_source(wstore, args.name, fmt,
                                      domain=args.domain)
        while True:
            item = store_q.get()
            if item is None:
                wstore.close()
                return
            kind, payload = item
            try:
                if kind == "frame":
                    store_received_frame(wstore, wref, fmt, payload)
                    stored += 1
                else:
                    wstore.record_gap(payload)
            except Exception as e:  # counted, never silent
                store_errors.append(repr(e))

    store_thread = None
    if store is not None:
        store_thread = threading.Thread(target=store_worker,
                                        daemon=True)
        store_thread.start()
    latencies_ms = []          # first packet arrival (disciplined or
    #                            system clock) minus frame PTP time
    frame_periods_ms = []
    last_ptp_ns = None
    cpu0 = time.process_time()
    wall0 = time.monotonic()
    deadline = wall0 + args.seconds
    first_pkt_wall = None
    last_pkt_wall = None
    while time.monotonic() < deadline:
        try:
            data, _addr = sock.recvfrom(65536)
        except socket.timeout:
            continue
        arrival_sys_ns = time.time_ns()
        now_mono = time.monotonic()
        if first_pkt_wall is None:
            first_pkt_wall = now_mono
        last_pkt_wall = now_mono
        frame = rx.feed(data, arrival_sys_ns)
        if frame is not None and not frame.complete and store is not None:
            # Incomplete frame = explicit gap, never a silent hole.
            from concordia.model import Gap
            try:
                from concordia.st2110 import frame_index_of
                idx = frame_index_of(fmt, frame.data)
            except Exception:
                idx = stored + 1
            store_q.put(("gap", Gap(
                source_id=ref.source_id, epoch=ref.epoch,
                after_sequence=max(0, idx - 1), missing_count=1,
                media_time_us=frame.ptp_time_ns // 1000,
                reason="sequence_skip", essence="video")))
        if frame is not None and frame.complete:
            arrival_clock_ns = clock.now_ns() if clock else arrival_sys_ns
            latencies_ms.append(
                (arrival_clock_ns - frame.ptp_time_ns) / 1e6)
            if last_ptp_ns is not None:
                frame_periods_ms.append(
                    (frame.ptp_time_ns - last_ptp_ns) / 1e6)
            last_ptp_ns = frame.ptp_time_ns
            if store is not None:
                store_q.put(("frame", frame))
    for frame in rx.flush_incomplete():
        if store is not None and not frame.complete:
            from concordia.model import Gap
            try:
                from concordia.st2110 import frame_index_of
                idx = frame_index_of(fmt, frame.data)
            except Exception:
                idx = stored + 1
            store_q.put(("gap", Gap(
                source_id=ref.source_id, epoch=ref.epoch,
                after_sequence=max(0, idx - 1), missing_count=1,
                media_time_us=frame.ptp_time_ns // 1000,
                reason="sequence_skip", essence="video")))
    if store_thread is not None:
        store_q.put(None)
        store_thread.join(timeout=10)
    wall_s = time.monotonic() - wall0
    cpu_s = time.process_time() - cpu0
    active_s = (last_pkt_wall - first_pkt_wall) \
        if first_pkt_wall and last_pkt_wall else 0
    result = {
        "mode": "recv2110", "bind": f"{args.bind_ip}:{args.port}",
        "format": fmt.essence_set()["video"],
        "sdp": build_sdp(fmt, args.bind_ip, args.port,
                         domain=args.domain),
        **rx.stats.summary(),
        "wall_s": wall_s, "active_s_first_to_last_packet": active_s,
        "cpu_s_process": cpu_s,
        "cpu_percent_of_one_core": 100.0 * cpu_s / wall_s,
        "wire_bitrate_mbps_active": (
            rx.stats.bytes_received * 8 / active_s / 1e6
            if active_s else None),
        "payload_bitrate_mbps_nominal": fmt.payload_bitrate_bps / 1e6,
        "frame_latency_ms": _agg(latencies_ms),
        "frame_period_ms_from_rtp_ts": _agg(frame_periods_ms),
        "latency_clock": ("ptp-soft disciplined virtual clock"
                          if clock else "system clock"),
        "stored_in_concordia": stored,
        "store_errors": store_errors[:5],
    }
    if store is not None:
        result["concordia_audit"] = store.audit(ref.source_id)
        result["concordia_source"] = ref.to_dict()
        store.close()
    if slave is not None:
        slave_thread.join(timeout=5)
        result["ptp_slave"] = slave.stats.summary(
            settle_s=args.settle_s)
        result["ptp_virtual_clock_steps"] = clock.steps
    emit(result, args.out)


def _agg(vals):
    if not vals:
        return {"n": 0}
    mean = sum(vals) / len(vals)
    return {"n": len(vals), "mean": mean, "min": min(vals),
            "max": max(vals),
            "std": (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5}


def cmd_ptp4l_stats(args):
    emit({"mode": "ptp4l-stats",
          **parse_ptp4l_log(Path(args.log).read_text())}, args.out)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)

    p = sub.add_parser("ptp-gm")
    p.add_argument("--iface-ip", required=True)
    p.add_argument("--seconds", type=float, default=30)
    p.add_argument("--domain", type=int, default=127)
    p.add_argument("--sync-interval", type=float, default=0.125)
    p.add_argument("--priority1", type=int, default=128)
    p.add_argument("--out")
    p.set_defaults(fn=cmd_ptp_gm)

    p = sub.add_parser("ptp-slave")
    p.add_argument("--iface-ip", required=True)
    p.add_argument("--seconds", type=float, default=30)
    p.add_argument("--domain", type=int, default=127)
    p.add_argument("--initial-offset-ms", type=float, default=50.0)
    p.add_argument("--initial-skew-ppm", type=float, default=200.0)
    p.add_argument("--settle-s", type=float, default=10.0)
    p.add_argument("--conv-threshold-us", type=float, default=100.0)
    p.add_argument("--out")
    p.set_defaults(fn=cmd_ptp_slave)

    p = sub.add_parser("send2110")
    add_fmt(p)
    p.add_argument("--dest", required=True)
    p.add_argument("--port", type=int, default=5004)
    p.add_argument("--frames", type=int, default=250)
    p.add_argument("--multicast-iface-ip")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_send)

    p = sub.add_parser("recv2110")
    add_fmt(p)
    p.add_argument("--bind-ip", default="0.0.0.0")
    p.add_argument("--port", type=int, default=5004)
    p.add_argument("--seconds", type=float, default=15)
    p.add_argument("--domain", type=int, default=127)
    p.add_argument("--db")
    p.add_argument("--name", default="st2110-soft-01")
    p.add_argument("--ptp-iface-ip")
    p.add_argument("--multicast-iface-ip",
                   help="join bind-ip as multicast group on this iface")
    p.add_argument("--ptp-warmup-s", type=float, default=5.0)
    p.add_argument("--initial-offset-ms", type=float, default=50.0)
    p.add_argument("--initial-skew-ppm", type=float, default=200.0)
    p.add_argument("--settle-s", type=float, default=5.0)
    p.add_argument("--out")
    p.set_defaults(fn=cmd_recv)

    p = sub.add_parser("ptp4l-stats")
    p.add_argument("--log", required=True)
    p.add_argument("--out")
    p.set_defaults(fn=cmd_ptp4l_stats)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
