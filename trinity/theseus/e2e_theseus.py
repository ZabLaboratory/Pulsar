#!/usr/bin/env python3
"""Preuve E2E Theseus MVP : remplacement moteur Pulsar (kill -9) pendant
publication, plateforme simulée par un récepteur RTMP local (127.0.0.1).
2 runs. Stream key : mock ZabAuth local, jamais loggée ni connue du harnais.
"""
import secrets, base64, hashlib, json, os, pathlib, re, shutil, signal, socket, struct
import subprocess, sys, tarfile, time, urllib.request, urllib.error

HERE = pathlib.Path(__file__).resolve().parent
RUN = HERE / "run"
TARBALL = pathlib.Path.home() / "workspace/pulsar-linux/dist-integration/pulsar-linux-x64-sans-browser.tar.gz"
EXTRACT = RUN / "extract"
EXE = EXTRACT / "pulsar-linux-x64-v3.0.3/bin/pulsar"
SOURCE = RUN / "source-testsrc2-720p30.mp4"
INGEST_PORT, PLATFORM_PORT, ZABAUTH_PORT = 11935, 11936, 18899
PASSWORD = secrets.token_hex(16)  # per-run, loopback harness only
ZABAUTH_TOKEN = secrets.token_hex(16)  # per-run, loopback harness only
STREAM_S = int(os.environ.get("THESEUS_E2E_STREAM_S", "12"))

def ws_connect(port):
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
               "Sec-WebSocket-Version: 13\r\n"
               "Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n").encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = s.recv(4096)
        if not chunk: raise RuntimeError("ws handshake EOF")
        buf += chunk
    return s, {"buf": buf.split(b"\r\n\r\n", 1)[1]}

def ws_send(s, payload):
    data = json.dumps(payload).encode()
    header = bytearray([0x81]); n = len(data)
    if n < 126: header.append(0x80 | n)
    elif n < 65536: header.append(0x80 | 126); header += struct.pack(">H", n)
    else: header.append(0x80 | 127); header += struct.pack(">Q", n)
    mask = os.urandom(4); header += mask
    s.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

def ws_recv(s, state, timeout=15):
    s.settimeout(timeout); buf = state["buf"]
    while True:
        while len(buf) < 2:
            chunk = s.recv(4096)
            if not chunk: raise RuntimeError("ws EOF")
            buf += chunk
        opcode, ln, off = buf[0] & 0x0f, buf[1] & 0x7f, 2
        if ln == 126:
            while len(buf) < off + 2: buf += s.recv(4096)
            ln = struct.unpack(">H", buf[off:off+2])[0]; off += 2
        elif ln == 127:
            while len(buf) < off + 8: buf += s.recv(4096)
            ln = struct.unpack(">Q", buf[off:off+8])[0]; off += 8
        while len(buf) < off + ln:
            chunk = s.recv(65536)
            if not chunk: raise RuntimeError("ws EOF mid-frame")
            buf += chunk
        payload, buf = buf[off:off+ln], buf[off+ln:]
        state["buf"] = buf
        if opcode == 9:
            s.sendall(bytes([0x8a, 0x80]) + os.urandom(4)); continue
        if opcode == 1: return json.loads(payload.decode())
        if opcode == 8: raise RuntimeError("ws close")

