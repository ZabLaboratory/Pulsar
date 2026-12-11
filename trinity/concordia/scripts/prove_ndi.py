#!/usr/bin/env python3
"""NDI sender+receiver proof against an operator-installed runtime.

Exit 2 with a JSON blockage if no runtime is installed (the licence
gate: Mathias obtains the SDK himself, see docs/trinity/
concordia-ndi.md). Exit 0 with counted frames when a real runtime
is present. Never fabricates frames.
"""
import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from concordia.interfaces import HardwareUnavailable  # noqa: E402
from concordia.ndi import (NdiRuntime, ndi_essence_set, ndi_logical_name,  # noqa: E402
                           run_sender_receiver_proof)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=360)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--db", default=None,
                    help="also register the source + sample metadata "
                         "in this Concordia store")
    args = ap.parse_args()
    try:
        runtime = NdiRuntime()
    except HardwareUnavailable as exc:
        print(json.dumps({"ndi_proof": "blocked",
                          "reason": str(exc)}, indent=1))
        return 2
    state = {"store": None, "ref": None, "stored": 0, "seq": 0}

    def on_frame(kind, frame, raw, target):
        # Register identity on the first measured frame; store the
        # first 30 raw frames as evidence (full-rate raw NDI frames
        # do not belong in the SQLite frame store).
        if kind != "video" or not args.db or state["stored"] >= 30:
            return
        if state["store"] is None:
            from concordia.store import ConcordiaStore
            state["store"] = ConcordiaStore(args.db)
        if state["ref"] is None:
            state["ref"] = state["store"].register_source(
                target.logical_name,
                clock_domain="ndi:sender-clock",
                essence_set=ndi_essence_set(
                    frame.xres, frame.yres, frame.frame_rate_N,
                    frame.frame_rate_D),
                transport="ndi")
        from concordia.model import MediaSample
        ref = state["ref"]
        seq = state["seq"]
        state["seq"] += 1
        try:
            state["store"].put_sample(MediaSample(
                source_id=ref.source_id, epoch=ref.epoch,
                media_time_us=seq * 1_000_000 // args.fps,
                sequence=seq, duration_us=1_000_000 // args.fps,
                format_hash=ref.format_hash, essence="video"), raw)
            state["stored"] += 1
        except ValueError:
            pass  # duplicate cursor: counted by receiver, not stored

    try:
        result = run_sender_receiver_proof(
            runtime, seconds=args.seconds, width=args.width,
            height=args.height, fps=args.fps, on_frame=on_frame)
    except HardwareUnavailable as exc:
        print(json.dumps({"ndi_proof": "blocked",
                          "runtime": runtime.path,
                          "version": runtime.version,
                          "reason": str(exc)}, indent=1))
        return 2
    result["runtime"] = runtime.path
    result["version"] = runtime.version
    if state["store"] is not None and state["ref"] is not None:
        result["concordia_source_id"] = state["ref"].source_id
        result["concordia_logical_name"] = state["ref"].logical_name
        result["concordia_samples_stored"] = state["stored"]
        state["store"].close()
    runtime.close()
    print(json.dumps({"ndi_proof": "ok", **result}, indent=1,
                     default=str))
    ok = (result["received_video"] >= 0.95 * result["sent_video"]
          and result["received_audio"] > 0)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
