#!/usr/bin/env python3
"""Chantier 5 (F2) -- pulsar-browser CEF render probe for Linux.

Connect-only (run-probes.sh spawns the shared `pulsar` instance):
creates a scene + browser_source pointing at a local solid-colour
page, polls GetSourceScreenshot until the frame is non-blank, then
removes both. This proves the full Linux CEF chain, not just module
registration: CefInitialize, pulsar-browser-page subprocess spawn,
software OnPaint rendering (stock CEF 6533, no CEF_OSR_EXTRA_INFO),
texture upload through libobs/EGL under Xvfb/llvmpipe.

No GPU claim: shared-texture DMA-BUF needs the OBS CEF fork and a
GPU machine; this probe deliberately exercises the software path.

Usage: python3 scripts/probe-browser-linux.py
  (PULSAR_WS_PORT / PULSAR_WS_PASSWORD from run-probes.sh, or
   --port N --password PW)
Exit 0 = rendered non-blank, 1 = failure, 2 = browser_source absent
(reported SKIP by run-probes.sh when the plugin is not built).
"""
import argparse
import base64
import importlib.util
import os
import struct
import sys
import tempfile
import time
import zlib

_here = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "probe_plugins_linux", os.path.join(_here, "probe-plugins-linux.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
Client, check = _mod.Client, _mod.check

SCENE = "probe-browser-linux-scene"
INPUT = "probe-browser-linux-input"
W, H = 640, 360


def decode_png(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w, h, bitdepth, colortype = 8, b"", 0, 0, 8, 6
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, bitdepth, colortype = struct.unpack(">IIBB", chunk[:10])
        elif typ == b"IDAT":
            idat += chunk
        pos += 12 + ln
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colortype]
    assert bitdepth == 8, bitdepth
    raw = zlib.decompress(idat)
    stride = w * ch
    px = bytearray(w * h * ch)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        filt = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if filt == 1:
            for i in range(ch, stride):
                line[i] = (line[i] + line[i - ch]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                a = line[i - ch] if i >= ch else 0
                line[i] = (line[i] + (a + prev[i]) // 2) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = line[i - ch] if i >= ch else 0
                b = prev[i]
                c = prev[i - ch] if i >= ch else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        px[y * stride:(y + 1) * stride] = line
        prev = line
    return w, h, ch, bytes(px)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int,
                    default=int(os.environ.get("PULSAR_WS_PORT", "4457")))
    ap.add_argument("--password",
                    default=os.environ.get("PULSAR_WS_PASSWORD", ""))
    ap.add_argument("--deadline", type=float, default=60.0)
    args = ap.parse_args()

    c = Client(args.port, args.password)
    ok = True
    page = None
    try:
        d = c.call("GetInputKindList")
        kinds = d.get("responseData", {}).get("inputKinds", [])
        if "browser_source" not in kinds:
            print(f"[SKIP] browser_source absent (plugin not built) kinds={kinds}")
            return 2
        ok &= check("browser_source registered", True, f"kinds={kinds}")

        fd, page = tempfile.mkstemp(suffix=".html", prefix="probe-browser-")
        with os.fdopen(fd, "w") as f:
            f.write("<!doctype html><html><body style='margin:0;"
                    "background:#2040c0;color:#ffffff;font-size:64px'>"
                    "PULSAR-CEF-LINUX</body></html>")

        for req, data in (
            ("RemoveScene", {"sceneName": SCENE}),
            ("CreateScene", {"sceneName": SCENE}),
        ):
            d = c.call(req, data)
            if req == "CreateScene":
                ok &= check("CreateScene", d.get("requestStatus", {}).get("result") is True,
                            f"code={d.get('requestStatus', {}).get('code')}")

        d = c.call("CreateInput", {
            "sceneName": SCENE, "inputName": INPUT,
            "inputKind": "browser_source",
            "inputSettings": {
                "is_local_file": True, "local_file": page,
                "width": W, "height": H,
                "shutdown": False, "restart_when_active": False,
                "reroute_audio": False,
            },
            "sceneItemEnabled": True,
        })
        ok &= check("CreateInput browser_source",
                    d.get("requestStatus", {}).get("result") is True,
                    f"code={d.get('requestStatus', {}).get('code')} "
                    f"comment={d.get('requestStatus', {}).get('comment')!r}")
        c.call("SetCurrentProgramScene", {"sceneName": SCENE})

        # First create can be rejected internally while CEF is still
        # initializing (5 s readiness barrier in obs-browser-plugin.cpp;
        # measured ~11 s CefInitialize in this VM under Xvfb). The
        # websocket call still succeeds with an empty source, so retry
        # remove+create until a frame actually renders.
        def recreate():
            c.call("RemoveInput", {"inputName": INPUT})
            c.call("CreateInput", {
                "sceneName": SCENE, "inputName": INPUT,
                "inputKind": "browser_source",
                "inputSettings": {
                    "is_local_file": True, "local_file": page,
                    "width": W, "height": H,
                    "shutdown": False, "restart_when_active": False,
                    "reroute_audio": False,
                },
                "sceneItemEnabled": True,
            })
            c.call("SetCurrentProgramScene", {"sceneName": SCENE})

        deadline = time.monotonic() + args.deadline
        attempt = 0
        rendered = False
        detail = "no frame"
        while time.monotonic() < deadline and not rendered:
            attempt += 1
            d = c.call("GetSourceScreenshot", {
                "sourceName": INPUT, "imageFormat": "png",
                "imageWidth": W, "imageHeight": H,
            })
            if d.get("requestStatus", {}).get("result") is not True:
                detail = (f"attempt {attempt} code="
                          f"{d.get('requestStatus', {}).get('code')} "
                          f"{d.get('requestStatus', {}).get('comment')!r}")
                if attempt % 8 == 0:
                    recreate()
                time.sleep(1.0)
                continue
            uri = d.get("responseData", {}).get("imageData", "")
            png = base64.b64decode(uri.split(",", 1)[-1])
            try:
                w, h, ch, px = decode_png(png)
            except Exception as exc:  # diagnostic, keep polling
                detail = f"attempt {attempt} png decode: {exc}"
                time.sleep(1.0)
                continue
            colors = set()
            blue = 0
            total = w * h
            for i in range(0, len(px), ch * 97):  # sparse sample
                colors.add(px[i:i + 3])
            for i in range(0, len(px), ch):
                r, g, b = px[i], px[i + 1], px[i + 2]
                if b > 120 and b > r + 40 and b > g + 20:
                    blue += 1
            detail = (f"attempt {attempt} {w}x{h} ch={ch} "
                      f"sampled_colors={len(colors)} "
                      f"blue_ratio={blue / total:.3f} png={len(png)}B")
            rendered = blue / total > 0.30
            if not rendered:
                time.sleep(1.0)
        ok &= check("CEF rendered local page (software OnPaint)", rendered, detail)
    finally:
        try:
            c.call("RemoveInput", {"inputName": INPUT})
            c.call("RemoveScene", {"sceneName": SCENE})
        except Exception:
            pass
        c.close()
        if page:
            try:
                os.unlink(page)
            except OSError:
                pass
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
