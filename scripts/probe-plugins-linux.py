#!/usr/bin/env python3
"""Etape 3 -- portable-plugin registration probe for the Linux binary.

Connect-only (run-probes.sh spawns the shared `pulsar` instance):
verifies the four iteration-3 plugins actually LOAD and register, not
just compile --

  - pulsar-multi-stream: vendor `pulsar` GetCapabilities answers, the
    encoder family list contains no `amf` (D3: no obs-amd on Linux,
    absence handled, not advertised), capabilities.nv_filters reports
    every Maxine SDK unusable (C9 Linux stub), GetDestinations answers,
    GetNvidiaGpuUsage reports available=false cleanly.
  - pulsar-scene-source: vendor `pulsar-scene` GetCaptureSource answers
    with the boot default kind.
  - pulsar-capture-effects: `pulsar_capture_effects` and
    `pulsar_object_blend` are in GetSourceFilterKindList.
  - pulsar-camera-effects: `pulsar_vignette_filter` is in
    GetSourceFilterKindList.
  - pulsar-browser (chantier 5, only with --expect-browser /
    PULSAR_EXPECT_BROWSER=1): `browser_source` is in
    GetInputKindList, i.e. the CEF plugin loaded and registered.
    Default off so the v1 probe set is unchanged when the browser
    plugin is not built.

Stdlib only (no `websockets` package needed), same minimal v5 client
as probe-loopback-linux.py. No GPU, no encode, no capture: filter
creation/rendering is a GPU-machine proof, not simulated here.

Usage: python3 scripts/probe-plugins-linux.py --port N --password PW
Exit 0 = all checks pass, 1 = failure, one line per check.
"""
import argparse
import base64
import hashlib
import json
import os
import socket
import struct
import sys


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
    # whatever follows the header terminator is already frame bytes and
    # must seed the receiver, or the Hello read hangs until timeout
    # (intermittent, ~half of runs on this VM).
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
    s.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


def ws_recv_msg(s, timeout=15, state=None):
    # `state` carries leftover bytes between calls: TCP may coalesce two
    # frames into one recv(), and dropping the tail would hang the next
    # read until timeout (observed once in run-probes.sh).
    s.settimeout(timeout)
    buf = state.get("buf", b"") if state is not None else b""
    while True:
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
        if opcode == 8:
            raise RuntimeError("ws close frame")


def obs_auth(password, salt, challenge):
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    return bool(ok)


