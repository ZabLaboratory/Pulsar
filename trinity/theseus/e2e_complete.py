#!/usr/bin/env python3
"""Preuves E2E Theseus complet (127.0.0.1 uniquement, aucune clé réelle) :
  rtmps   : egress TLS vérifié + certificat invalide rejeté
  standby : froid (filler) vs chaud (kill -9) vs moteur figé (SIGSTOP)
  soak    : >= 10 min, >= 5 remplacements, une seule session plateforme
Producteurs = ffmpeg testsrc2+sine (contrat H.264/AAC identique entre
générations, fréquence sine distincte par génération). Stream key : mock
ZabAuth local, jamais loggée ni connue du harnais.
"""
import secrets, json, os, pathlib, re, shutil, signal, socket, ssl, subprocess, sys
import threading, time, urllib.request, urllib.error

HERE = pathlib.Path(__file__).resolve().parent
RUN = HERE / "run-complete"
INGEST, PLATFORM, TLS_PORT, ZAB = 11945, 11946, 11947, 18909
TOKEN = secrets.token_hex(16)  # per-run, loopback harness only
INGEST_ID = secrets.token_hex(16)  # per-run, loopback harness only

def wait_log(path, needle, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists() and needle in path.read_text(errors="replace"):
            return True
        time.sleep(0.2)
    raise TimeoutError(f"{needle} dans {path}:\n{path.read_text(errors='replace')[-2000:] if path.exists() else ''}")

def producer(freq, log_path):
    log = open(log_path, "wb")
    p = subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re",
         "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
         "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000",
         "-map", "0:v", "-map", "1:a",
         "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "1200k",
         "-g", "60", "-keyint_min", "60", "-sc_threshold", "0",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
         "-f", "flv", f"rtmp://127.0.0.1:{INGEST}/ingest/{INGEST_ID}"],
        stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    p._log = log
    return p

def kill9(p):
    if p.poll() is None:
        p.send_signal(signal.SIGKILL)
    p.wait(); p._log.close()

def analyze(flv):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "packet=codec_type,pts_time,flags,size", "-of", "json", str(flv)],
        capture_output=True, text=True)
    packets = json.loads(probe.stdout)["packets"]
    out = {}
    for kind in ("video", "audio"):
        pk = [p for p in packets if p["codec_type"] == kind]
        pts = [float(p["pts_time"]) for p in pk]
        diffs = [round(pts[i] - pts[i-1], 3) for i in range(1, len(pts))]
        out[kind] = {
            "packets": len(pk),
            "first_pts": pts[0] if pts else None,
            "last_pts": pts[-1] if pts else None,
            "max_gap_s": max(diffs, default=0),
            "gaps_over_100ms": [(d, round(pts[i], 3)) for i, d in enumerate(diffs)
                                if d > 0.1],
            "monotone_pts": all(d >= 0 for d in diffs)}
    out["keyframes"] = sum(1 for p in packets if p["codec_type"] == "video"
                           and "K" in p.get("flags", ""))
    dec = subprocess.run(["ffmpeg", "-v", "error", "-i", str(flv),
                          "-f", "null", "-"], capture_output=True, text=True)
    out["decode_exit"] = dec.returncode
    out["decode_errors"] = dec.stderr.strip().splitlines()[:10]
    fmt = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "format=duration,size", "-of", "json", str(flv)],
                         capture_output=True, text=True)
    out["format"] = json.loads(fmt.stdout)["format"]
    return out

