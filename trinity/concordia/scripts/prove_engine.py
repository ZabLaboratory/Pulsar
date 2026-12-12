#!/usr/bin/env python3
"""Concordia -> Pulsar engine proof (complete version).

Real flow, all loopback:
  ffmpeg sender (testsrc2+sine, RTMP)
    -> Concordia relay (gateway ingest, durable identity, frame store,
       live-follow egress MPEG-TS/TCP)
    -> Pulsar engine (tarball Linux, ffmpeg_source tcp:// input,
       x264 encode)
    -> RTMP receiver (ffmpeg -listen, copy to FLV)

Measures: frames stored/forwarded by Concordia, added latency
(arrival->egress), Pulsar output packets/duration/monotonic PTS,
decode errors, audit zero-silent-loss.

Env: PULSAR_EXE (extracted pulsar binary) or PULSAR_TARBALL;
PULSAR_SYSLIBS optional dir with usr/lib/... (VM prerequisite libs).
Usage: python3 scripts/prove_engine.py [--seconds 15] [--port 12030]
"""
import argparse
import secrets
import base64
import hashlib
import json
import os
import pathlib
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent


def ws_connect(port):
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
               "Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n").encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = s.recv(4096)
        if not chunk:
            raise RuntimeError("ws handshake EOF")
        buf += chunk
    return s, {"buf": buf.split(b"\r\n\r\n", 1)[1]}


def ws_send(s, payload):
    data = json.dumps(payload).encode()
    header = bytearray([0x81])
    n = len(data)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header += struct.pack(">H", n)
    else:
        header.append(0x80 | 127)
        header += struct.pack(">Q", n)
    mask = os.urandom(4)
    header += mask
    s.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))


def ws_recv(s, state, timeout=15):
    s.settimeout(timeout)
    buf = state["buf"]
    while True:
        while len(buf) < 2:
            chunk = s.recv(4096)
            if not chunk:
                raise RuntimeError("ws EOF")
            buf += chunk
        opcode, ln, off = buf[0] & 0x0F, buf[1] & 0x7F, 2
        if ln == 126:
            while len(buf) < off + 2:
                buf += s.recv(4096)
            ln = struct.unpack(">H", buf[off:off + 2])[0]
            off += 2
        elif ln == 127:
            while len(buf) < off + 8:
                buf += s.recv(4096)
            ln = struct.unpack(">Q", buf[off:off + 8])[0]
            off += 8
        while len(buf) < off + ln:
            chunk = s.recv(65536)
            if not chunk:
                raise RuntimeError("ws EOF mid-frame")
            buf += chunk
        payload, buf = buf[off:off + ln], buf[off + ln:]
        state["buf"] = buf
        if opcode == 9:
            s.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
            continue
        if opcode == 1:
            return json.loads(payload.decode())
        if opcode == 8:
            raise RuntimeError("ws close")