class Client:
    def __init__(self, port):
        self.sock, self.state = ws_connect(port)
        hello = ws_recv(self.sock, self.state)
        auth = hello.get("d", {}).get("authentication", {})
        identify = {"op": 1, "d": {"rpcVersion": 1, "eventSubscriptions": 2047}}
        if auth:
            secret = base64.b64encode(hashlib.sha256((PASSWORD + auth["salt"]).encode()).digest()).decode()
            identify["d"]["authentication"] = base64.b64encode(
                hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
        ws_send(self.sock, identify)
        ws_recv(self.sock, self.state)
        self.n = 0
    def request(self, typ, data=None, timeout=20):
        self.n += 1
        rid = f"theseus-{self.n}-{typ}"
        ws_send(self.sock, {"op": 6, "d": {"requestType": typ, "requestId": rid,
                                           "requestData": data or {}}})
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = ws_recv(self.sock, self.state, timeout=max(1, deadline - time.time()))
            if msg.get("op") == 5: continue
            d = msg.get("d", {})
            if msg.get("op") == 7 and d.get("requestId") == rid:
                status = d.get("requestStatus", {})
                if status.get("result") is not True:
                    raise RuntimeError(f"{typ} failed: {status}")
                return d.get("responseData") or {}
        raise TimeoutError(typ)
    def close(self):
        try: self.sock.close()
        except OSError: pass

def wait_log(path, needle, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists() and needle in path.read_text(errors="replace"):
            return True
        time.sleep(0.2)
    raise TimeoutError(f"{needle} dans {path}")

def start_engine(tag, ws_port, display, log_path):
    state = RUN / f"state-{tag}"
    if state.exists(): shutil.rmtree(state)
    state.mkdir(parents=True)
    env = dict(os.environ)
    syslibs = RUN / "syslibs/usr/lib/x86_64-linux-gnu"
    if syslibs.exists():  # prérequis système extraits localement (VM sans apt dispo)
        env["LD_LIBRARY_PATH"] = str(syslibs) + ":" + str(syslibs / "libproxy") + ":" + env.get("LD_LIBRARY_PATH", "")
        env["QT_PLUGIN_PATH"] = str(syslibs / "qt6/plugins")
        env["__EGL_VENDOR_LIBRARY_DIRS"] = str(RUN / "syslibs/usr/share/glvnd/egl_vendor.d")
        env["LIBGL_DRIVERS_PATH"] = str(syslibs / "dri")
    env.update({"DISPLAY": f":{display}", "PULSAR_RUNTIME_ROOT": str(state),
                "PULSAR_PORT": str(ws_port), "PULSAR_PASSWORD": PASSWORD,
                "PULSAR_RUNTIME_INSTANCE_ID": f"theseus-{tag}",
                "PULSAR_RESOLUTION": "640x360", "PULSAR_FPS": "30",
                "PULSAR_VIDEO_ENCODER": "x264", "PULSAR_VIDEO_BITRATE": "1200",
                "PULSAR_VIDEO_PRESET": "ultrafast", "PULSAR_AUDIO_BITRATE": "128"})
    log = open(log_path, "wb")
    proc = subprocess.Popen([str(EXE)], stdout=log, stderr=subprocess.STDOUT,
                            env=env, start_new_session=True)
    wait_log(log_path, "PULSAR_READY", 90)
    client = Client(ws_port)
    client.request("CreateScene", {"sceneName": "Theseus Test"})
    client.request("CreateInput", {
        "sceneName": "Theseus Test", "inputName": "TestSrc2",
        "inputKind": "ffmpeg_source",
        "inputSettings": {"local_file": str(SOURCE), "is_local_file": True,
                          "looping": True, "close_when_inactive": False,
                          "restart_on_activate": True, "hw_decode": False},
        "sceneItemEnabled": True})
    client.request("SetCurrentProgramScene", {"sceneName": "Theseus Test"})
    time.sleep(2)
    # Le moteur ne connaît QUE l'ingest local Theseus, jamais la stream key.
    client.request("SetStreamServiceSettings", {
        "streamServiceType": "rtmp_custom",
        "streamServiceSettings": {"server": f"rtmp://127.0.0.1:{INGEST_PORT}/ingest",
                                  "key": "engine-local"}})
    client.request("StartStream")
    deadline = time.time() + 30
    while time.time() < deadline:
        if client.request("GetStreamStatus").get("outputActive"):
            return proc, client, log
        time.sleep(0.5)
    raise RuntimeError(f"moteur {tag} : stream jamais actif")

def analyze(flv):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "packet=codec_type,pts_time,dts_time,flags,size",
         "-of", "json", str(flv)], capture_output=True, text=True)
    packets = json.loads(probe.stdout)["packets"]
    out = {}
    for kind in ("video", "audio"):
        pk = [p for p in packets if p["codec_type"] == kind]
        pts = [float(p["pts_time"]) for p in pk]
        gaps = [(round(pts[i] - pts[i-1], 3), round(pts[i-1], 3))
                for i in range(1, len(pts)) if pts[i] - pts[i-1] > 0.1]
        out[kind] = {"packets": len(pk), "first_pts": pts[0] if pts else None,
                     "last_pts": pts[-1] if pts else None,
                     "gaps_over_100ms": gaps,
                     "max_gap_s": max([g[0] for g in gaps], default=0),
                     "monotone_pts": all(pts[i] >= pts[i-1] for i in range(1, len(pts)))}
    out["keyframes"] = sum(1 for p in packets
                           if p["codec_type"] == "video" and "K" in p.get("flags", ""))
    dec = subprocess.run(["ffmpeg", "-v", "error", "-i", str(flv),
                          "-f", "null", "-"], capture_output=True, text=True)
    out["decode_exit"] = dec.returncode
    out["decode_errors"] = dec.stderr.strip().splitlines()[:10]
    fmt = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "format=duration,size", "-of", "json", str(flv)],
                         capture_output=True, text=True)
    out["format"] = json.loads(fmt.stdout)["format"]
    return out

