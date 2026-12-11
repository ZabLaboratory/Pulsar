#!/usr/bin/env python3
"""Trinity combined end-to-end proof (all loopback, local receiver).

Sender RTMP -> Concordia relay (durable identity + frame store, egress
read from store) -> Pulsar engine 1 (ffmpeg_source tcp://, Continuum
plugin journalising to continuum_writer) -> Theseus ingest (hot standby
engine 2 streaming in parallel) -> local RTMP receiver ("platform").
Mid-run: Orion intent + take on engine 1, then engine 1 is SIGKILLed;
Theseus must hold the single platform session via the standby, and the
Continuum journal must verify complete. Stream key comes from the local
ZabAuth mock (contract in docs/trinity/theseus-complet.md); every secret
is generated per run and never printed.

Env: PULSAR_TARBALL, CONTINUUM_BUILD (continuum_writer/continuum_tool),
CONTINUUM_PLUGIN_SO, PULSAR_SYSLIBS (optional extracted system libs).
Usage: python3 trinity/integration_e2e.py [workdir]
"""
import base64, hashlib, json, os, pathlib, re, secrets, shutil, signal
import socket, struct, subprocess, sys, tarfile, time

HERE = pathlib.Path(__file__).resolve().parent
WORK = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                    else "/tmp/trinite-integration-e2e")
TARBALL = pathlib.Path(os.environ.get(
    "PULSAR_TARBALL", str(pathlib.Path.home() /
    "workspace/pulsar-linux/dist-integration/"
    "pulsar-linux-x64-sans-browser.tar.gz")))
BUILD = pathlib.Path(os.environ.get("CONTINUUM_BUILD",
                                    "/tmp/build-continuum-int"))
PLUGIN_SO = pathlib.Path(os.environ.get("CONTINUUM_PLUGIN_SO",
                                        "/tmp/pulsar-continuum.so"))
CONC_INGEST, CONC_EGRESS = 12150, 12151
TH_INGEST, PLATFORM, ZAB = 12152, 12153, 18898
WS1, WS2 = 14481, 14482
WS_PW = secrets.token_hex(12)
WRITER_TOKEN = secrets.token_hex(16)
ZAB_TOKEN = secrets.token_hex(16)
INGEST_ID = secrets.token_hex(16)
summary, fails = {}, []

def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)
    summary[name] = {"ok": bool(ok), "detail": str(detail)}
    if not ok:
        fails.append(name)

def wait_log(path, needle, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists() and needle in path.read_text(errors="replace"):
            return
        time.sleep(0.2)
    raise TimeoutError(f"{needle} in {path}")

# --- obs-websocket minimal client (same wire pattern as component proofs)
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
    header = bytearray([0x81]); n = len(data)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126); header += struct.pack(">H", n)
    else:
        header.append(0x80 | 127); header += struct.pack(">Q", n)
    mask = os.urandom(4); header += mask
    s.sendall(bytes(header) + bytes(b ^ mask[i % 4]
                                    for i, b in enumerate(data)))

def ws_recv(s, state, timeout=15):
    s.settimeout(timeout); buf = state["buf"]
    while True:
        while len(buf) < 2:
            chunk = s.recv(4096)
            if not chunk:
                raise RuntimeError("ws EOF")
            buf += chunk
        opcode, ln, off = buf[0] & 0x0f, buf[1] & 0x7f, 2
        if ln == 126:
            while len(buf) < off + 2:
                buf += s.recv(4096)
            ln = struct.unpack(">H", buf[off:off + 2])[0]; off += 2
        elif ln == 127:
            while len(buf) < off + 8:
                buf += s.recv(4096)
            ln = struct.unpack(">Q", buf[off:off + 8])[0]; off += 8
        while len(buf) < off + ln:
            chunk = s.recv(65536)
            if not chunk:
                raise RuntimeError("ws EOF mid-frame")
            buf += chunk
        payload, buf = buf[off:off + ln], buf[off + ln:]
        state["buf"] = buf
        if opcode == 9:
            s.sendall(bytes([0x8a, 0x80]) + os.urandom(4)); continue
        if opcode == 1:
            return json.loads(payload.decode())
        if opcode == 8:
            raise RuntimeError("ws close")

