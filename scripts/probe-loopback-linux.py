#!/usr/bin/env python3
"""Etape 2 -- loopback + graceful-shutdown probe for the Linux pulsar binary.

Stdlib only (no `websockets` package on this VM). Starts Xvfb directly
(no xvfb-run wrapper: it does not exec, so a SIGTERM would kill the
wrapper and orphan pulsar), waits for PULSAR_READY, speaks obs-websocket
v5 (Hello / Identify with auth / GetVersion / GetSceneList) on 127.0.0.1,
checks a second instance with the same PULSAR_RUNTIME_INSTANCE_ID is
refused (flock lease, C5), then SIGTERMs the first instance (C4) and
checks it exits 0 with the graceful-shutdown marker.

Usage: python3 scripts/probe-loopback-linux.py [--exe PATH] [--port N]
Exit 0 = all checks pass, 1 = failure, with one line per check.
Requires an X server (Xvfb) and the rundir layout from
scripts/build-linux-pulsar.sh. No GPU needed: libobs-opengl runs on
Mesa llvmpipe (software GL).
"""
import argparse
import base64
import pathlib
import hashlib
import json
import os
import re
import signal
import socket
import struct
import subprocess
import sys
import time

READY_RE = re.compile(r"^PULSAR_READY ws=(\S+) password=(\S+)$")
PASSWORD = "testpassword12345678"
PORT = 4455