def one_run(run_no, display):
    tag = f"run{run_no}"
    work = RUN / tag
    if work.exists(): shutil.rmtree(work)
    work.mkdir(parents=True)
    received = work / "received.flv"
    receiver_log = open(work / "receiver.log", "wb")
    receiver = subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-loglevel", "info", "-nostats",
         "-listen", "1", "-timeout", "120",
         "-i", f"rtmp://127.0.0.1:{PLATFORM_PORT}/live",  # playpath = stream key ZabAuth, inconnue du harnais
         "-map", "0", "-c", "copy", "-f", "flv", "-y", str(received)],
        stdout=receiver_log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    time.sleep(1.0)
    theseus_log_path = work / "theseus.log"
    theseus_log = open(theseus_log_path, "wb")
    env = dict(os.environ, THESEUS_ZABAUTH_TOKEN=ZABAUTH_TOKEN)
    theseus = subprocess.Popen(
        [sys.executable, str(HERE / "theseus.py"),
         "--ingest-port", str(INGEST_PORT), "--platform-port", str(PLATFORM_PORT),
         "--zabauth-url", f"http://127.0.0.1:{ZABAUTH_PORT}",
         "--destination", "plateforme-locale"],
        stdout=theseus_log, stderr=subprocess.STDOUT, env=env)
    events = {}
    try:
        wait_log(theseus_log_path, "egress_published", 30)
        events["egress_published_wall"] = time.time()
        proc1, client1, log1 = start_engine(f"{tag}-gen1", 14461 + run_no * 10,
                                            display, work / "pulsar-gen1.log")
        events["gen1_streaming_wall"] = time.time()
        time.sleep(STREAM_S)
        events["kill_wall"] = time.time()
        os.killpg(proc1.pid, signal.SIGKILL)   # kill -9, pas un arrêt propre
        proc1.wait()
        client1.close(); log1.close()
        print(f"[{tag}] moteur gen1 tué (SIGKILL), redémarrage gen2", flush=True)
        proc2, client2, log2 = start_engine(f"{tag}-gen2", 14462 + run_no * 10,
                                            display, work / "pulsar-gen2.log")
        events["gen2_streaming_wall"] = time.time()
        time.sleep(STREAM_S)
        client2.request("StopStream")
        time.sleep(2)
        client2.close()
        proc2.send_signal(signal.SIGTERM)
        try: proc2.wait(timeout=15)
        except subprocess.TimeoutExpired:
            os.killpg(proc2.pid, signal.SIGKILL); proc2.wait()
        log2.close()
        events["engine_replacement_gap_wall_s"] = round(
            events["gen2_streaming_wall"] - events["kill_wall"], 2)
    finally:
        if theseus.poll() is None:
            theseus.send_signal(signal.SIGINT)
            try: theseus.wait(timeout=10)
            except subprocess.TimeoutExpired:
                theseus.kill(); theseus.wait()
        theseus_log.close()
        try:
            events["receiver_exit"] = receiver.wait(timeout=20)
        except subprocess.TimeoutExpired:
            receiver.terminate()
            events["receiver_exit"] = receiver.wait(timeout=5)
            events["receiver_forced_stop"] = True
        receiver_log.close()
    # Une seule session côté plateforme ?
    rlog = (work / "receiver.log").read_text(errors="replace")
    # Le récepteur (côté plateforme) logge le playpath = stream key : on
    # rédige la clé mock dans l'artefact, elle ne doit vivre nulle part.
    redacted = re.sub(r"mock-[0-9a-f]+", "<stream-key>", rlog)
    (work / "receiver.log").write_text(redacted)
    events["stream_key_redacted_in_receiver_log"] = redacted != rlog
    rlog = redacted
    events["platform_sessions"] = rlog.count("Input #0, flv")
    events["platform_publish_lines"] = [l for l in rlog.splitlines()
                                        if "publish" in l.lower()][:5]
    tlog = theseus_log_path.read_text(errors="replace")
    events["theseus_events"] = [json.loads(l) for l in tlog.splitlines()
                                if l.strip().startswith("{")]
    events["stream_key_leak_in_theseus_log"] = "mock-" in tlog
    for name in ("pulsar-gen1.log", "pulsar-gen2.log"):
        events[f"stream_key_leak_in_{name}"] = "mock-" in (work / name).read_text(errors="replace")
    events["analysis"] = analyze(received)
    (work / "summary.json").write_text(json.dumps(events, indent=2, ensure_ascii=False))
    a = events["analysis"]
    print(f"[{tag}] durée reçue={a['format'].get('duration')}s vidéo={a['video']['packets']} "
          f"audio={a['audio']['packets']} keyframes={a['keyframes']} "
          f"max_gap_vidéo={a['video']['max_gap_s']}s max_gap_audio={a['audio']['max_gap_s']}s "
          f"sessions_plateforme={events['platform_sessions']} decode_exit={a['decode_exit']}",
          flush=True)
    return events