class ObsClient:
    def __init__(self, port):
        self.sock, self.state = ws_connect(port)
        hello = ws_recv(self.sock, self.state)
        auth = hello.get("d", {}).get("authentication", {})
        identify = {"op": 1, "d": {"rpcVersion": 1,
                                   "eventSubscriptions": 2047}}
        if auth:
            secret = base64.b64encode(hashlib.sha256(
                (WS_PW + auth["salt"]).encode()).digest()).decode()
            identify["d"]["authentication"] = base64.b64encode(
                hashlib.sha256((secret + auth["challenge"]).encode()
                               ).digest()).decode()
        ws_send(self.sock, identify)
        ws_recv(self.sock, self.state)
        self.n = 0
    def request(self, typ, data=None, timeout=20):
        self.n += 1
        rid = f"trinite-{self.n}-{typ}"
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

class WriterClient:
    def __init__(self, sock_path, emitter):
        self.emitter = emitter
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(str(sock_path))
        self.f = self.sock.makefile("rw")
    def send(self, typ, intent_id="", source_id="", payload=""):
        obj = {"emitter": self.emitter, "type": typ, "media_time_ns": -1,
               "wall_time_ns": time.time_ns(), "intent_id": intent_id,
               "output_id": "PGM", "source_id": source_id,
               "payload": payload, "token": WRITER_TOKEN}
        self.f.write(json.dumps(obj) + "\n"); self.f.flush()
        ack = json.loads(self.f.readline())
        if not ack.get("ok"):
            raise RuntimeError(f"writer rejected {typ}: {ack}")
    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

def engine_env(state, ws_port, display, writer_sock):
    env = dict(os.environ)
    syslibs = pathlib.Path(os.environ.get(
        "PULSAR_SYSLIBS", str(pathlib.Path.home() /
        "workspace/trinite/theseus/run/syslibs")))
    lib = syslibs / "usr/lib/x86_64-linux-gnu"
    if lib.exists():
        env["LD_LIBRARY_PATH"] = (str(lib) + ":" + str(lib / "libproxy")
                                  + ":" + env.get("LD_LIBRARY_PATH", ""))
        env["QT_PLUGIN_PATH"] = str(lib / "qt6/plugins")
        env["__EGL_VENDOR_LIBRARY_DIRS"] = str(
            syslibs / "usr/share/glvnd/egl_vendor.d")
        env["LIBGL_DRIVERS_PATH"] = str(lib / "dri")
    env.update({"DISPLAY": f":{display}", "PULSAR_RUNTIME_ROOT": str(state),
                "PULSAR_PORT": str(ws_port), "PULSAR_PASSWORD": WS_PW,
                "PULSAR_RUNTIME_INSTANCE_ID": f"trinite-{state.name}",
                "PULSAR_RESOLUTION": "640x360", "PULSAR_FPS": "30",
                "PULSAR_VIDEO_ENCODER": "x264",
                "PULSAR_VIDEO_BITRATE": "1200",
                "PULSAR_VIDEO_PRESET": "ultrafast",
                "PULSAR_AUDIO_BITRATE": "128",
                "PULSAR_CONTINUUM_SOCKET": str(writer_sock),
                "PULSAR_CONTINUUM_TOKEN": WRITER_TOKEN})
    return env

def start_engine(tag, ws_port, display, writer_sock, exe):
    state = WORK / f"state-{tag}"
    state.mkdir(parents=True, exist_ok=True)
    log_path = WORK / f"{tag}-pulsar.log"
    log = open(log_path, "wb")
    proc = subprocess.Popen([str(exe)], stdout=log,
                            stderr=subprocess.STDOUT,
                            env=engine_env(state, ws_port, display,
                                           writer_sock),
                            start_new_session=True)
    wait_log(log_path, "PULSAR_READY", 90)
    return proc, ObsClient(ws_port), log, log_path

def start_stream_theseus(client):
    client.request("SetStreamServiceSettings", {
        "streamServiceType": "rtmp_custom",
        "streamServiceSettings": {
            "server": f"rtmp://127.0.0.1:{TH_INGEST}/ingest",
            "key": INGEST_ID}})
    client.request("StartStream")
    deadline = time.time() + 30
    while time.time() < deadline:
        if client.request("GetStreamStatus").get("outputActive"):
            return
        time.sleep(0.5)
    raise RuntimeError("stream never active")

