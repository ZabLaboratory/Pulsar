#!/usr/bin/env python3
"""Continuum complete proof: real Pulsar engine show, journalised end to end.

Phase 1 (show): tarball Pulsar engine + pulsar-continuum plugin (in-process
emitter) -> continuum_writer; Orion harness (contract-faithful, documented
in docs/trinity/continuum-orion-contract.md — the real Orion is a separate
repo and is NOT modified) sends intents, drives takes over obs-websocket;
ISO sidecar recorders record each source feed isolated, in parallel.
Phase 2 (replay): a fresh engine is DRIVEN by the phase-1 journal (takes
replayed at scaled media times); its own journal and its PGM output colours
are compared with phase 1.

Usage:
  CONTINUUM_BUILD=/path/to/build-continuum CONTINUUM_PLUGIN_SO=/path/pulsar-continuum.so \
  python3 show_e2e.py [workdir]
Defaults: build dir ../../build-continuum relative to repo root guess,
plugin /tmp/pulsar-continuum.so, tarball ~/workspace/pulsar-linux/dist-integration/
pulsar-linux-x64-sans-browser.tar.gz. Everything is 127.0.0.1 / local files.
"""
import base64, hashlib, json, os, pathlib, re, secrets, shutil, signal, socket
import statistics, struct, subprocess, sys, tarfile, time

HERE = pathlib.Path(__file__).resolve().parent
WORK = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path("/tmp/continuum-show-e2e")
BUILD = pathlib.Path(os.environ.get("CONTINUUM_BUILD", "/tmp/cont-build"))
PLUGIN_SO = pathlib.Path(os.environ.get("CONTINUUM_PLUGIN_SO", "/tmp/pulsar-continuum.so"))
TARBALL = pathlib.Path(os.environ.get(
    "PULSAR_TARBALL",
    str(pathlib.Path.home() / "workspace/pulsar-linux/dist-integration/pulsar-linux-x64-sans-browser.tar.gz")))
TOKEN = secrets.token_hex(16)
WS_PASSWORD = secrets.token_hex(12)  # per-run, loopback harness only
fails = []
summary = {}

def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)
    summary[name] = {"ok": bool(ok), "detail": str(detail)}
    if not ok:
        fails.append(name)

# --- obs-websocket minimal client (same wire pattern as Theseus proof) ---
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
        if not chunk:
            raise RuntimeError("ws handshake EOF")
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