def main():
    RUN.mkdir(parents=True, exist_ok=True)
    if not EXE.exists():
        if EXTRACT.exists(): shutil.rmtree(EXTRACT)
        EXTRACT.mkdir(parents=True)
        with tarfile.open(TARBALL, "r:gz") as tf:
            tf.extractall(EXTRACT, filter="data")
    if not SOURCE.exists():
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=60",
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=60",
                        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast",
                        "-crf", "18", "-pix_fmt", "yuv420p", "-g", "30",
                        "-c:a", "aac", "-b:a", "128k", "-shortest", str(SOURCE)], check=True)
    display = next(n for n in range(90, 180)
                   if not os.path.exists(f"/tmp/.X11-unix/X{n}"))
    xvfb = subprocess.Popen(["Xvfb", f":{display}", "-screen", "0", "1280x1024x24",
                             "-nolisten", "tcp"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if os.path.exists(f"/tmp/.X11-unix/X{display}"): break
        time.sleep(0.1)
    zab_log = open(RUN / "zabauth-mock.log", "wb")
    zab = subprocess.Popen([sys.executable, str(HERE / "zabauth_mock.py")],
                           stdout=zab_log, stderr=subprocess.STDOUT,
                           env=dict(os.environ, ZABAUTH_MOCK_TOKEN=ZABAUTH_TOKEN,
                                    ZABAUTH_MOCK_PORT=str(ZABAUTH_PORT)))
    results = {"runs": []}
    try:
        wait_log(RUN / "zabauth-mock.log", "zabauth_mock_listening", 15)
        # Demande non authentifiée -> 401 (la clé ne sort pas sans auth)
        try:
            urllib.request.urlopen(
                f"http://127.0.0.1:{ZABAUTH_PORT}/api/v1/stream-key?destination=plateforme-locale",
                timeout=5)
            results["zabauth_unauthenticated"] = "200 (ÉCHEC)"
        except urllib.error.HTTPError as e:
            results["zabauth_unauthenticated"] = e.code
        for run_no in (1, 2):
            results["runs"].append(one_run(run_no, display))
            if run_no == 1:
                # Rotation côté ZabAuth entre les runs : Theseus re-demande.
                req = urllib.request.Request(
                    f"http://127.0.0.1:{ZABAUTH_PORT}/api/v1/stream-key/rotate?destination=plateforme-locale",
                    method="POST", headers={"Authorization": f"Bearer {ZABAUTH_TOKEN}"})
                with urllib.request.urlopen(req, timeout=5) as r:
                    results["zabauth_rotation_between_runs"] = r.status
        with urllib.request.urlopen(f"http://127.0.0.1:{ZABAUTH_PORT}/api/v1/requests",
                                    timeout=5) as r:
            results["zabauth_requests"] = json.loads(r.read().decode())
    finally:
        zab.terminate(); zab_log.close()
        xvfb.terminate()
    (RUN / "summary.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
    print(json.dumps({"zabauth_unauthenticated": results.get("zabauth_unauthenticated"),
                      "zabauth_rotation": results.get("zabauth_rotation_between_runs"),
                      "zabauth_requests": results.get("zabauth_requests")}, indent=2))

if __name__ == "__main__":
    main()
