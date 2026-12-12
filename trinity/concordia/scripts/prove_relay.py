#!/usr/bin/env python3
"""Concordia relay proof: RTMP sender (A/V) -> Concordia gateway ->
durable identity + frame store -> live-follow egress (MPEG-TS/TCP) ->
ffmpeg receiver. Measures frames in/out, drops, added latency
(arrival->egress per sample), audit zero-silent-loss.
Usage: python3 scripts/prove_relay.py [--seconds 10] [--port 12020]
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--port", type=int, default=12020)
    ap.add_argument("--workdir", default=None)
    args = ap.parse_args()
    work = args.workdir or tempfile.mkdtemp(prefix="concordia-relay-")
    os.makedirs(work, exist_ok=True)
    db = os.path.join(work, "concordia.db")
    received = os.path.join(work, "received.ts")
    ingest_port, egress_port = args.port, args.port + 1

    relay = subprocess.Popen(
        [os.environ.get("PULSAR_CONCORDIA", "pulsar-concordia"), "--db", db, "relay-rtmp",
         "--name", "cam-relay", "--port", str(ingest_port),
         "--egress-port", str(egress_port), "--seconds",
         str(args.seconds + 20), "--audio"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(2.0)
    receiver = subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-loglevel", "error",
         "-i", f"tcp://127.0.0.1:{egress_port}", "-map", "0", "-c", "copy",
         "-f", "mpegts", "-y", received],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    time.sleep(1.0)
    sender = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re",
         "-f", "lavfi", "-i",
         f"testsrc2=size=640x360:rate=30:duration={args.seconds}",
         "-f", "lavfi", "-i",
         f"sine=frequency=440:sample_rate=48000:duration={args.seconds}",
         "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
         "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
         "-shortest", "-f", "flv",
         f"rtmp://127.0.0.1:{ingest_port}/live/cam-relay"],
        capture_output=True, text=True, timeout=args.seconds + 60)
    if sender.returncode != 0:
        raise RuntimeError(f"sender failed: {sender.stderr[:500]}")
    out, err = relay.communicate(timeout=60)
    if relay.returncode != 0:
        raise RuntimeError(f"relay failed: {err[:500]} {out[:500]}")
    try:
        receiver.wait(timeout=10)
    except subprocess.TimeoutExpired:
        receiver.terminate()
        receiver.wait(timeout=5)
    stats = json.loads(out)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-show_entries",
         "stream=codec_name,nb_read_frames", "-of", "json", received],
        capture_output=True, text=True)
    streams = json.loads(probe.stdout).get("streams", [])
    decode = subprocess.run(["ffmpeg", "-v", "error", "-i", received,
                             "-f", "null", "-"], capture_output=True,
                            text=True)
    print(json.dumps({
        "workdir": work, "relay": stats,
        "received_streams": streams,
        "received_bytes": os.path.getsize(received),
        "decode_exit": decode.returncode,
        "decode_errors": decode.stderr.strip().splitlines()[:5],
    }, indent=1))


if __name__ == "__main__":
    main()
