"""Concordia CLI: ingest-srt / ingest-rtmp / sources / inspect (JSON)."""
from __future__ import annotations

import argparse
import json
import sys

from .gateway import FfmpegGateway
from .store import ConcordiaStore


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="concordia")
    p.add_argument("--db", required=True,
                   help="registry/frame-store SQLite file")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, help_ in (("ingest-srt", "SRT listener ingest"),
                        ("ingest-rtmp", "RTMP listener ingest")):
        ing = sub.add_parser(name, help=help_)
        ing.add_argument("--name", required=True, help="logical source name")
        ing.add_argument("--port", type=int, required=True)
        ing.add_argument("--seconds", type=float, default=30.0)
        ing.add_argument("--width", type=int, default=640)
        ing.add_argument("--height", type=int, default=360)
        ing.add_argument("--fps", type=int, default=30)
        ing.add_argument("--max-frames", type=int, default=0)
    sub.add_parser("sources", help="list registry")
    insp = sub.add_parser("inspect", help="inspect one source")
    insp.add_argument("--name", required=True)

    args = p.parse_args(argv)
    store = ConcordiaStore(args.db, max_frames_per_source=
                           getattr(args, "max_frames", 0))
    try:
        if args.cmd in ("ingest-srt", "ingest-rtmp"):
            essence = {"video": {"codec": "h264", "width": args.width,
                                 "height": args.height, "fps": args.fps}}
            gw = FfmpegGateway(store, args.name, essence,
                               nominal_duration_us=round(1_000_000 / args.fps))
            run = gw.run_srt_listener if args.cmd == "ingest-srt" \
                else gw.run_rtmp_listener
            print(json.dumps(run(args.port, max_seconds=args.seconds),
                             indent=1))
        elif args.cmd == "sources":
            print(json.dumps([s.to_dict() for s in store.list_sources()],
                             indent=1))
        elif args.cmd == "inspect":
            ref = store.get_by_name(args.name)
            if ref is None:
                print(json.dumps({"error": f"unknown source {args.name}"}))
                return 1
            print(json.dumps({
                "source": ref.to_dict(),
                "epochs": store.epoch_history(ref.source_id),
                "samples_total": store.count_samples(ref.source_id),
                "gaps": [g.to_dict() for g in store.gaps(ref.source_id)],
            }, indent=1))
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
