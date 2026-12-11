#!/usr/bin/env python3
"""Concordia SRT proof on a machine where UDP works (PC/VPS).

Three sessions, same durable identity:
 1. wrong SRT passphrase -> refused, 0 samples stored;
 2. correct passphrase, relay mode (SRT ingest -> store -> TCP TS
    egress -> ffmpeg receiver): frames, drops, added latency;
 3. reconnect on another port: same source_id, epoch+1, explicit gap.
Passphrase is generated per run, passed via environment to Concordia
(never printed). Sender uses a pre-generated MPEG-TS file with
-c copy -re when --source-file is given (near-zero encode CPU),
otherwise generates testsrc2+sine live.
Usage: python3 scripts/prove_srt.py [--seconds 8] [--port 19100]
       [--ffmpeg PATH] [--source-file file.ts]
"""
import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)
from concordia.store import ConcordiaStore  # noqa: E402


def sender_cmd(ffmpeg, port, seconds, passphrase, source_file):
    url = (f"srt://127.0.0.1:{port}?mode=caller&latency=200000"
           f"&passphrase={passphrase}")
    if source_file:
        # -readrate paces TS copy in realtime (-re bursts on TS input,
        # measured 2026-12-11: 7.8 s media in 2.9 s wall).
        return [ffmpeg, "-hide_banner", "-loglevel", "error",
                "-readrate", "1.0",
                "-stream_loop", "-1", "-i", source_file, "-t", str(seconds),
                "-map", "0:v:0", "-map", "0:a?", "-c", "copy",
                "-f", "mpegts", url]
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-re",
            "-f", "lavfi", "-i",
            f"testsrc2=size=640x360:rate=30:duration={seconds}",
            "-f", "lavfi", "-i",
            f"sine=frequency=440:sample_rate=48000:duration={seconds}",
            "-c:v", "libx264", "-preset", "ultrafast", "-tune",
            "zerolatency", "-g", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest", "-f", "mpegts", url]


def run_gateway(db, name, port, seconds, ffmpeg, passphrase, relay_port=None):
    env = dict(os.environ, CONCORDIA_SRT_PASSPHRASE=passphrase,
               CONCORDIA_FFMPEG=ffmpeg)
    cmd = [sys.executable, "-m", "concordia.cli", "--db", db,
           "relay-srt" if relay_port else "ingest-srt",
           "--name", name, "--port", str(port), "--seconds", str(seconds),
           "--audio", "--low-latency"]
    if relay_port:
        cmd += ["--egress-port", str(relay_port)]
    return subprocess.Popen(cmd, cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--port", type=int, default=19100)
    ap.add_argument("--ffmpeg", default=os.environ.get("CONCORDIA_FFMPEG",
                                                       "ffmpeg"))
    ap.add_argument("--source-file", default=None)
    ap.add_argument("--workdir", default=None)
    args = ap.parse_args()
    work = args.workdir or tempfile.mkdtemp(prefix="concordia-srt-")
    os.makedirs(work, exist_ok=True)
    db = os.path.join(work, "concordia.db")
    name = "cam-srt"
    passphrase = secrets.token_urlsafe(24)
    wrong = secrets.token_urlsafe(24)
    results = {}

    # 1. Wrong passphrase: sender must fail, nothing stored.
    gw = run_gateway(db, name, args.port, 8, args.ffmpeg, passphrase)
    time.sleep(2.0)
    bad = subprocess.run(sender_cmd(args.ffmpeg, args.port, 3, wrong,
                                    args.source_file),
                         capture_output=True, text=True, timeout=30)
    out, err = gw.communicate(timeout=30)
    results["wrong_passphrase"] = {
        "sender_exit": bad.returncode,
        "sender_stderr_tail": [line.replace(wrong, "<redacted>")
                               for line in
                               bad.stderr.strip().splitlines()[-2:]],
        "gateway": json.loads(out) if out.strip() else {"stderr": err[:300]},
    }

    # 2. Correct passphrase, relay to TCP receiver.
    received = os.path.join(work, "received.ts")
    gw = run_gateway(db, name, args.port + 1, args.seconds + 20,
                     args.ffmpeg, passphrase, relay_port=args.port + 2)
    time.sleep(2.0)
    receiver = subprocess.Popen(
        [args.ffmpeg, "-hide_banner", "-loglevel", "error",
         "-i", f"tcp://127.0.0.1:{args.port + 2}", "-map", "0", "-c",
         "copy", "-f", "mpegts", "-y", received],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    time.sleep(1.0)
    good = subprocess.run(sender_cmd(args.ffmpeg, args.port + 1,
                                     args.seconds, passphrase,
                                     args.source_file),
                          capture_output=True, text=True,
                          timeout=args.seconds + 60)
    out, err = gw.communicate(timeout=60)
    if gw.returncode != 0:
        raise RuntimeError(f"relay gateway failed: {err[:500]} {out[:500]}")
    try:
        receiver.wait(timeout=10)
    except subprocess.TimeoutExpired:
        receiver.terminate()
        receiver.wait(timeout=5)
    results["relay_session"] = {"sender_exit": good.returncode,
                                "relay": json.loads(out)}

    # 3. Reconnect, other port, ingest only.
    gw = run_gateway(db, name, args.port + 3, args.seconds + 20,
                     args.ffmpeg, passphrase)
    time.sleep(2.0)
    again = subprocess.run(sender_cmd(args.ffmpeg, args.port + 3, 4,
                                      passphrase, args.source_file),
                           capture_output=True, text=True, timeout=60)
    out, err = gw.communicate(timeout=60)
    if gw.returncode != 0:
        raise RuntimeError(f"reconnect gateway failed: {err[:500]}")
    results["reconnect_session"] = {"sender_exit": again.returncode,
                                    "gateway": json.loads(out)}

    store = ConcordiaStore(db)
    ref = store.get_by_name(name)
    results["identity"] = {
        "source_id": ref.source_id, "epoch": ref.epoch,
        "epochs": store.epoch_history(ref.source_id),
        "gaps": [g.to_dict() for g in store.gaps(ref.source_id)],
        "audit": store.audit(ref.source_id),
    }
    store.close()
    probe = subprocess.run(
        [args.ffmpeg.replace("ffmpeg", "ffprobe"), "-v", "error",
         "-count_frames", "-show_entries",
         "stream=codec_name,nb_read_frames", "-of", "json", received],
        capture_output=True, text=True)
    try:
        results["received_streams"] = json.loads(probe.stdout)["streams"]
    except Exception:
        results["received_streams"] = {"probe_stderr": probe.stderr[:300]}
    results["workdir"] = work
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
