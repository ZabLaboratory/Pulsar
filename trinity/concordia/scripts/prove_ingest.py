#!/usr/bin/env python3
"""Concordia ingest proof (VM, CPU only).

Real RTMP flow: ffmpeg testsrc2 -> libx264 -> FLV/RTMP caller ->
Concordia gateway (separate process, RTMP listener) -> durable registry +
frame store. Then this process reopens the store (simulating another
worker), rereads every frame by cursor, verifies payload hashes, and
re-ingests the same logical source on another port to prove the identity
survives process + port change (new epoch, same source_id).

Usage: python3 scripts/prove_ingest.py [--seconds 6] [--port 11935]

See prove_srt.py for SRT. Prints one JSON object with the measured figures.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)


def run_gateway(db, name, port, seconds):
    return subprocess.Popen(
        [os.environ.get("PULSAR_CONCORDIA", "pulsar-concordia"), "--db", db, "ingest-rtmp",
         "--name", name, "--port", str(port), "--seconds", str(seconds + 15)],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def run_sender(port, seconds):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re",
           "-f", "lavfi", "-i",
           f"testsrc2=size=640x360:rate=30:duration={seconds}",
           "-c:v", "libx264", "-preset", "ultrafast", "-g", "30",
           "-pix_fmt", "yuv420p", "-f", "flv",
           f"rtmp://127.0.0.1:{port}/live/cam-proof"]
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=seconds + 30)


def session(db, name, port, seconds):
    gw = run_gateway(db, name, port, seconds)
    time.sleep(3.0)  # listener up before caller connects (no TCP probe:
    # ffmpeg RTMP listen accepts a single connection, a probe would eat it)
    sender = run_sender(port, seconds)
    for _ in range(4):  # caller retry if listener was not ready yet
        if sender.returncode == 0 or "Connection refused" not in sender.stderr:
            break
        time.sleep(2.0)
        sender = run_sender(port, seconds)
    out, err = gw.communicate(timeout=seconds + 30)
    if sender.returncode != 0:
        raise RuntimeError(f"sender failed: {sender.stderr[:500]}")
    if gw.returncode != 0:
        raise RuntimeError(f"gateway failed: {err[:500]} {out[:500]}")
    return json.loads(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=6.0)
    ap.add_argument("--port", type=int, default=11935)
    ap.add_argument("--db", default=None)
    args = ap.parse_args()
    db = args.db or os.path.join(tempfile.mkdtemp(), "concordia-proof.db")

    first = session(db, "cam-proof", args.port, args.seconds)

    # Another worker/process reopens the durable store and rereads frames.
    import sqlite3
    with sqlite3.connect(db) as reader:
        samples = reader.execute(
            "SELECT sequence, media_time_us, payload, payload_sha256 FROM samples "
            "WHERE source_id=? AND epoch=? AND essence='video' ORDER BY sequence",
            (first["source_id"], first["epoch"])).fetchall()
    reader.close()
    hash_ok = bool(samples) and all(hashlib.sha256(p).hexdigest() == h
                                    for _, _, p, h in samples)
    cursors_ok = bool(samples) and all(json.loads(subprocess.check_output([
        os.environ.get("PULSAR_CONCORDIA", "pulsar-concordia"), "--db", db,
        "frame", "--name", "cam-proof", "--epoch", str(first["epoch"]),
        "--media-time-us", str(ts)]))["payload_sha256"] == h
        for _, ts, _, h in samples)
    seqs = [x[0] for x in samples]

    # Same logical source, other port, new gateway process: identity must
    # be identical, epoch must have moved (transport loss / resync).
    second = session(db, "cam-proof", args.port + 1, 2.0)

    print(json.dumps({
        "db": db,
        "first_session": first,
        "reread_frames": len(samples),
        "reread_hash_ok": hash_ok,
        "reread_by_cursor_ok": cursors_ok,
        "sequences_contiguous": seqs == list(range(len(seqs))),
        "payload_bytes_total": sum(len(p) for _, _, p, _ in samples),
        "second_session": second,
        "identity_stable_across_process_and_port":
            first["source_id"] == second["source_id"],
        "epoch_advanced_on_reconnect": second["epoch"] > first["epoch"],
    }, indent=1))


if __name__ == "__main__":
    main()