class Client:
    def __init__(self, port, password):
        self.sock, self.state = ws_connect(port)
        hello = ws_recv(self.sock, self.state)
        auth = hello.get("d", {}).get("authentication", {})
        identify = {"op": 1, "d": {"rpcVersion": 1,
                                   "eventSubscriptions": 2047}}
        if auth:
            secret = base64.b64encode(hashlib.sha256(
                (password + auth["salt"]).encode()).digest()).decode()
            identify["d"]["authentication"] = base64.b64encode(
                hashlib.sha256((secret + auth["challenge"]).encode())
                .digest()).decode()
        ws_send(self.sock, identify)
        ws_recv(self.sock, self.state)
        self.n = 0

    def request(self, typ, data=None, timeout=20):
        self.n += 1
        rid = f"concordia-{self.n}-{typ}"
        ws_send(self.sock, {"op": 6, "d": {"requestType": typ,
                                           "requestId": rid,
                                           "requestData": data or {}}})
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = ws_recv(self.sock, self.state,
                          timeout=max(1, deadline - time.time()))
            if msg.get("op") == 5:
                continue
            d = msg.get("d", {})
            if msg.get("op") == 7 and d.get("requestId") == rid:
                status = d.get("requestStatus", {})
                if status.get("result") is not True:
                    raise RuntimeError(f"{typ} failed: {status}")
                return d.get("responseData") or {}
        raise TimeoutError(typ)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def wait_log(path, needle, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists() and needle in path.read_text(errors="replace"):
            return
        time.sleep(0.2)
    raise TimeoutError(f"{needle} not in {path}")


def analyze(flv):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "packet=codec_type,pts_time,flags", "-of", "json", str(flv)],
        capture_output=True, text=True)
    packets = json.loads(probe.stdout).get("packets", [])
    out = {}
    for kind in ("video", "audio"):
        pk = [p for p in packets if p["codec_type"] == kind]
        pts = [float(p["pts_time"]) for p in pk if "pts_time" in p]
        out[kind] = {
            "packets": len(pk),
            "first_pts": pts[0] if pts else None,
            "last_pts": pts[-1] if pts else None,
            "span_s": round(pts[-1] - pts[0], 3) if len(pts) > 1 else 0,
            "monotone_pts": all(pts[i] >= pts[i - 1]
                                for i in range(1, len(pts))),
            "max_gap_s": max([round(pts[i] - pts[i - 1], 3)
                              for i in range(1, len(pts))], default=0),
        }
    out["keyframes"] = sum(1 for p in packets
                           if p["codec_type"] == "video"
                           and "K" in p.get("flags", ""))
    dec = subprocess.run(["ffmpeg", "-v", "error", "-i", str(flv),
                          "-f", "null", "-"], capture_output=True, text=True)
    out["decode_exit"] = dec.returncode
    out["decode_errors"] = dec.stderr.strip().splitlines()[:5]
    vol = subprocess.run(
        ["ffmpeg", "-i", str(flv), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True)
    out["mean_volume"] = [line.split("mean_volume:")[-1].strip()
                          for line in vol.stderr.splitlines()
                          if "mean_volume" in line]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=15.0)
    ap.add_argument("--port", type=int, default=12030)
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--display", type=int, default=97)
    args = ap.parse_args()
    work = pathlib.Path(args.workdir or
                        tempfile.mkdtemp(prefix="concordia-engine-"))
    work.mkdir(parents=True, exist_ok=True)
    ingest_port, egress_port = args.port, args.port + 1
    platform_port, ws_port = args.port + 2, args.port + 25
    password = secrets.token_hex(12)  # per-run, loopback harness only

    exe = os.environ.get("PULSAR_EXE")
    if not exe:
        tarball = pathlib.Path(os.environ.get(
            "PULSAR_TARBALL",
            str(pathlib.Path.home() / "workspace/pulsar-linux/"
                "dist-integration/pulsar-linux-x64-sans-browser.tar.gz")))
        extract = work / "extract"
        extract.mkdir(exist_ok=True)
        with tarfile.open(tarball) as tf:
            tf.extractall(extract)
        exe = str(next(extract.rglob("bin/pulsar")))
    db = str(work / "concordia.db")
    received = work / "received.flv"

    xvfb = subprocess.Popen(
        ["Xvfb", f":{args.display}", "-screen", "0", "1280x1024x24",
         "-nolisten", "tcp"], stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    procs = []
    try:
        time.sleep(1.5)
        # Platform receiver (local RTMP, said as such).
        receiver_log = open(work / "receiver.log", "wb")
        receiver = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-listen", "1",
             "-timeout", "120", "-i",
             f"rtmp://127.0.0.1:{platform_port}/live", "-map", "0",
             "-c", "copy", "-f", "flv", "-y", str(received)],
            stdout=receiver_log, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL)
        procs.append(receiver)
        # Concordia relay: ingest + store + egress.
        relay = subprocess.Popen(
            [os.environ.get("PULSAR_CONCORDIA", "pulsar-concordia"), "--db", db,
             "relay-rtmp", "--name", "cam-engine", "--port",
             str(ingest_port), "--egress-port", str(egress_port),
             "--seconds", str(args.seconds + 30), "--audio"],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True)
        procs.append(relay)
        time.sleep(2.0)
        # Pulsar engine.
        state = work / "state"
        state.mkdir(exist_ok=True)
        env = dict(os.environ)
        syslibs = os.environ.get("PULSAR_SYSLIBS")
        if syslibs:
            base = pathlib.Path(syslibs)
            env["LD_LIBRARY_PATH"] = (
                str(base / "usr/lib/x86_64-linux-gnu") + ":" +
                str(base / "usr/lib/x86_64-linux-gnu/libproxy") + ":" +
                env.get("LD_LIBRARY_PATH", ""))
            env["QT_PLUGIN_PATH"] = str(
                base / "usr/lib/x86_64-linux-gnu/qt6/plugins")
            env["__EGL_VENDOR_LIBRARY_DIRS"] = str(
                base / "usr/share/glvnd/egl_vendor.d")
            env["LIBGL_DRIVERS_PATH"] = str(
                base / "usr/lib/x86_64-linux-gnu/dri")
        env.update({"DISPLAY": f":{args.display}",
                    "PULSAR_RUNTIME_ROOT": str(state),
                    "PULSAR_PORT": str(ws_port),
                    "PULSAR_PASSWORD": password,
                    "PULSAR_RUNTIME_INSTANCE_ID": "concordia-engine-proof",
                    "PULSAR_RESOLUTION": "640x360", "PULSAR_FPS": "30",
                    "PULSAR_VIDEO_ENCODER": "x264",
                    "PULSAR_VIDEO_BITRATE": "1200",
                    "PULSAR_VIDEO_PRESET": "ultrafast",
                    "PULSAR_AUDIO_BITRATE": "128"})
        engine_log_path = work / "engine.log"
        engine_log = open(engine_log_path, "wb")
        engine = subprocess.Popen([exe], stdout=engine_log,
                                  stderr=subprocess.STDOUT, env=env,
                                  start_new_session=True)
        procs.append(engine)
        wait_log(engine_log_path, "PULSAR_READY", 90)
        client = Client(ws_port, password)
        client.request("CreateScene", {"sceneName": "Concordia"})
        # The engine input IS the Concordia egress: identity + frame
        # store feed Pulsar, not a direct camera/RTMP input.
        client.request("CreateInput", {
            "sceneName": "Concordia", "inputName": "ConcordiaCam",
            "inputKind": "ffmpeg_source",
            "inputSettings": {
                "input": f"tcp://127.0.0.1:{egress_port}",
                "is_local_file": False, "looping": False,
                "close_when_inactive": False,
                "restart_on_activate": False, "hw_decode": False,
                "buffering_mb": 2, "reconnect_delay_sec": 2},
            "sceneItemEnabled": True})
        client.request("SetCurrentProgramScene", {"sceneName": "Concordia"})
        client.request("SetStreamServiceSettings", {
            "streamServiceType": "rtmp_custom",
            "streamServiceSettings": {
                "server": f"rtmp://127.0.0.1:{platform_port}/live",
                "key": "concordia-local"}})
        # Sender starts after engine input is connected to egress, so
        # playout pacing and engine consumption overlap live.
        sender = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re",
             "-f", "lavfi", "-i",
             f"testsrc2=size=640x360:rate=30:duration={args.seconds}",
             "-f", "lavfi", "-i",
             f"sine=frequency=440:sample_rate=48000:"
             f"duration={args.seconds}",
             "-c:v", "libx264", "-preset", "ultrafast", "-tune",
             "zerolatency", "-g", "30", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "128k", "-shortest", "-f", "flv",
             f"rtmp://127.0.0.1:{ingest_port}/live/cam-engine"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        procs.append(sender)
        time.sleep(2.0)
        client.request("StartStream")
        deadline = time.time() + 30
        active = False
        while time.time() < deadline:
            if client.request("GetStreamStatus").get("outputActive"):
                active = True
                break
            time.sleep(0.5)
        if not active:
            raise RuntimeError("Pulsar stream never active")
        stream_status = client.request("GetStreamStatus")
        sender_err = sender.communicate(timeout=args.seconds + 60)[1]
        if sender.returncode != 0:
            raise RuntimeError(f"sender failed: {sender_err[:500]}")
        time.sleep(3.0)  # drain egress tail through engine
        try:
            final_status = client.request("GetStreamStatus")
        except Exception:
            final_status = {}
        client.request("StopStream")
        time.sleep(2.0)
        client.close()
        out, err = relay.communicate(timeout=60)
        if relay.returncode != 0:
            raise RuntimeError(f"relay failed: {err[:500]} {out[:500]}")
        relay_stats = json.loads(out)
        try:
            receiver.wait(timeout=15)
        except subprocess.TimeoutExpired:
            receiver.terminate()
            receiver.wait(timeout=5)
        print(json.dumps({
            "workdir": str(work),
            "engine_exe": exe,
            "stream_status_start": stream_status,
            "stream_status_end": final_status,
            "concordia": relay_stats,
            "pulsar_output": analyze(received),
            "received_bytes": received.stat().st_size
            if received.exists() else 0,
        }, indent=1))
    finally:
        for proc in reversed(procs):
            try:
                if proc.poll() is None:
                    if proc.args and str(proc.args[0]).endswith("pulsar") \
                            and os.name == "posix":
                        os.killpg(proc.pid, signal.SIGTERM)
                    else:
                        proc.terminate()
                    proc.wait(timeout=8)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        xvfb.terminate()


if __name__ == "__main__":
    main()