def stop(proc, sig=signal.SIGTERM, timeout=15):
    if proc.poll() is None:
        proc.send_signal(sig)
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()

def analyze(flv):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "packet=codec_type,pts_time,flags", "-of", "json", str(flv)],
        capture_output=True, text=True)
    packets = json.loads(probe.stdout)["packets"]
    out = {}
    for kind in ("video", "audio"):
        pts = [float(p["pts_time"]) for p in packets
               if p["codec_type"] == kind]
        gaps = [round(pts[i] - pts[i - 1], 3) for i in range(1, len(pts))
                if pts[i] - pts[i - 1] > 0.1]
        out[kind] = {"packets": len(pts),
                     "span_s": round(pts[-1] - pts[0], 2) if pts else 0,
                     "gaps_over_100ms": gaps,
                     "max_gap_s": max(gaps, default=0),
                     "monotone_pts": all(pts[i] >= pts[i - 1]
                                         for i in range(1, len(pts)))}
    dec = subprocess.run(["ffmpeg", "-v", "error", "-i", str(flv),
                          "-f", "null", "-"], capture_output=True,
                         text=True)
    out["decode_exit"] = dec.returncode
    return out

def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    extract = WORK / "extract"
    with tarfile.open(TARBALL) as tf:
        tf.extractall(extract)
    root = [p for p in extract.iterdir() if p.is_dir()][0]
    exe = root / "bin/pulsar"
    shutil.copy(PLUGIN_SO,
                root / "lib/x86_64-linux-gnu/obs-plugins/pulsar-continuum.so")
    standby_src = WORK / "standby.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=640x360:rate=30:duration=30", "-f", "lavfi", "-i",
         "sine=frequency=660:sample_rate=48000:duration=30", "-c:v",
         "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g",
         "30", "-c:a", "aac", "-b:a", "128k", "-shortest", "-y",
         str(standby_src)], check=True)
    display = next(n for n in range(90, 180)
                   if not os.path.exists(f"/tmp/.X11-unix/X{n}"))
    xvfb = subprocess.Popen(["Xvfb", f":{display}", "-screen", "0",
                             "1280x720x24", "-nolisten", "tcp"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    procs, logs = [], []
    def spawn(args, log_name, **kw):
        log = open(WORK / log_name, "wb"); logs.append(log)
        p = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT,
                             **kw)
        procs.append(p)
        return p
    try:
        received = WORK / "received.flv"
        receiver = spawn(
            ["ffmpeg", "-hide_banner", "-loglevel", "info", "-nostats",
             "-listen", "1", "-timeout", "180", "-i",
             f"rtmp://127.0.0.1:{PLATFORM}/live", "-map", "0", "-c",
             "copy", "-f", "flv", "-y", str(received)], "receiver.log",
            stdin=subprocess.DEVNULL)
        time.sleep(1.0)
        spawn([sys.executable, str(HERE / "theseus/zabauth_mock.py")],
              "zabauth-mock.log",
              env=dict(os.environ, ZABAUTH_MOCK_TOKEN=ZAB_TOKEN,
                       ZABAUTH_MOCK_PORT=str(ZAB)))
        wait_log(WORK / "zabauth-mock.log", "zabauth_mock_listening", 15)
        theseus = spawn(
            [sys.executable, str(HERE / "theseus/theseus.py"),
             "--ingest-port", str(TH_INGEST), "--platform-port",
             str(PLATFORM), "--zabauth-url", f"http://127.0.0.1:{ZAB}",
             "--destination", "plateforme-locale"], "theseus.log",
            env=dict(os.environ, THESEUS_ZABAUTH_TOKEN=ZAB_TOKEN,
                     THESEUS_INGEST_ID=INGEST_ID))
        wait_log(WORK / "theseus.log", "egress_published", 30)
        journal, wsock = WORK / "show.journal", WORK / "show.sock"
        writer = spawn(
            [str(BUILD / "continuum_writer"), "--journal", str(journal),
             "--socket", str(wsock)], "writer.log",
            env=dict(os.environ, CONTINUUM_WRITER_TOKEN=WRITER_TOKEN))
        wait_log(WORK / "writer.log", "continuum_writer ready", 15)
        relay_log = open(WORK / "concordia-relay.log", "wb")
        logs.append(relay_log)
        relay = subprocess.Popen(
            [sys.executable, "-m", "concordia.cli", "--db",
             str(WORK / "concordia.db"), "relay-rtmp", "--name", "cam-07",
             "--port", str(CONC_INGEST), "--egress-port",
             str(CONC_EGRESS), "--seconds", "75", "--audio"],
            cwd=str(HERE / "concordia"), stdout=relay_log,
            stderr=subprocess.STDOUT)
        procs.append(relay)
        time.sleep(2.0)
        # Engine 1: program = Concordia egress; second scene for a take.
        eng1, cli1, log1, log1_path = start_engine(
            "gen1", WS1, display, wsock, exe)
        procs.append(eng1); logs.append(log1)
        cli1.request("CreateScene", {"sceneName": "Concordia"})
        cli1.request("CreateInput", {
            "sceneName": "Concordia", "inputName": "ConcordiaCam",
            "inputKind": "ffmpeg_source",
            "inputSettings": {"input": f"tcp://127.0.0.1:{CONC_EGRESS}",
                              "is_local_file": False, "looping": False,
                              "close_when_inactive": False,
                              "restart_on_activate": False,
                              "hw_decode": False, "buffering_mb": 2,
                              "reconnect_delay_sec": 2},
            "sceneItemEnabled": True})
        cli1.request("CreateScene", {"sceneName": "Plateau"})
        cli1.request("CreateInput", {
            "sceneName": "Plateau", "inputName": "StandbyFile",
            "inputKind": "ffmpeg_source",
            "inputSettings": {"local_file": str(standby_src),
                              "is_local_file": True, "looping": True,
                              "close_when_inactive": False,
                              "restart_on_activate": True,
                              "hw_decode": False},
            "sceneItemEnabled": True})
        cli1.request("SetCurrentProgramScene", {"sceneName": "Concordia"})
        sender = spawn(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-f",
             "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=55",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=55", "-c:v",
             "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
             "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a",
             "128k", "-shortest", "-f", "flv",
             f"rtmp://127.0.0.1:{CONC_INGEST}/live/cam-07"], "sender.log")
        time.sleep(2.0)
        start_stream_theseus(cli1)
        # Engine 2: hot standby, same contract, local file source.
        eng2, cli2, log2, log2_path = start_engine(
            "gen2", WS2, display, wsock, exe)
        procs.append(eng2); logs.append(log2)
        cli2.request("CreateScene", {"sceneName": "Standby"})
        cli2.request("CreateInput", {
            "sceneName": "Standby", "inputName": "StandbyFile",
            "inputKind": "ffmpeg_source",
            "inputSettings": {"local_file": str(standby_src),
                              "is_local_file": True, "looping": True,
                              "close_when_inactive": False,
                              "restart_on_activate": True,
                              "hw_decode": False},
            "sceneItemEnabled": True})
        cli2.request("SetCurrentProgramScene", {"sceneName": "Standby"})
        time.sleep(2.0)
        start_stream_theseus(cli2)
        time.sleep(8.0)
        # Orion intent -> take on engine 1, then back.
        orion = WriterClient(wsock, "orion")
        orion.send("intent", intent_id="trinite-take-1",
                   source_id="Plateau",
                   payload="action=take;transition=cut")
        cli1.request("SetCurrentProgramScene", {"sceneName": "Plateau"})
        time.sleep(4.0)
        orion.send("intent", intent_id="trinite-take-2",
                   source_id="Concordia",
                   payload="action=take;transition=cut")
        cli1.request("SetCurrentProgramScene", {"sceneName": "Concordia"})
        orion.close()
        time.sleep(6.0)
        kill_wall = time.time()
        os.killpg(eng1.pid, signal.SIGKILL)  # kill -9, not a clean stop
        eng1.wait(); cli1.close()
        print("engine1 SIGKILLed; standby must hold publication",
              flush=True)
        time.sleep(10.0)
        cli2.request("StopStream")
        time.sleep(2.0)
        cli2.close()
        stop(eng2)
        stop(theseus, signal.SIGINT, 10)
        try:
            receiver.wait(timeout=20)
        except subprocess.TimeoutExpired:
            stop(receiver, signal.SIGINT, 5)
        # Concordia audit from the store (relay may still be draining).
        audit = subprocess.run(
            [sys.executable, "-m", "concordia.cli", "--db",
             str(WORK / "concordia.db"), "inspect", "--name", "cam-07"],
            cwd=str(HERE / "concordia"), capture_output=True, text=True)
        stop(relay, signal.SIGTERM, 10)
        stop(writer)
        summary["concordia_inspect"] = json.loads(audit.stdout)
        summary["kill_wall"] = kill_wall
    finally:
        for p in reversed(procs):
            if p.poll() is None:
                stop(p, signal.SIGTERM, 8)
        xvfb.terminate()
        for log in logs:
            log.close()
    # --- verdicts ---
    rlog = (WORK / "receiver.log").read_text(errors="replace")
    redacted = re.sub(r"mock-[0-9a-f]+", "<stream-key>", rlog)
    (WORK / "receiver.log").write_text(redacted)
    sessions = redacted.count("Input #0, flv")
    check("single platform session across engine kill", sessions == 1,
          f"sessions={sessions}")
    a = analyze(WORK / "received.flv")
    summary["received"] = a
    check("received decodes clean", a["decode_exit"] == 0, str(a))
    check("video gap across kill <= 500 ms",
          a["video"]["max_gap_s"] <= 0.5,
          f"max_gap={a['video']['max_gap_s']}s gaps={a['video']['gaps_over_100ms']}")
    check("pts monotone", a["video"]["monotone_pts"]
          and a["audio"]["monotone_pts"])
    tlog = (WORK / "theseus.log").read_text(errors="replace")
    summary["theseus_events"] = [json.loads(l) for l in tlog.splitlines()
                                 if l.strip().startswith("{")]
    check("no stream key in theseus log", "mock-" not in tlog)
    check("theseus saw standby + promotion",
          "standby" in tlog and ("promot" in tlog or "bascul" in tlog
                                 or "active" in tlog),
          "; ".join(sorted({e.get("event", "?")
                            for e in summary["theseus_events"]})))
    insp = summary.get("concordia_inspect", {})
    check("concordia stored A/V, audit clean",
          insp.get("samples_video", 0) > 300
          and insp.get("samples_audio", 0) > 50
          and insp.get("audit", {}).get("unexplained_holes") == 0,
          f"video={insp.get('samples_video')} audio={insp.get('samples_audio')} "
          f"audit={insp.get('audit')}")
    verify = subprocess.run([str(BUILD / "continuum_tool"), "verify",
                             str(WORK / "show.journal")],
                            capture_output=True, text=True)
    check("continuum journal chain verifies",
          verify.returncode == 0 and "torn_tail=0" in verify.stdout,
          verify.stdout.strip())
    evs = []
    for line in (WORK / "show.journal").read_text().splitlines():
        f = line.split("\t")
        evs.append({"seq": int(f[1]), "type": f[4], "intent_id": f[5],
                    "source_id": f[7], "payload": f[8]})
    summary["journal_events"] = len(evs)
    summary["journal_types"] = {t: sum(1 for e in evs if e["type"] == t)
                                for t in sorted({e["type"] for e in evs})}
    takes = [e["source_id"] for e in evs if e["type"] == "take"]
    check("journal seq gapless",
          [e["seq"] for e in evs] == list(range(len(evs))),
          f"events={len(evs)} types={summary['journal_types']}")
    check("orion intents correlated to takes",
          any(e["type"] == "take" and e["intent_id"] == "trinite-take-1"
              for e in evs)
          and any(e["type"] == "take"
                  and e["intent_id"] == "trinite-take-2" for e in evs),
          f"takes={takes}")
    check("output_start journalised", summary["journal_types"].get(
        "output_start", 0) >= 1)
    (WORK / "summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False))
    print(json.dumps({"fails": fails, "received": a,
                      "journal_types": summary["journal_types"],
                      "concordia_video": insp.get("samples_video"),
                      "concordia_audio": insp.get("samples_audio")},
                     indent=1))
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