class ObsClient:
    def __init__(self, port):
        self.sock, self.state = ws_connect(port)
        hello = ws_recv(self.sock, self.state)
        auth = hello.get("d", {}).get("authentication", {})
        identify = {"op": 1, "d": {"rpcVersion": 1, "eventSubscriptions": 2047}}
        if auth:
            secret = base64.b64encode(
                hashlib.sha256((WS_PASSWORD + auth["salt"]).encode()).digest()).decode()
            identify["d"]["authentication"] = base64.b64encode(
                hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
        ws_send(self.sock, identify)
        ws_recv(self.sock, self.state)
        self.n = 0
    def request(self, typ, data=None, timeout=20):
        self.n += 1
        rid = f"continuum-{self.n}-{typ}"
        ws_send(self.sock, {"op": 6, "d": {"requestType": typ, "requestId": rid,
                                           "requestData": data or {}}})
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = ws_recv(self.sock, self.state, timeout=max(1, deadline - time.time()))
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
        try: self.sock.close()
        except OSError: pass

class WriterClient:
    """One emitter connection to continuum_writer (Orion harness / ISO)."""
    def __init__(self, sock_path, emitter):
        self.emitter = emitter
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(str(sock_path))
        self.f = self.sock.makefile("rw")
    def send(self, typ, media_ns=-1, intent_id="", output_id="PGM",
             source_id="", payload=""):
        obj = {"emitter": self.emitter, "type": typ, "media_time_ns": media_ns,
               "wall_time_ns": time.time_ns(), "intent_id": intent_id,
               "output_id": output_id, "source_id": source_id,
               "payload": payload, "token": TOKEN}
        self.f.write(json.dumps(obj) + "\n"); self.f.flush()
        ack = json.loads(self.f.readline())
        if not ack.get("ok"):
            raise RuntimeError(f"writer rejected {typ}: {ack}")
        return ack
    def close(self):
        try: self.sock.close()
        except OSError: pass

def wait_log(path, needle, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists() and needle in path.read_text(errors="replace"):
            return True
        time.sleep(0.2)
    raise TimeoutError(f"{needle} dans {path}:\n{path.read_text(errors='replace')[-3000:]}")

def parse_journal(path):
    evs = []
    for line in pathlib.Path(path).read_text().splitlines():
        f = line.split("\t")
        evs.append({"version": f[0], "seq": int(f[1]), "media_ns": int(f[2]),
                    "wall_ns": int(f[3]), "type": f[4], "intent_id": f[5],
                    "output_id": f[6], "source_id": f[7], "payload": f[8],
                    "prev_hash": f[9], "hash": f[10]})
    return evs

def avg_color(video, at_s):
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at_s), "-i", str(video),
         "-frames:v", "1", "-vf", "scale=16:16", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"], capture_output=True)
    data = r.stdout
    if len(data) < 3:
        return None
    n = len(data) // 3
    return tuple(sum(data[i::3][:n]) / n for i in range(3))

def classify(rgb):
    if rgb is None: return "?"
    r, g, b = rgb
    if r > g + 40 and r > b + 40: return "red"
    if b > r + 40 and b > g + 40: return "blue"
    if g > r + 40 and g > b + 40: return "green"
    return f"mixed{rgb}"

SCENES = [("Scene A", "camA", "red"), ("Scene B", "camB", "blue"),
          ("Scene C", "camC", "green")]

def make_sources(work):
    for scene, cam, color in SCENES:
        out = work / f"{cam}.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi",
             "-i", f"color=c={color}:s=640x360:r=30:d=30",
             "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:d=30",
             "-vf", "drawbox=x='mod(t*60,560)':y=40:w=60:h=60:color=white:t=fill",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-shortest", "-y", str(out)], check=True)

def start_writer(work, tag):
    journal = work / f"{tag}.journal"
    sock = work / f"{tag}.sock"
    log = open(work / f"{tag}-writer.log", "wb")
    env = dict(os.environ, CONTINUUM_WRITER_TOKEN=TOKEN)
    proc = subprocess.Popen(
        [str(BUILD / "continuum_writer"), "--journal", str(journal),
         "--socket", str(sock)], stdout=log, stderr=subprocess.STDOUT, env=env)
    wait_log(work / f"{tag}-writer.log", "continuum_writer ready", 15)
    return proc, journal, sock, log

def start_engine(work, tag, ws_port, display, writer_sock, exe):
    state = work / f"state-{tag}"
    state.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    syslibs = pathlib.Path.home() / "workspace/trinite/theseus/run/syslibs/usr/lib/x86_64-linux-gnu"
    if syslibs.exists():
        env["LD_LIBRARY_PATH"] = str(syslibs) + ":" + str(syslibs / "libproxy") + ":" + env.get("LD_LIBRARY_PATH", "")
        env["QT_PLUGIN_PATH"] = str(syslibs / "qt6/plugins")
        env["__EGL_VENDOR_LIBRARY_DIRS"] = str(pathlib.Path.home() / "workspace/trinite/theseus/run/syslibs/usr/share/glvnd/egl_vendor.d")
        env["LIBGL_DRIVERS_PATH"] = str(syslibs / "dri")
    env.update({"DISPLAY": f":{display}", "PULSAR_RUNTIME_ROOT": str(state),
                "PULSAR_PORT": str(ws_port), "PULSAR_PASSWORD": WS_PASSWORD,
                "PULSAR_RUNTIME_INSTANCE_ID": f"continuum-{tag}",
                "PULSAR_RESOLUTION": "640x360", "PULSAR_FPS": "30",
                "PULSAR_VIDEO_ENCODER": "x264", "PULSAR_VIDEO_BITRATE": "1200",
                "PULSAR_VIDEO_PRESET": "ultrafast", "PULSAR_AUDIO_BITRATE": "128",
                "PULSAR_CONTINUUM_SOCKET": str(writer_sock),
                "PULSAR_CONTINUUM_TOKEN": TOKEN})
    log_path = work / f"{tag}-pulsar.log"
    log = open(log_path, "wb")
    proc = subprocess.Popen([str(exe)], stdout=log, stderr=subprocess.STDOUT,
                            env=env, start_new_session=True)
    wait_log(log_path, "PULSAR_READY", 90)
    return proc, ObsClient(ws_port), log, log_path

def setup_scenes(client, work):
    for scene, cam, _ in SCENES:
        client.request("CreateScene", {"sceneName": scene})
        client.request("CreateInput", {
            "sceneName": scene, "inputName": cam, "inputKind": "ffmpeg_source",
            "inputSettings": {"local_file": str(work / f"{cam}.mp4"),
                              "is_local_file": True, "looping": True,
                              "close_when_inactive": False,
                              "restart_on_activate": True, "hw_decode": False},
            "sceneItemEnabled": True})

def start_stream(client, rtmp_port, key):
    client.request("SetStreamServiceSettings", {
        "streamServiceType": "rtmp_custom",
        "streamServiceSettings": {"server": f"rtmp://127.0.0.1:{rtmp_port}/live",
                                  "key": key}})
    client.request("StartStream")
    deadline = time.time() + 30
    while time.time() < deadline:
        if client.request("GetStreamStatus").get("outputActive"):
            return
        time.sleep(0.5)
    raise RuntimeError("stream jamais actif")

def start_receiver(work, tag, port):
    out = work / f"{tag}-pgm.flv"
    log = open(work / f"{tag}-receiver.log", "wb")
    proc = subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-loglevel", "info", "-nostats",
         "-listen", "1", "-timeout", "120", "-i", f"rtmp://127.0.0.1:{port}/live",
         "-map", "0", "-c", "copy", "-f", "flv", "-y", str(out)],
        stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    time.sleep(1.0)
    return proc, out, log

