"""Concordia CLI (JSON): ingest-srt / ingest-rtmp / relay / sources /
inspect / audit / interfaces."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .gateway import FfmpegGateway
from .interfaces import describe_all
from .relay import run_relay
from .store import ConcordiaStore


def _essence(args) -> dict:
    essence = {"video": {"codec": "h264", "width": args.width,
                         "height": args.height, "fps": args.fps}}
    if getattr(args, "audio", False):
        essence["audio"] = {"codec": "aac", "sample_rate": 48000,
                            "channels": 2}
    return essence


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="concordia")
    p.add_argument("--db", required=True,
                   help="registry/frame-store SQLite file")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, help_ in (("ingest-srt", "SRT listener ingest"),
                        ("ingest-rtmp", "RTMP listener ingest"),
                        ("relay-srt", "SRT ingest -> store -> TCP TS egress"),
                        ("relay-rtmp", "RTMP ingest -> store -> TCP TS egress")):
        ing = sub.add_parser(name, help=help_)
        ing.add_argument("--name", required=True, help="logical source name")
        ing.add_argument("--port", type=int, required=True)
        ing.add_argument("--seconds", type=float, default=30.0)
        ing.add_argument("--width", type=int, default=640)
        ing.add_argument("--height", type=int, default=360)
        ing.add_argument("--fps", type=int, default=30)
        ing.add_argument("--audio", action="store_true",
                         help="declare+store AAC audio essence")
        ing.add_argument("--max-frames", type=int, default=0)
        ing.add_argument("--bind", default="127.0.0.1")
        ing.add_argument("--allow-remote", action="store_true",
                         help="allow non-loopback bind (SRT then requires "
                              "CONCORDIA_SRT_PASSPHRASE)")
        ing.add_argument("--low-latency", action="store_true",
                         help="ffmpeg nobuffer probing: live delivery, "
                              "may drop head frames (default: complete)")
        ing.add_argument("--ffmpeg", default=os.environ.get(
            "CONCORDIA_FFMPEG", "ffmpeg"))
        if name.startswith("relay"):
            ing.add_argument("--egress-port", type=int, required=True,
                             help="loopback TCP MPEG-TS egress for Pulsar "
                                  "ffmpeg_source tcp://127.0.0.1:<port>")
            ing.add_argument("--jitter-buffer-ms", type=int, default=300)
    sub.add_parser("sources", help="list registry")
    sub.add_parser("interfaces", help="gateway/hardware interface contracts")
    insp = sub.add_parser("inspect", help="inspect one source")
    insp.add_argument("--name", required=True)
    aud = sub.add_parser("audit", help="zero-silent-loss audit of a source")
    aud.add_argument("--name", required=True)

    args = p.parse_args(argv)
    if args.cmd == "interfaces":
        print(json.dumps(describe_all(), indent=1))
        return 0
    if args.cmd.startswith("relay"):
        print(json.dumps(run_relay(
            args.db, args.name,
            "srt" if args.cmd == "relay-srt" else "rtmp",
            args.port, args.egress_port, args.seconds, _essence(args),
            fps=args.fps, ffmpeg=args.ffmpeg, host=args.bind,
            allow_remote=args.allow_remote,
            jitter_buffer_ms=args.jitter_buffer_ms,
            max_frames_per_source=args.max_frames,
            low_latency=args.low_latency), indent=1))
        return 0
    store = ConcordiaStore(args.db, max_frames_per_source=
                           getattr(args, "max_frames", 0))
    try:
        if args.cmd in ("ingest-srt", "ingest-rtmp"):
            gw = FfmpegGateway(store, args.name, _essence(args),
                               nominal_duration_us=round(1_000_000 / args.fps))
            run = gw.run_srt_listener if args.cmd == "ingest-srt" \
                else gw.run_rtmp_listener
            print(json.dumps(run(args.port, max_seconds=args.seconds,
                                 ffmpeg=args.ffmpeg, host=args.bind,
                                 allow_remote=args.allow_remote,
                                 low_latency=args.low_latency), indent=1))
        elif args.cmd == "sources":
            print(json.dumps([s.to_dict() for s in store.list_sources()],
                             indent=1))
        elif args.cmd in ("inspect", "audit"):
            ref = store.get_by_name(args.name)
            if ref is None:
                print(json.dumps({"error": f"unknown source {args.name}"}))
                return 1
            if args.cmd == "audit":
                print(json.dumps(store.audit(ref.source_id), indent=1))
            else:
                print(json.dumps({
                    "source": ref.to_dict(),
                    "epochs": store.epoch_history(ref.source_id),
                    "samples_total": store.count_samples(ref.source_id),
                    "samples_video": store.count_samples(
                        ref.source_id, essence="video"),
                    "samples_audio": store.count_samples(
                        ref.source_id, essence="audio"),
                    "gaps": [g.to_dict() for g in store.gaps(ref.source_id)],
                    "audit": store.audit(ref.source_id),
                }, indent=1))
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