class Stack:
    """Récepteur plateforme + Theseus (+ terminateur TLS optionnel)."""
    def __init__(self, tag, tls=False, ca=None):
        self.work = RUN / tag
        if self.work.exists():
            shutil.rmtree(self.work)
        self.work.mkdir(parents=True)
        self.received = self.work / "received.flv"
        self.rlog = open(self.work / "receiver.log", "wb")
        self.receiver = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "info", "-nostats",
             "-listen", "1", "-timeout", "120",
             "-i", f"rtmp://127.0.0.1:{PLATFORM}/live",
             "-map", "0", "-c", "copy", "-f", "flv", "-y", str(self.received)],
            stdout=self.rlog, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        time.sleep(1.0)
        self.tls_stats = {}
        if tls:
            self._start_tls_terminator(ca)
        self.tlog_path = self.work / "theseus.log"
        self.tlog = open(self.tlog_path, "wb")
        args = [sys.executable, str(HERE / "theseus.py"),
                "--ingest-port", str(INGEST),
                "--platform-port", str(TLS_PORT if tls else PLATFORM),
                "--zabauth-url", f"http://127.0.0.1:{ZAB}",
                "--destination", tag]
        if tls:
            args += ["--platform-tls", "--platform-ca", str(ca),
                     "--platform-server-name", "localhost"]
        env = dict(os.environ, THESEUS_ZABAUTH_TOKEN=TOKEN,
                   THESEUS_INGEST_ID=INGEST_ID)
        self.theseus = subprocess.Popen(args, stdout=self.tlog,
                                        stderr=subprocess.STDOUT, env=env)
        wait_log(self.tlog_path, "egress_published", 30)

    def _start_tls_terminator(self, ca):
        cert = RUN / "tls" / "server.pem"
        key = RUN / "tls" / "server-key.pem"
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", TLS_PORT)); srv.listen(2); srv.settimeout(60)
        stats = self.tls_stats
        def run():
            try:
                raw, _ = srv.accept()
                conn = ctx.wrap_socket(raw, server_side=True)
                stats["tls_version"] = conn.version()
                stats["tls_cipher"] = conn.cipher()[0] if conn.cipher() else None
                up = socket.create_connection(("127.0.0.1", PLATFORM), timeout=10)
                stats["bytes_encrypted_side"] = 0
                def pump(a, b, count=False):
                    try:
                        while True:
                            data = a.recv(65536)
                            if not data:
                                break
                            if count:
                                stats["bytes_encrypted_side"] += len(data)
                            b.sendall(data)
                    except OSError:
                        pass
                    try:
                        b.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
                t1 = threading.Thread(target=pump, args=(conn, up, True), daemon=True)
                t2 = threading.Thread(target=pump, args=(up, conn), daemon=True)
                t1.start(); t2.start(); t1.join(); t2.join()
            except Exception as e:
                stats["error"] = f"{type(e).__name__}: {e}"
            finally:
                srv.close()
        threading.Thread(target=run, daemon=True).start()

    def events(self):
        return [json.loads(l) for l in
                self.tlog_path.read_text(errors="replace").splitlines()
                if l.strip().startswith("{")]

    def finish(self):
        if self.theseus.poll() is None:
            self.theseus.send_signal(signal.SIGINT)
            try:
                self.theseus.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.theseus.kill(); self.theseus.wait()
        self.tlog.close()
        try:
            receiver_exit = self.receiver.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.receiver.terminate()
            receiver_exit = self.receiver.wait(timeout=5)
        self.rlog.close()
        rlog = (self.work / "receiver.log").read_text(errors="replace")
        redacted = re.sub(r"mock-[0-9a-f]+", "<stream-key>", rlog)
        (self.work / "receiver.log").write_text(redacted)
        tlog = self.tlog_path.read_text(errors="replace")
        result = {
            "platform_sessions": redacted.count("Input #0, flv"),
            "receiver_exit": receiver_exit,
            "stream_key_leak_in_theseus_log": "mock-" in tlog,
            "theseus_events": self.events(),
            "tls": self.tls_stats,
            "analysis": analyze(self.received)}
        (self.work / "summary.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False))
        return result

def start_zabauth():
    log = open(RUN / "zabauth-mock.log", "wb")
    zab = subprocess.Popen(
        [sys.executable, str(HERE / "zabauth_mock.py")],
        stdout=log, stderr=subprocess.STDOUT,
        env=dict(os.environ, ZABAUTH_MOCK_TOKEN=TOKEN,
                 ZABAUTH_MOCK_PORT=str(ZAB)))
    wait_log(RUN / "zabauth-mock.log", "zabauth_mock_listening", 15)
    return zab, log

def zabauth_checks():
    out = {}
    for label, headers in [("no_token", {}),
                           ("wrong_token", {"Authorization": "Bearer faux"})]:
        req = urllib.request.Request(
            f"http://127.0.0.1:{ZAB}/api/v1/stream-key?destination=check",
            headers=headers)
        try:
            urllib.request.urlopen(req, timeout=5)
            out[label] = "200 (ÉCHEC)"
        except urllib.error.HTTPError as e:
            out[label] = e.code
    req = urllib.request.Request(
        f"http://127.0.0.1:{ZAB}/api/v1/stream-key/rotate?destination=check",
        method="POST", headers={"Authorization": f"Bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=5) as r:
        out["rotate"] = r.status
        out["rotate_cache_control"] = r.headers.get("Cache-Control")
    return out

def make_certs():
    tls = RUN / "tls"
    if tls.exists():
        shutil.rmtree(tls)
    tls.mkdir(parents=True)
    def run(*a):
        subprocess.run(a, check=True, capture_output=True, text=True)
    # CA principale + certificat serveur SAN localhost/127.0.0.1
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", str(tls / "ca-key.pem"), "-out", str(tls / "ca.pem"),
        "-days", "2", "-subj", "/CN=Theseus Test CA")
    run("openssl", "req", "-newkey", "rsa:2048", "-nodes",
        "-keyout", str(tls / "server-key.pem"), "-out", str(tls / "server.csr"),
        "-subj", "/CN=localhost")
    (tls / "san.ext").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    run("openssl", "x509", "-req", "-in", str(tls / "server.csr"),
        "-CA", str(tls / "ca.pem"), "-CAkey", str(tls / "ca-key.pem"),
        "-CAcreateserial", "-out", str(tls / "server.pem"), "-days", "2",
        "-extfile", str(tls / "san.ext"))
    # CA étrangère (certificat invalide côté Theseus)
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", str(tls / "other-ca-key.pem"), "-out", str(tls / "other-ca.pem"),
        "-days", "2", "-subj", "/CN=Other CA")
    return tls

def mode_rtmps():
    tls = make_certs()
    results = {"zabauth": zabauth_checks()}
    # 1. RTMPS valide : flux chiffré reçu et décodé
    stack = Stack("rtmps", tls=True, ca=tls / "ca.pem")
    gen = producer(440, stack.work / "gen1.log")
    time.sleep(10)
    kill9(gen)
    results["rtmps_valid"] = stack.finish()
    # 2. Certificat invalide (mauvaise CA) : rejeté, aucune publication
    #    3. Nom d'hôte incohérent : rejeté aussi
    for label, ca, name in [("wrong_ca", tls / "other-ca.pem", "localhost"),
                            ("wrong_hostname", tls / "ca.pem", "wrong.example")]:
        # récepteur + terminateur frais pour chaque tentative
        stack = Stack.__new__(Stack)
        stack.work = RUN / f"rtmps-{label}"
        if stack.work.exists():
            shutil.rmtree(stack.work)
        stack.work.mkdir(parents=True)
        stack.received = stack.work / "received.flv"
        stack.rlog = open(stack.work / "receiver.log", "wb")
        stack.receiver = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "info", "-nostats",
             "-listen", "1", "-timeout", "30",
             "-i", f"rtmp://127.0.0.1:{PLATFORM}/live",
             "-map", "0", "-c", "copy", "-f", "flv", "-y", str(stack.received)],
            stdout=stack.rlog, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        time.sleep(1.0)
        stack.tls_stats = {}
        stack._start_tls_terminator(tls / "ca.pem")
        env = dict(os.environ, THESEUS_ZABAUTH_TOKEN=TOKEN,
                   THESEUS_INGEST_ID=INGEST_ID)
        proc = subprocess.Popen(
            [sys.executable, str(HERE / "theseus.py"),
             "--ingest-port", str(INGEST), "--platform-port", str(TLS_PORT),
             "--platform-tls", "--platform-ca", str(ca),
             "--platform-server-name", name,
             "--zabauth-url", f"http://127.0.0.1:{ZAB}",
             "--destination", f"rtmps-{label}"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True)
        try:
            out, _ = proc.communicate(timeout=20)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            proc.kill(); out, _ = proc.communicate(); code = "timeout"
        results[label] = {
            "theseus_exit": code,
            "egress_published": "egress_published" in out,
            "error_tail": [l for l in out.splitlines() if l.strip()][-3:],
            "tls_terminator": stack.tls_stats}
        stack.receiver.terminate()
        try:
            stack.receiver.wait(timeout=5)
        except subprocess.TimeoutExpired:
            stack.receiver.kill(); stack.receiver.wait()
        stack.rlog.close()
        time.sleep(1.0)
    (RUN / "rtmps-summary.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False))
    a = results["rtmps_valid"]["analysis"]
    print(json.dumps({
        "zabauth": results["zabauth"],
        "rtmps_tls": results["rtmps_valid"]["tls"],
        "rtmps_sessions": results["rtmps_valid"]["platform_sessions"],
        "rtmps_video_packets": a["video"]["packets"],
        "rtmps_audio_packets": a["audio"]["packets"],
        "rtmps_decode_exit": a["decode_exit"],
        "wrong_ca": results["wrong_ca"],
        "wrong_hostname": results["wrong_hostname"]}, indent=2, ensure_ascii=False))
    return results

def mode_standby():
    results = {}
    # A. Froid : kill -9 sans standby, filler 200 ms, redémarrage
    stack = Stack("standby-cold")
    g1 = producer(440, stack.work / "gen1.log")
    time.sleep(8); kill9(g1)
    time.sleep(3)
    g2 = producer(550, stack.work / "gen2.log")
    time.sleep(8); kill9(g2)
    results["cold"] = stack.finish()
    # B. Chaud : standby pré-bufferée, kill -9 active, bascule auto
    stack = Stack("standby-hot")
    g1 = producer(440, stack.work / "gen1.log")
    time.sleep(3)
    g2 = producer(550, stack.work / "gen2.log")
    wait_log(stack.tlog_path, "standby_ready", 30)
    time.sleep(5); kill9(g1)
    time.sleep(8); kill9(g2)
    results["hot_kill"] = stack.finish()
    # C. Figé : SIGSTOP active (pas d'EOF), watchdog bascule
    stack = Stack("standby-hang")
    g1 = producer(440, stack.work / "gen1.log")
    time.sleep(3)
    g2 = producer(550, stack.work / "gen2.log")
    wait_log(stack.tlog_path, "standby_ready", 30)
    time.sleep(5)
    g1.send_signal(signal.SIGSTOP)
    wait_log(stack.tlog_path, '"event": "failover"', 15)
    kill9(g1)
    time.sleep(8); kill9(g2)
    results["hang_watchdog"] = stack.finish()
    (RUN / "standby-summary.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False))
    for label, r in results.items():
        a = r["analysis"]
        failovers = [e for e in r["theseus_events"] if e["event"] == "failover"]
        print(f"{label}: sessions={r['platform_sessions']} "
              f"max_gap_video={a['video']['max_gap_s']}s "
              f"max_gap_audio={a['audio']['max_gap_s']}s "
              f"gaps_video>100ms={a['video']['gaps_over_100ms']} "
              f"gaps_audio>100ms={a['audio']['gaps_over_100ms']} "
              f"failovers={failovers} decode={a['decode_exit']}", flush=True)
    return results

def mode_soak(duration=620, kill_every=100):
    stack = Stack("soak")
    events = []
    t0 = time.time()
    def log(msg):
        line = f"t+{time.time()-t0:7.1f}s {msg}"
        print(line, flush=True)
        events.append(line)
    gens = {}
    gen_no = 1
    gens[gen_no] = producer(440 + gen_no * 110, stack.work / f"gen{gen_no}.log")
    log(f"gen{gen_no} active")
    next_kill = t0 + kill_every
    standby_started = False
    kills = 0
    while time.time() - t0 < duration:
        now = time.time()
        if not standby_started and kills < 5 and now - t0 > 5:
            gen_no += 1
            gens[gen_no] = producer(440 + gen_no * 110,
                                    stack.work / f"gen{gen_no}.log")
            log(f"gen{gen_no} standby démarrée")
            standby_started = True
        if now >= next_kill and kills < 5:
            victim = gen_no - 1
            kill9(gens[victim])
            kills += 1
            log(f"gen{victim} tuée (kill -9) — remplacement {kills}/5, "
                f"gen{gen_no} doit basculer seule")
            next_kill = now + kill_every
            standby_started = False
            time.sleep(5)
            if kills < 5:
                gen_no += 1
                gens[gen_no] = producer(440 + gen_no * 110,
                                        stack.work / f"gen{gen_no}.log")
                log(f"gen{gen_no} standby démarrée")
                standby_started = True
        time.sleep(0.5)
    log(f"fin soak {duration}s, arrêt gen{gen_no}")
    for g in gens.values():
        if g.poll() is None:
            kill9(g)
    result = stack.finish()
    result["soak"] = {"duration_s": duration, "kills": kills,
                      "generations": gen_no, "events": events}
    (RUN / "soak-summary.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False))
    a = result["analysis"]
    failovers = [e for e in result["theseus_events"] if e["event"] == "failover"]
    print(json.dumps({
        "sessions": result["platform_sessions"],
        "duration_received": a["format"].get("duration"),
        "video_packets": a["video"]["packets"],
        "audio_packets": a["audio"]["packets"],
        "max_gap_video_s": a["video"]["max_gap_s"],
        "max_gap_audio_s": a["audio"]["max_gap_s"],
        "gaps_video_over_100ms": a["video"]["gaps_over_100ms"],
        "gaps_audio_over_100ms": a["audio"]["gaps_over_100ms"],
        "failovers": failovers,
        "decode_exit": a["decode_exit"],
        "egress_connections": [e for e in result["theseus_events"]
                               if e["event"] == "egress_published"]},
        indent=2, ensure_ascii=False))
    return result

def main():
    RUN.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1] if len(sys.argv) > 1 else "standby"
    zab, zab_log = start_zabauth()
    try:
        if mode == "rtmps":
            mode_rtmps()
        elif mode == "standby":
            mode_standby()
        elif mode == "soak":
            duration = int(os.environ.get("SOAK_DURATION", "620"))
            mode_soak(duration=duration)
        else:
            raise SystemExit(f"mode inconnu {mode}")
    finally:
        zab.terminate(); zab_log.close()

if __name__ == "__main__":
    main()
