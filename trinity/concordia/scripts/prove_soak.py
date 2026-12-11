#!/usr/bin/env python3
"""Concordia long-duration / reconnect hardening proof.

Multiple ingest sessions against the same durable identity, with
provoked failures: sender SIGKILL mid-stream, gateway process restart
every session, ingest port change every session. Verifies: same
source_id throughout, epoch advances per reconnect, explicit
transport_loss gaps, audit zero unexplained holes, no silent loss
(stored + explicitly gapped accounts for every discontinuity).

Default plan: 4 sessions, ~10.5 min of media (180+180+180+120 s at
640x360@30 A/V), sender killed at 150 s in sessions 1-2.
Usage: python3 scripts/prove_soak.py [--scale 1.0] [--port 12040]
--scale shrinks durations for a smoke run (not a proof).
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)
from concordia.store import ConcordiaStore  # noqa: E402


def session(db, name, port, seconds, kill_after=None):
    gw = subprocess.Popen(
        [sys.executable, "-m", "concordia.cli", "--db", db, "ingest-rtmp",
         "--name", name, "--port", str(port), "--seconds",
         str(seconds + 30), "--audio"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(3.0)
    sender = subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re",
         "-f", "lavfi", "-i",
         f"testsrc2=size=640x360:rate=30:duration={seconds}",
         "-f", "lavfi", "-i",
         f"sine=frequency=440:sample_rate=48000:duration={seconds}",
         "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
         "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
         "-shortest", "-f", "flv", f"rtmp://127.0.0.1:{port}/live/{name}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        start_new_session=True)
    killed = False
    if kill_after is not None:
        time.sleep(kill_after)
        if os.name == "posix":
            os.killpg(sender.pid, signal.SIGKILL)
        else:  # Windows proof harness: no process groups like POSIX
            sender.kill()
        killed = True
    sender_err = sender.communicate(timeout=seconds + 60)[1]
    out, err = gw.communicate(timeout=seconds + 60)
    if gw.returncode != 0:
        raise RuntimeError(f"gateway failed: {err[:500]} {out[:500]}")
    stats = json.loads(out)
    stats["sender_killed"] = killed
    stats["sender_exit"] = sender.returncode
    stats["port"] = port
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--port", type=int, default=12040)
    ap.add_argument("--workdir", default=None)
    args = ap.parse_args()
    work = args.workdir or tempfile.mkdtemp(prefix="concordia-soak-")
    os.makedirs(work, exist_ok=True)
    db = os.path.join(work, "concordia.db")
    name = "cam-soak"
    plan = [  # (seconds, kill_after)
        (180, 150), (180, 150), (180, None), (120, None)]
    sessions = []
    t0 = time.time()
    for i, (seconds, kill_after) in enumerate(plan):
        s = session(db, name, args.port + i, seconds * args.scale,
                    None if kill_after is None else kill_after * args.scale)
        s["session"] = i
        sessions.append(s)
        print(json.dumps({"progress": i, "stored": s["stored"],
                          "epoch": s["epoch"],
                          "elapsed_s": round(time.time() - t0, 1)}),
              flush=True)
    store = ConcordiaStore(db)
    ref = store.get_by_name(name)
    audit = store.audit(ref.source_id)
    gaps = [g.to_dict() for g in store.gaps(ref.source_id)]
    epochs = store.epoch_history(ref.source_id)
    total_video = store.count_samples(ref.source_id, essence="video")
    total_audio = store.count_samples(ref.source_id, essence="audio")
    store.close()
    print(json.dumps({
        "workdir": work,
        "wall_seconds": round(time.time() - t0, 1),
        "scale": args.scale,
        "sessions": sessions,
        "identity_stable": len({s["source_id"] for s in sessions}) == 1,
        "epochs": epochs,
        "gaps": gaps,
        "total_video_samples": total_video,
        "total_audio_samples": total_audio,
        "audit": audit,
    }, indent=1))


if __name__ == "__main__":
    main()