def ws_connect(host, port):
    s = socket.create_connection((host, port), timeout=5)
    key = base64.b64encode(os.urandom(16)).decode()
    req = (
        f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: obswebsocket.json\r\n\r\n"
    )
    s.sendall(req.encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = s.recv(4096)
        if not chunk:
            raise RuntimeError("handshake EOF")
        buf += chunk
    if b"101" not in buf.split(b"\r\n")[0]:
        raise RuntimeError(f"handshake failed: {buf[:200]!r}")
    # The Hello frame may share the TCP segment with the 101 response;
    # keep the bytes after the header terminator for ws_recv_msg, or
    # the Hello read hangs until timeout (intermittent).
    return s, buf.split(b"\r\n\r\n", 1)[1]


def ws_send(s, payload: bytes):
    header = bytearray([0x81])
    n = len(payload)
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
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    s.sendall(bytes(header) + masked)


def ws_recv_msg(s, timeout=10, state=None):
    s.settimeout(timeout)
    buf = state.get("buf", b"") if state is not None else b""
    while True:
        # Read one frame (server frames are unmasked, unfragmented here).
        while len(buf) < 2:
            chunk = s.recv(4096)
            if not chunk:
                raise RuntimeError("ws EOF")
            buf += chunk
        b1, b2 = buf[0], buf[1]
        opcode = b1 & 0x0F
        ln = b2 & 0x7F
        off = 2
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
        payload = buf[off:off + ln]
        buf = buf[off + ln:]
        if state is not None:
            state["buf"] = buf
        if opcode == 9:  # ping -> pong
            s.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
            continue
        if opcode == 1:
            return json.loads(payload.decode())
        # ignore continuation/close/binary, keep reading
        if opcode == 8:
            raise RuntimeError("ws close frame")


def obs_auth(password, salt, challenge):
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    default_exe = (repo_root.parent / "obs-studio-build" / "build_ubuntu"
                   / "rundir" / "Debug" / "bin" / "pulsar")
    ap.add_argument("--exe", default=str(default_exe))
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--work-dir", default=str(repo_root.parent / "run-test"))
    args = ap.parse_args()

    work = args.work_dir
    os.makedirs(work, exist_ok=True)
    state = os.path.join(work, "state")
    env = dict(os.environ)
    env.update({
        "PULSAR_RUNTIME_ROOT": state,
        "PULSAR_PORT": str(args.port),
        "PULSAR_PASSWORD": PASSWORD,
        "PULSAR_RUNTIME_INSTANCE_ID": "etape2-loopback-probe",
    })
    log_path = os.path.join(work, "probe-boot.log")
    logf = open(log_path, "wb")
    # No xvfb-run wrapper: it does not exec, so a SIGTERM sent to the
    # Popen child would kill the wrapper and orphan pulsar. Start Xvfb
    # directly and hand pulsar its DISPLAY instead. Pick a free display
    # number: a stale Xvfb left by an earlier killed run still owns its
    # socket (and its Xauthority), and DISPLAY pointing at it fails with
    # "Authorization required, but no authorization protocol specified".
    display = None
    for candidate in range(90, 180):
        if not os.path.exists(f"/tmp/.X11-unix/X{candidate}"):
            display = candidate
            break
    if display is None:
        print("error: no free X display number")
        return 1
    xvfb = subprocess.Popen(["Xvfb", f":{display}", "-screen", "0", "1280x1024x24",
                             "-nolisten", "tcp"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    env["DISPLAY"] = f":{display}"
    for _ in range(50):
        if os.path.exists(f"/tmp/.X11-unix/X{display}"):
            break
        time.sleep(0.1)
    proc = subprocess.Popen([args.exe], stdout=logf, stderr=subprocess.STDOUT, env=env)
    ok = True
    try:
        # --- wait for PULSAR_READY
        ready = None
        deadline = time.time() + 60
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            with open(log_path, "rb") as f:
                for line in f.read().decode(errors="replace").splitlines():
                    m = READY_RE.match(line.strip())
                    if m:
                        ready = m
                        break
            if ready:
                break
            time.sleep(0.5)
        ok &= check("boot PULSAR_READY", bool(ready),
                    f"exit={proc.poll()}" if proc.poll() is not None else "")
        if not ready:
            print(open(log_path).read()[-3000:])
            return 1
        ws_url = ready.group(1)
        port = int(ws_url.rsplit(":", 1)[1])
        ok &= check("ready url is loopback", "127.0.0.1" in ws_url, ws_url)

        # --- obs-websocket v5 handshake + auth + GetVersion
        s, leftover = ws_connect("127.0.0.1", port)
        ws_state = {"buf": leftover}
        hello = ws_recv_msg(s, state=ws_state)
        ok &= check("Hello op==0", hello.get("op") == 0, f"op={hello.get('op')}")
        auth = hello.get("d", {}).get("authentication", {})
        identify = {"op": 1, "d": {"rpcVersion": 1, "eventSubscriptions": 0}}
        if auth:
            identify["d"]["authentication"] = obs_auth(
                PASSWORD, auth["salt"], auth["challenge"])
            ok &= check("Hello carries auth challenge", True,
                        f"salt={auth['salt'][:8]}...")
        ws_send(s, json.dumps(identify).encode())
        identified = ws_recv_msg(s, state=ws_state)
        ok &= check("Identified op==2", identified.get("op") == 2,
                    f"op={identified.get('op')} d={identified.get('d')}")
        ws_send(s, json.dumps({"op": 6, "d": {
            "requestType": "GetVersion", "requestId": "etape2-1"}}).encode())
        resp = ws_recv_msg(s, state=ws_state)
        data = resp.get("d", {}).get("responseData", {})
        ok &= check("GetVersion ok", resp.get("d", {}).get("requestStatus", {}).get("result") is True
                    and "obsVersion" in data,
                    f"obsVersion={data.get('obsVersion')} "
                    f"wsVersion={data.get('obsWebSocketVersion')}")
        ws_send(s, json.dumps({"op": 6, "d": {
            "requestType": "GetSceneList", "requestId": "etape2-2"}}).encode())
        resp2 = ws_recv_msg(s, state=ws_state)
        r2 = resp2.get("d", {}).get("requestStatus", {})
        ok &= check("GetSceneList answered", "result" in r2,
                    f"result={r2.get('result')} code={r2.get('code')}")
        s.close()

        # --- non-loopback connect must fail (loopback-only bind)
        try:
            hostname = socket.gethostname()
            ext = socket.gethostbyname(hostname)
        except OSError:
            ext = None
        if ext and ext != "127.0.0.1":
            try:
                probe = socket.create_connection((ext, port), timeout=3)
                probe.close()
                ok &= check("non-loopback refused", False, f"connected to {ext}")
            except OSError as e:
                ok &= check("non-loopback refused", True, f"{ext}: {e}")
        else:
            print("[SKIP] non-loopback refused (no routable local address)")

        # --- second instance, same instance id -> refused (C5 flock)
        env2 = dict(env)
        proc2 = subprocess.Popen(
            [args.exe],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env2)
        try:
            out2, _ = proc2.communicate(timeout=30)
            text2 = out2.decode(errors="replace")
            ok &= check("same-id second instance refused", proc2.returncode == 1
                        and "PULSAR_RUNTIME_COLLISION" in text2,
                        f"exit={proc2.returncode}")
        except subprocess.TimeoutExpired:
            proc2.kill()
            proc2.wait()
            ok &= check("same-id second instance refused", False, "still running")

        # --- SIGTERM graceful shutdown (C4)
        proc.send_signal(signal.SIGTERM)
        try:
            rc = proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait()
            ok &= check("SIGTERM exits promptly", False, "had to SIGKILL")
        else:
            ok &= check("SIGTERM exit code 0", rc == 0, f"exit={rc}")
        logf.flush()
        log_text = open(log_path, errors="replace").read()
        ok &= check("shutdown marker in log", "[pulsar-headless] shutting down" in log_text)
        ok &= check("leases released", "lease=released" in log_text)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        logf.close()
        xvfb.terminate()
        try:
            xvfb.wait(timeout=5)
        except subprocess.TimeoutExpired:
            xvfb.kill()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