class Client:
    def __init__(self, port, password):
        self.s, leftover = ws_connect("127.0.0.1", port)
        self.state = {"buf": leftover}
        hello = ws_recv_msg(self.s, state=self.state)
        identify = {"op": 1, "d": {"rpcVersion": 1, "eventSubscriptions": 0}}
        auth = hello.get("d", {}).get("authentication")
        if auth:
            identify["d"]["authentication"] = obs_auth(password, auth["salt"], auth["challenge"])
        ws_send(self.s, json.dumps(identify).encode())
        identified = ws_recv_msg(self.s, state=self.state)
        if identified.get("op") != 2:
            raise RuntimeError(f"identify failed: {identified}")
        self.seq = 0

    def call(self, request_type, request_data=None):
        self.seq += 1
        rid = f"etape3-{self.seq}"
        body = {"requestType": request_type, "requestId": rid}
        if request_data is not None:
            body["requestData"] = request_data
        ws_send(self.s, json.dumps({"op": 6, "d": body}).encode())
        while True:
            msg = ws_recv_msg(self.s, state=self.state)
            d = msg.get("d", {})
            if msg.get("op") == 7 and d.get("requestId") == rid:
                return d

    def vendor(self, vendor_name, request_type, request_data=None):
        body = {"vendorName": vendor_name, "requestType": request_type}
        if request_data is not None:
            body["requestData"] = request_data
        d = self.call("CallVendorRequest", body)
        status = d.get("requestStatus", {})
        inner = (d.get("responseData") or {}).get("responseData") or {}
        return status, inner

    def close(self):
        self.s.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--expect-browser", action="store_true",
                    default=os.environ.get("PULSAR_EXPECT_BROWSER") == "1")
    args = ap.parse_args()

    ok = True
    c = Client(args.port, args.password)
    try:
        d = c.call("GetVersion")
        data = d.get("responseData", {})
        ok &= check("GetVersion ok",
                    d.get("requestStatus", {}).get("result") is True and "obsVersion" in data,
                    f"obsVersion={data.get('obsVersion')} wsVersion={data.get('obsWebSocketVersion')}")

        # --- pulsar-multi-stream (vendor `pulsar`) ---
        status, caps = c.vendor("pulsar", "GetCapabilities")
        ok &= check("multi-stream GetCapabilities answered", status.get("result") is True,
                    f"code={status.get('code')}")
        encoders = [e.get("value") for e in caps.get("encoders", [])]
        ok &= check("multi-stream encoders listed", len(encoders) > 0, f"encoders={encoders}")
        ok &= check("multi-stream no AMF on Linux (D3)", "amf" not in encoders,
                    f"encoders={encoders} active={caps.get('active_encoder')}")
        # D1 (iteration 4): the whitelist knows vaapi (obs-ffmpeg) and the
        # Linux nvenc/qsv ids, but declaration stays registration-gated --
        # in this VM (no /dev/dri, no libnvidia-encode.so.1, no Intel
        # adapter) the honest manifest is x264 only. On a GPU machine the
        # same probe must see vaapi/nvenc/qsv appear, never a raw obs id.
        ok &= check("multi-stream encoders whitelisted (D1)",
                    set(encoders) <= {"x264", "nvenc", "qsv", "vaapi"}
                    and caps.get("active_encoder") in encoders,
                    f"encoders={encoders} active={caps.get('active_encoder')}")
        nv = (caps.get("capabilities") or {}).get("nv_filters") or {}
        sdk_states = {k: (nv.get(k) or {}).get("usable") for k in ("afx", "vfx", "ar")}
        ok &= check("multi-stream nv_filters unusable (C9 stub)",
                    nv.get("module_loaded") is False and all(v is False for v in sdk_states.values()),
                    f"module_loaded={nv.get('module_loaded')} usable={sdk_states}")

        status, dests = c.vendor("pulsar", "GetDestinations")
        ok &= check("multi-stream GetDestinations answered", status.get("result") is True,
                    f"destinations={dests.get('destinations')}")

        status, gpu = c.vendor("pulsar", "GetNvidiaGpuUsage")
        ok &= check("multi-stream GetNvidiaGpuUsage clean absence",
                    status.get("result") is True and gpu.get("available") is False,
                    f"available={gpu.get('available')} reason={gpu.get('reason')}")

        # --- pulsar-scene-source (vendor `pulsar-scene`) ---
        status, capture = c.vendor("pulsar-scene", "GetCaptureSource")
        ok &= check("scene-source GetCaptureSource answered",
                    status.get("result") is True and capture.get("kind") == "window_capture",
                    f"kind={capture.get('kind')}")

        # --- pulsar-capture-effects + pulsar-camera-effects (filter kinds) ---
        d = c.call("GetSourceFilterKindList")
        kinds = d.get("responseData", {}).get("sourceFilterKinds", [])
        for kind, plugin in (("pulsar_capture_effects", "capture-effects"),
                             ("pulsar_object_blend", "capture-effects"),
                             ("pulsar_vignette_filter", "camera-effects"),
                             # chantiers 6-7 (B5/B4): stock RNNoise +
                             # chroma key, FFmpeg fallback filters
                             ("noise_suppress_filter", "obs-filters"),
                             ("chroma_key_filter", "obs-filters"),
                             ("pulsar_linux_denoise_filter", "linux-compat"),
                             ("pulsar_linux_background_blur_filter", "linux-compat"),
                             ("pulsar_linux_greenscreen_filter", "linux-compat")):
            ok &= check(f"{plugin} filter kind {kind} registered", kind in kinds,
                        f"kinds={kinds}")

        # --- pulsar-browser (chantier 5, opt-in) ---
        if args.expect_browser:
            d = c.call("GetInputKindList")
            input_kinds = d.get("responseData", {}).get("inputKinds", [])
            ok &= check("browser_source input kind registered (pulsar-browser loaded)",
                        "browser_source" in input_kinds,
                        f"inputKinds={input_kinds}")
    finally:
        c.close()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