def stop_proc(proc, sig=signal.SIGTERM, timeout=15):
    if proc.poll() is None:
        proc.send_signal(sig)
        try: proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()

def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    make_sources(WORK)
    # Extract engine copy, drop plugin into ITS plugins dir (original untouched)
    extract = WORK / "extract"
    with tarfile.open(TARBALL) as tf:
        tf.extractall(extract)
    roots = [p for p in extract.iterdir() if p.is_dir()]
    root = roots[0]
    exe = root / "bin/pulsar"
    plugins_dir = root / "lib/x86_64-linux-gnu/obs-plugins"
    shutil.copy(PLUGIN_SO, plugins_dir / "pulsar-continuum.so")
    print(f"engine={exe} plugin={PLUGIN_SO}", flush=True)

    xvfb = subprocess.Popen(["Xvfb", ":97", "-screen", "0", "1280x720x24"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    try:
        # ---------- Phase 1: real show ----------
        writer, journal, wsock, wlog = start_writer(WORK, "show")
        receiver, pgm, rlog = start_receiver(WORK, "show", 11951)
        # ISO sidecars: isolated recording per source feed, parallel to show
        iso = {}
        iso_start_wall = time.time_ns()
        for scene, cam, color in SCENES:
            out = WORK / f"iso-{cam}.mkv"
            log = open(WORK / f"iso-{cam}.log", "wb")
            proc = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re",
                 "-stream_loop", "-1", "-i", str(WORK / f"{cam}.mp4"),
                 "-map", "0:v", "-c:v", "libx264", "-preset", "ultrafast",
                 "-pix_fmt", "yuv420p", "-r", "30", "-y", str(out)],
                stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            iso[cam] = (proc, out, log)
        orion = WriterClient(wsock, "orion")
        iso_client = WriterClient(wsock, "iso")
        for scene, cam, color in SCENES:
            iso_client.send("marker", source_id=cam, output_id="ISO",
                            payload=f"kind=iso_start;file=iso-{cam}.mkv")
        proc, client, elog, elog_path = start_engine(
            WORK, "show", 14471, 97, wsock, exe)
        setup_scenes(client, WORK)
        client.request("SetCurrentProgramScene", {"sceneName": "Scene A"})
        time.sleep(1.0)
        start_stream(client, 11951, "continuum-show")
        show_t0 = time.time()
        expected_takes = ["Scene A"]
        script = [("Scene B", 3.0), ("Scene C", 3.0), ("Scene A", 3.0),
                  ("Scene B", 3.0)]
        for i, (scene, hold) in enumerate(script):
            time.sleep(hold)
            intent_id = f"orion-take-{i+1}"
            orion.send("intent", intent_id=intent_id, source_id=scene,
                       payload="action=take;transition=cut")
            client.request("SetCurrentProgramScene", {"sceneName": scene})
            expected_takes.append(scene)
            if i == 0:
                # mutation: transform the program scene item + marker
                items = client.request("GetSceneItemList",
                                       {"sceneName": "Scene B"})["sceneItems"]
                item_id = items[0]["sceneItemId"]
                client.request("SetSceneItemTransform", {
                    "sceneName": "Scene B", "sceneItemId": item_id,
                    "sceneItemTransform": {"positionX": 40.0, "positionY": 30.0,
                                           "scaleX": 0.9, "scaleY": 0.9}})
                orion.send("marker", payload="kind=operator_marker;label=beat-1")
                # mutations the engine must journalise as facts:
                client.request("SetInputVolume",
                               {"inputName": "camB", "inputVolumeMul": 0.5})
                client.request("CreateSourceFilter", {
                    "sourceName": "camB", "filterName": "ContinuumGrade",
                    "filterKind": "color_filter_v2",
                    "filterSettings": {"brightness": 0.05}})
                transitions = client.request("GetSceneTransitionList")
                names = [t["transitionName"] for t in transitions.get("transitions", [])]
                if "Fade" in names:
                    client.request("SetCurrentSceneTransition",
                                   {"transitionName": "Fade"})
            if i == 1:
                # intent explicitly aborted, never executed
                orion.send("intent", intent_id="orion-aborted",
                           source_id="Scene A", payload="action=take")
                orion.send("abort", intent_id="orion-aborted",
                           source_id="Scene A", payload="reason=operator_cancel")
        time.sleep(3.0)
        client.request("StopStream")
        time.sleep(1.5)
        for scene, cam, color in SCENES:
            iso_client.send("marker", source_id=cam, output_id="ISO",
                            payload=f"kind=iso_stop;file=iso-{cam}.mkv")
        client.close()
        stop_proc(proc)
        elog.close()
        for cam, (p, out, log) in iso.items():
            stop_proc(p, signal.SIGINT, 10)
            log.close()
        stop_proc(receiver, signal.SIGINT, 10); rlog.close()
        orion.close(); iso_client.close()
        stop_proc(writer); wlog.close()
        print(f"phase1 wall={time.time()-show_t0:.1f}s", flush=True)

        evs = parse_journal(journal)
        verify = subprocess.run([str(BUILD / "continuum_tool"), "verify", str(journal)],
                                capture_output=True, text=True)
        print(verify.stdout.strip(), verify.stderr.strip())
        check("journal chain verifies (tool)", verify.returncode == 0 and
              "torn_tail=0" in verify.stdout, verify.stdout.strip())
        check("seq gapless, no duplicates",
              [e["seq"] for e in evs] == list(range(len(evs))), f"count={len(evs)}")
        by_type = {}
        for e in evs:
            by_type[e["type"]] = by_type.get(e["type"], 0) + 1
        print("event types:", by_type)
        summary["phase1_event_types"] = by_type
        takes = [e for e in evs if e["type"] == "take"]
        take_scenes = [e["source_id"] for e in takes]
        check("real engine takes journalised in order",
              take_scenes == expected_takes, f"takes={take_scenes}")
        intents = {e["intent_id"]: e for e in evs if e["type"] == "intent"}
        correlated = [e for e in takes if e["intent_id"] in intents]
        check("Orion intents correlated to engine takes",
              len(correlated) == len(script) and
              all("correlated=writer" in e["payload"] for e in correlated),
              f"correlated={len(correlated)}/{len(script)}")
        check("causal order intent before its take",
              all(intents[e["intent_id"]]["seq"] < e["seq"] for e in correlated))
        aborts = [e for e in evs if e["type"] == "abort"]
        check("explicit abort journalised, not executed",
              len(aborts) == 1 and aborts[0]["intent_id"] == "orion-aborted" and
              take_scenes.count("Scene A") == 2, f"aborts={len(aborts)}")
        check("mutations journalised (engine facts)",
              by_type.get("mutation", 0) >= 3, f"mutations={by_type.get('mutation',0)}")
        check("output_start/output_end journalised",
              by_type.get("output_start", 0) == 1 and by_type.get("output_end", 0) == 1)
        check("media time non-decreasing",
              all(evs[i]["media_ns"] <= evs[i+1]["media_ns"] for i in range(len(evs)-1)))
        engine_log = elog_path.read_text(errors="replace")
        m = re.search(r"pulsar-continuum \| unload enqueued=(\d+) acked=(\d+) dropped=(\d+)",
                      engine_log)
        check("plugin emitter acked all, dropped none",
              bool(m) and m.group(1) == m.group(2) and m.group(3) == "0",
              m.group(0) if m else "unload line absent")
        engine_events = [e for e in evs if "emitter=engine" in e["payload"]]
        check("engine events in journal == plugin acks",
              bool(m) and len(engine_events) == int(m.group(2)),
              f"journal_engine={len(engine_events)}")

        # ISO: reread, sync with journal takes, drift
        iso_stats = {}
        for scene, cam, color in SCENES:
            out = WORK / f"iso-{cam}.mkv"
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v",
                 "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(out)],
                capture_output=True, text=True)
            pts = [float(x.strip(",")) for x in probe.stdout.split() if x.strip(",")]
            iso_stats[cam] = pts
            drift_ms = None
            if len(pts) > 60:
                # frame i should sit at i/30; drift = last frame error
                drift_ms = (pts[-1] - (len(pts) - 1) / 30.0) * 1000
            check(f"ISO {cam} recorded isolated + reread",
                  len(pts) > 300, f"frames={len(pts)} duration={pts[-1]:.2f}s "
                  f"drift_vs_30fps={drift_ms:.1f}ms" if pts else "empty")
            summary[f"iso_{cam}"] = {"frames": len(pts),
                                     "duration_s": round(pts[-1], 3) if pts else 0,
                                     "drift_ms": round(drift_ms, 2) if drift_ms is not None else None}
        # take wall time -> ISO pts offset (ISO started before engine)
        align_err = []
        for e in takes:
            cam = dict((s, c) for s, c, _ in SCENES)[e["source_id"]]
            pts = iso_stats[cam]
            expect = (e["wall_ns"] - iso_start_wall) / 1e9
            nearest = min(pts, key=lambda p: abs(p - expect))
            align_err.append(abs(nearest - expect) * 1000)
        check("ISO frames align with journal takes (<2 frames)",
              align_err and max(align_err) < 67,
              f"max_err_ms={max(align_err):.1f} per_take={[round(x,1) for x in align_err]}")
        # PGM colours per take segment (midpoint, media-relative to output_start)
        out_start = next(e for e in evs if e["type"] == "output_start")
        seg_colors = []
        take_after = [e for e in takes]
        for i, e in enumerate(take_after):
            start = max(e["media_ns"], out_start["media_ns"])
            end = (take_after[i+1]["media_ns"] if i + 1 < len(take_after)
                   else next(x["media_ns"] for x in evs if x["type"] == "output_end"))
            mid = (start + end) / 2e9 - out_start["media_ns"] / 1e9
            if mid < 0.3:
                continue
            seg_colors.append((e["source_id"], round(mid, 2),
                               classify(avg_color(pgm, mid))))
        expected_colors = [dict((s, c) for s, _, c in SCENES)[s]
                           for s, _, _ in seg_colors]
        check("PGM output colours match journalised takes",
              [c for _, _, c in seg_colors] == expected_colors,
              f"segments={seg_colors}")

        # ---------- Phase 2: replay drives a fresh engine ----------
        writer2, journal2, wsock2, wlog2 = start_writer(WORK, "replay")
        receiver2, pgm2, rlog2 = start_receiver(WORK, "replay", 11952)
        replay_client = WriterClient(wsock2, "replay")
        replay_client.send("marker", payload="kind=replay_start;source=show.journal")
        proc2, client2, elog2, elog2_path = start_engine(
            WORK, "replay", 14472, 97, wsock2, exe)
        setup_scenes(client2, WORK)
        # Replay driver: journal takes in media order, scaled 0.8x.
        scale = 0.8
        client2.request("SetCurrentProgramScene", {"sceneName": takes[0]["source_id"]})
        time.sleep(1.0)
        start_stream(client2, 11952, "continuum-replay")
        replay_t0 = time.time()
        # Schedule post-output takes from the journal media clock relative
        # to output_start (the on-air timeline), scaled.
        for e in takes[1:]:
            target = replay_t0 + (e["media_ns"] - out_start["media_ns"]) / 1e9 * scale
            delay = target - time.time()
            if delay > 0:
                time.sleep(delay)
            client2.request("SetCurrentProgramScene", {"sceneName": e["source_id"]})
        time.sleep(3.0)
        client2.request("StopStream")
        time.sleep(1.5)
        replay_client.send("marker", payload="kind=replay_end")
        client2.close()
        stop_proc(proc2); elog2.close()
        stop_proc(receiver2, signal.SIGINT, 10); rlog2.close()
        replay_client.close()
        stop_proc(writer2); wlog2.close()

        evs2 = parse_journal(journal2)
        takes2 = [e for e in evs2 if e["type"] == "take"]
        check("replay reproduced take sequence on real engine",
              [e["source_id"] for e in takes2] == take_scenes,
              f"replay_takes={[e['source_id'] for e in takes2]}")
        gaps1 = [(takes[i+1]["media_ns"] - takes[i]["media_ns"]) / 1e9
                 for i in range(len(takes) - 1)]
        gaps2 = [(takes2[i+1]["media_ns"] - takes2[i]["media_ns"]) / 1e9
                 for i in range(len(takes2) - 1)]
        ratios = [g2 / g1 for g1, g2 in zip(gaps1, gaps2) if g1 > 0]
        check("replay take spacing follows journal (scaled, on-air gaps)",
              len(ratios) > 1 and all(0.6 < r < 1.1 for r in ratios[1:]),
              f"gaps1={[round(g,2) for g in gaps1]} gaps2={[round(g,2) for g in gaps2]}")
        out_start2 = next(e for e in evs2 if e["type"] == "output_start")
        seg2 = []
        for i, e in enumerate(takes2):
            start = max(e["media_ns"], out_start2["media_ns"])
            end = (takes2[i+1]["media_ns"] if i + 1 < len(takes2)
                   else next(x["media_ns"] for x in evs2 if x["type"] == "output_end"))
            mid = (start + end) / 2e9 - out_start2["media_ns"] / 1e9
            if mid < 0.3:
                continue
            seg2.append((e["source_id"], round(mid, 2), classify(avg_color(pgm2, mid))))
        check("replay PGM colours match original show",
              [c for _, _, c in seg2] == [c for _, _, c in seg_colors],
              f"replay_segments={seg2}")
        summary["phase1_takes"] = take_scenes
        summary["phase2_takes"] = [e["source_id"] for e in takes2]
    finally:
        xvfb.terminate()
    (WORK / "summary.json").write_text(json.dumps(summary, indent=2))
    print("SHOW_E2E", "FAIL " + ",".join(fails) if fails else "ALL PASS")
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
