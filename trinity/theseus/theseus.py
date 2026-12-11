#!/usr/bin/env python3
"""Theseus — cellule d'egress RTMP(S) qui survit au remplacement du moteur.

Architecture (docs/trinity/theseus.md, proposition du 11 août 2026) :
  Pulsar génération N (active)   ─┐
  Pulsar génération N+1 (standby)─┼─► Theseus ── une publication RTMPS ──► plateforme
  filler (freeze+silence)         ┘

Décision Mathias (2026-12-11) : la stream key appartient à ZabAuth.
Theseus la récupère par demande authentifiée au moment de publier, la garde
en mémoire uniquement, ne la logge jamais, ne la persiste jamais. Le moteur
(Pulsar) ne la reçoit jamais : il publie en local vers Theseus avec un
identifiant d'ingest local. La rotation reste côté ZabAuth ; Theseus
re-demande la clé à chaque (re)publication. Contrat exact côté ZabAuth :
docs/trinity/theseus-complet.md (le ZabAuth réel n'expose pas encore
d'endpoint stream-key — vérifié 2026-12-11, voir ce document).

Périmètre :
- ingest RTMP local (H.264/AAC), une génération active + une standby chaude ;
- admission sur frontière de GOP : sequence headers AVC/AAC comparés au
  contrat, commit au premier IDR ;
- hot standby : la candidate streame en continu, son GOP courant est
  pré-bufferé (keyframe + audio) ; bascule automatique sur déconnexion de
  l'active ou silence > watchdog (moteur figé), sans intervention, en
  rejouant le GOP pré-bufferé depuis l'IDR ;
- bascule frame-accurate (2026-12-11) : quand primaire et standby sont
  alimentées par la même source (egress Concordia multi-client), leurs
  paquets de même temps média arrivent au même instant mural. Theseus
  corrèle les arrivées (médiane) et aligne le GOP standby sur la
  timeline aval existante au lieu de le rejouer à last+33 : l'audio
  déjà entendu est jeté (continuité à la trame AAC près, 21,333 ms à
  48 kHz -- sous-trame impossible sans décodage/ré-encodage), la vidéo
  est rejouée depuis l'IDR pour la chaîne de référence avec PTS
  clampés monotones, et la timeline ne dérive pas : les remplacements
  répétés n'accumulent plus ~1 GOP de latence chacun. Corrélation
  invalide (source standby non alignée, filler actif) : repli explicite
  sur l'ancien replay à last+33, mode journalisé à chaque bascule ;
- timeline aval monotone, timestamps transposés par offset par génération ;
- sans standby, pendant le trou : filler = freeze dernière keyframe
  (cadence configurable, 200 ms par défaut) + silence AAC à cadence normale ;
- egress RTMP ou RTMPS (TLS, vérification de certificat obligatoire) ;
- aucune reconnexion aval pendant un remplacement moteur.

Hors périmètre : changement de codec/résolution/framerate à chaud,
redondance de Theseus lui-même, dashboard, relay générique.

Stdlib uniquement (portable Windows/Linux, aucune API POSIX non gardée).
"""
import argparse, hashlib, hmac, json, os, socket, ssl, struct, sys
import threading, time
import urllib.request, urllib.error, urllib.parse

MAX_RTMP_MESSAGE = 16 * 1024 * 1024   # borne anti-DoS ingest/egress
MAX_AMF_DEPTH = 32

# ---------------------------------------------------------------- AMF0 ----
def amf_encode(v):
    if v is None:
        return b"\x05"
    if isinstance(v, bool):
        return b"\x01" + (b"\x01" if v else b"\x00")
    if isinstance(v, (int, float)):
        return b"\x00" + struct.pack(">d", float(v))
    if isinstance(v, str):
        b = v.encode()
        return b"\x02" + struct.pack(">H", len(b)) + b
    if isinstance(v, dict):
        out = b"\x03"
        for k, val in v.items():
            kb = k.encode()
            out += struct.pack(">H", len(kb)) + kb + amf_encode(val)
        return out + b"\x00\x00\x09"
    if isinstance(v, (list, tuple)):
        out = b"\x0a" + struct.pack(">I", len(v))
        for val in v:
            out += amf_encode(val)
        return out
    raise TypeError(type(v))

def amf_decode_all(data):
    vals, off = [], 0
    while off < len(data):
        v, off = _amf_decode(data, off)
        vals.append(v)
    return vals

def _amf_decode(data, off, depth=0):
    # Bornes strictes : l'ingest est local mais un moteur compromis/figé ne
    # doit ni crasher le parseur ni le faire boucler (revue sécurité).
    if depth > MAX_AMF_DEPTH:
        raise ValueError("AMF0 profondeur excessive")
    if off >= len(data):
        raise ValueError("AMF0 tronqué")
    t = data[off]; off += 1
    def need(n):
        if off + n > len(data):
            raise ValueError("AMF0 tronqué")
    if t == 0x00:
        need(8)
        return struct.unpack(">d", data[off:off+8])[0], off + 8
    if t == 0x01:
        need(1)
        return data[off] != 0, off + 1
    if t == 0x02:
        need(2)
        n = struct.unpack(">H", data[off:off+2])[0]
        if off + 2 + n > len(data):
            raise ValueError("AMF0 chaîne tronquée")
        return data[off+2:off+2+n].decode(errors="replace"), off + 2 + n
    if t in (0x03, 0x08):
        if t == 0x08:
            need(4); off += 4  # ecma array count (indicative)
        obj = {}
        while True:
            need(2)
            n = struct.unpack(">H", data[off:off+2])[0]; off += 2
            if n == 0:
                need(1); off += 1  # end marker 0x09
                break
            if off + n > len(data):
                raise ValueError("AMF0 clé tronquée")
            key = data[off:off+n].decode(errors="replace"); off += n
            obj[key], off = _amf_decode(data, off, depth + 1)
        return obj, off
    if t in (0x05, 0x06):
        return None, off
    if t == 0x0a:
        need(4)
        n = struct.unpack(">I", data[off:off+4])[0]; off += 4
        if n > 10000:
            raise ValueError("AMF0 tableau excessif")
        arr = []
        for _ in range(n):
            v, off = _amf_decode(data, off, depth + 1)
            arr.append(v)
        return arr, off
    if t == 0x0c:
        need(4)
        n = struct.unpack(">I", data[off:off+4])[0]
        if off + 4 + n > len(data):
            raise ValueError("AMF0 long string tronquée")
        return data[off+4:off+4+n].decode(errors="replace"), off + 4 + n
    raise ValueError(f"AMF0 type inconnu {t}")

# ------------------------------------------------------------- RTMP wire --
class RTMPConn:
    """Chunk stream RTMP minimal : lecture fmt 0-3, écriture fmt 0."""
    def __init__(self, sock):
        self.sock = sock
        self.buf = b""
        self.in_chunk_size = 128
        self.out_chunk_size = 4096
        self.streams = {}   # csid -> dict(ts, delta, length, type, msid, payload, ext)
        self.send_lock = threading.Lock()
        self.bytes_in = 0

    def _read_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("EOF")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def handshake_server(self):
        c0c1 = self._read_exact(1537)
        if c0c1[0] != 3:
            raise ConnectionError(f"version RTMP {c0c1[0]}")
        s1 = struct.pack(">I", int(time.time())) + b"\x00\x00\x00\x00" + os.urandom(1528)
        self.sock.sendall(b"\x03" + s1 + c0c1[1:])
        self._read_exact(1536)  # C2

    def handshake_client(self):
        c1 = struct.pack(">I", int(time.time())) + b"\x00\x00\x00\x00" + os.urandom(1528)
        self.sock.sendall(b"\x03" + c1)
        s = self._read_exact(3073)
        if s[0] != 3:
            raise ConnectionError(f"version RTMP serveur {s[0]}")
        self.sock.sendall(s[1:1537])  # C2 = echo S1

    def read_message(self):
        """Retourne (type, timestamp_ms, payload, message_stream_id)."""
        while True:
            first = self._read_exact(1)[0]
            fmt, csid = first >> 6, first & 0x3f
            if csid == 0:
                csid = 64 + self._read_exact(1)[0]
            elif csid == 1:
                b = self._read_exact(2)
                csid = 64 + b[0] + 256 * b[1]
            st = self.streams.setdefault(csid, dict(ts=0, delta=0, length=0,
                                                     type=0, msid=0, payload=b"", ext=False))
            if fmt == 0:
                h = self._read_exact(11)
                ts = int.from_bytes(h[0:3], "big")
                st["length"] = int.from_bytes(h[3:6], "big")
                st["type"] = h[6]
                st["msid"] = struct.unpack("<I", h[7:11])[0]
                st["ext"] = ts == 0xffffff
                if st["ext"]:
                    ts = struct.unpack(">I", self._read_exact(4))[0]
                st["ts"], st["delta"] = ts, 0
                st["payload"] = b""
                if st["length"] > MAX_RTMP_MESSAGE:
                    raise ConnectionError(f"message RTMP excessif {st['length']}")
            elif fmt == 1:
                h = self._read_exact(7)
                delta = int.from_bytes(h[0:3], "big")
                st["length"] = int.from_bytes(h[3:6], "big")
                st["type"] = h[6]
                st["ext"] = delta == 0xffffff
                if st["ext"]:
                    delta = struct.unpack(">I", self._read_exact(4))[0]
                st["delta"] = delta
                st["ts"] += delta
                st["payload"] = b""
                if st["length"] > MAX_RTMP_MESSAGE:
                    raise ConnectionError(f"message RTMP excessif {st['length']}")
            elif fmt == 2:
                h = self._read_exact(3)
                delta = int.from_bytes(h, "big")
                st["ext"] = delta == 0xffffff
                if st["ext"]:
                    delta = struct.unpack(">I", self._read_exact(4))[0]
                st["delta"] = delta
                st["ts"] += delta
                st["payload"] = b""
            else:  # fmt 3 : continuation ou nouveau message même delta
                if st["ext"]:
                    self._read_exact(4)  # extended timestamp répété
                if not st["payload"] and st.get("complete", True):
                    st["ts"] += st["delta"]
            remaining = st["length"] - len(st["payload"])
            take = min(remaining, self.in_chunk_size)
            if take > 0:
                st["payload"] += self._read_exact(take)
            self.bytes_in += take
            if len(st["payload"]) < st["length"]:
                st["complete"] = False
                continue
            st["complete"] = True
            payload, st["payload"] = st["payload"], b""
            if st["type"] == 1 and len(payload) >= 4:  # Set Chunk Size
                self.in_chunk_size = struct.unpack(">I", payload[:4])[0] & 0x7fffffff
            return st["type"], st["ts"], payload, st["msid"]

    def send_message(self, mtype, timestamp, payload, msid=0, csid=None):
        if csid is None:
            csid = {8: 4, 9: 6, 18: 5}.get(mtype, 3)
        ts = max(0, int(timestamp)) % 2**32
        ext = ts >= 0xffffff
        with self.send_lock:
            first = True
            off = 0
            while first or off < len(payload):
                take = min(self.out_chunk_size, len(payload) - off)
                if first:
                    hdr = bytes([csid]) + min(ts, 0xffffff).to_bytes(3, "big") \
                        + len(payload).to_bytes(3, "big") + bytes([mtype]) \
                        + struct.pack("<I", msid)
                    if ext:
                        hdr += struct.pack(">I", ts)
                else:
                    hdr = bytes([0xc0 | csid])
                    if ext:
                        hdr += struct.pack(">I", ts)
                self.sock.sendall(hdr + payload[off:off+take])
                off += take
                first = False

    def send_command(self, name, txn, *args, msid=0):
        payload = amf_encode(name) + amf_encode(float(txn))
        for a in args:
            payload += amf_encode(a)
        self.send_message(20, 0, payload, msid=msid, csid=3)

# ------------------------------------------------------- media contract ---
# Silence AAC-LC 48 kHz stéréo (trame FLV complète, extraite d'un encodage
# ffmpeg anullsrc, vérifiée : ASC 0x1190 = LC/48k/2ch). Répétée à cadence
# 1024 échantillons pendant le trou.
SILENT_AAC_FLV = bytes.fromhex("af01211004608c1c")
AAC_FRAME_MS = 1024 / 48.0  # 21.333 ms à 48 kHz

def is_avc_sequence_header(p):
    return len(p) >= 2 and (p[0] & 0x0f) == 7 and p[1] == 0
def is_aac_sequence_header(p):
    return len(p) >= 2 and (p[0] >> 4) == 10 and p[1] == 0
def is_video_keyframe_nalu(p):
    return len(p) >= 2 and (p[0] >> 4) == 1 and (p[0] & 0x0f) == 7 and p[1] == 1
def contract_hash(avc_seq, aac_seq):
    h = hashlib.sha256()
    h.update(avc_seq or b""); h.update(b"|"); h.update(aac_seq or b"")
    return h.hexdigest()[:16]

# ------------------------------------------------------------- ZabAuth ----
class ZabAuthKeyProvider:
    """Récupère la stream key auprès de ZabAuth par demande authentifiée.

    Contrat (aligné sur le ZabAuth réel, vérifié 2026-12-11 : FastAPI
    derrière ZabGate, préfixe /api/v1, Bearer = service token ZabAuth à
    scope `paths`, identité injectée en X-Authenticated-* par ZabGate ;
    endpoint implémenté côté ZabAuth 2026-12-11, branche
    Anaïs-Recherche-zabauth-streamkey, validé E2E derrière vrai ZabGate) :

      GET {base}/api/v1/stream-key?destination=<id>
      Authorization: Bearer <service token Theseus, scope stream-key>
      200 {"destination": ..., "stream_key": ..., "key_version": n,
           "rotated_at": "..."}   + Cache-Control: no-store
      401 token absent/invalide · 403 scope insuffisant ·
      404 destination inconnue · 429 rate-limit · 503 ZabAuth/DB down

    La clé n'existe qu'en mémoire, le temps de la publication. Jamais
    loggée, jamais persistée. Rotation côté ZabAuth : re-demande à chaque
    (re)publication. HTTPS obligatoire hors loopback (le mock VM est en
    http://127.0.0.1, documenté comme mock).
    """
    def __init__(self, base_url, auth_token, destination,
                 path="/api/v1/stream-key"):
        u = urllib.parse.urlparse(base_url)
        loopback = u.hostname in ("127.0.0.1", "localhost", "::1")
        if u.scheme != "https" and not (u.scheme == "http" and loopback):
            raise ValueError(
                f"ZabAuth : HTTPS obligatoire hors loopback (reçu {u.scheme}://{u.hostname})")
        self.base_url = base_url.rstrip("/")
        self.auth_token = auth_token      # credential Theseus→ZabAuth, pas la stream key
        self.destination = destination
        self.path = path
        self.last_key_version = None

    def fetch_stream_key(self):
        url = (f"{self.base_url}{self.path}?"
               + urllib.parse.urlencode({"destination": self.destination}))
        req = urllib.request.Request(
            url, headers={"Authorization": f"Bearer {self.auth_token}",
                          "Accept": "application/json"})
        # Never follow redirects with the Authorization header attached:
        # a 3xx from a compromised/misconfigured endpoint must not leak
        # the service token to the redirect target.
        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **kw):
                return None
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(req, timeout=5) as resp:
                raw = resp.read(65536)   # borne : une clé n'est pas un payload
                cache = resp.headers.get("Cache-Control", "")
                body = json.loads(raw.decode())
        except urllib.error.HTTPError as e:
            # Jamais le corps d'erreur dans le log (peut contenir n'importe quoi)
            raise RuntimeError(
                f"ZabAuth refuse la demande de clé : HTTP {e.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise RuntimeError(f"ZabAuth injoignable : {type(e).__name__}") from None
        key = body.get("stream_key")
        if not key or not isinstance(key, str):
            raise RuntimeError("ZabAuth : réponse sans stream_key")
        if body.get("destination") not in (None, self.destination):
            raise RuntimeError("ZabAuth : destination de réponse incohérente")
        self.last_key_version = body.get("key_version")
        if "no-store" not in cache:
            log("zabauth_cache_control_absent",
                note="Cache-Control: no-store attendu sur la réponse stream-key")
        return key  # mémoire seule ; l'appelant ne doit pas la logger

def redact(text, secret):
    return text.replace(secret, "<stream-key>") if secret else text

# ---------------------------------------------------------------- core ----
def log(event, **kw):
    print(json.dumps({"t": round(time.time(), 3), "event": event, **kw},
                     ensure_ascii=False), flush=True)

class Generation:
    _next = 0
    def __init__(self):
        Generation._next += 1
        self.epoch = Generation._next
        self.avc_seq = None
        self.aac_seq = None
        self.metadata = None
        self.committed = False
        self.offset = None
        self.target_ts = None
        self.rejected = False
        self.video_frames = 0
        self.audio_frames = 0
        self.dropped_pre_commit = 0
        self.dropped_stale = 0
        self.delta_min = None
        self.delta_max = None
        self.first_keyframe_in_ts = None
        self.last_media_wall = None     # monotonic, watchdog
        self.last_audio_wall = None     # monotonic, trou audio actif
        self.buffer = []                # standby : GOP pré-bufferé [(type,ts,payload,arrival_wall_ms)]
        self.video_arrivals = []        # [(in_ts, arrival_wall_ms)] récents, corrélation frame-accurate
        self.audio_arrivals = []        # idem audio : offset par essence
        self.audio_target_ts = None     # cible egress audio (skew A/V moteur)
        self.buffer_idr_ts = None
        self.buffer_bytes = 0
        self.standby_ready = False
        self.superseded = False

STANDBY_BUFFER_MAX_MS = 10000
STANDBY_BUFFER_MAX_BYTES = 32 * 1024 * 1024

class Theseus:
    def __init__(self, platform_host, platform_port, platform_app,
                 key_provider, strict_contract=False,
                 platform_tls=False, tls_ca=None, tls_server_name=None,
                 filler_video_ms=200, watchdog_ms=400, ingest_id=None):
        self.platform = (platform_host, platform_port, platform_app)
        self.key_provider = key_provider
        self.strict_contract = strict_contract
        self.platform_tls = platform_tls
        self.tls_ca = tls_ca
        self.tls_server_name = tls_server_name
        self.filler_video_ms = filler_video_ms
        self.watchdog_ms = watchdog_ms
        self.ingest_id = ingest_id      # identifiant d'ingest local attendu
        self.egress = None
        self.egress_stream_id = 1
        self.lock = threading.RLock()
        self.contract = None            # (avc_seq, aac_seq, hash)
        self.active = None              # Generation committée
        self.standby = None             # Generation chaude pré-bufferée
        self.last_egress_ts = -1
        self.last_video_egress_ts = -1
        self.last_audio_egress_ts = -1
        self.last_idr_payload = None
        self.metadata_sent = False
        self.filler_active = False
        self.filler_video_frames = 0
        self.filler_audio_frames = 0
        self.audio_hole_filler_frames = 0
        self.audio_hole_events = 0
        self._audio_hole_open = False
        self.handoffs = []
        self.failovers = []
        self.active_video_ref = []      # [(egress_ts, arrival_wall_ms)] génération active
        self.active_audio_ref = []      # idem audio
        self.egress_connections = 0
        self.stop_flag = threading.Event()
        self._ingest_slots = threading.Semaphore(8)

    # -- egress : une seule publication, clé demandée à ZabAuth -----------
    def connect_egress(self):
        host, port, app = self.platform
        key = self.key_provider.fetch_stream_key()   # mémoire seule
        tls_info = {}
        try:
            sock = socket.create_connection((host, port), timeout=10)
            if self.platform_tls:
                # RTMPS : vérification de certificat obligatoire, jamais
                # désactivable par option (certificat invalide = refus).
                ctx = ssl.create_default_context(cafile=self.tls_ca)
                ctx.check_hostname = True
                ctx.verify_mode = ssl.CERT_REQUIRED
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                sock = ctx.wrap_socket(
                    sock, server_hostname=self.tls_server_name or host)
                tls_info = {"tls_version": sock.version(),
                            "tls_cipher": sock.cipher()[0] if sock.cipher() else None}
            conn = RTMPConn(sock)
            conn.handshake_client()
            sock.settimeout(None)
            conn.send_message(1, 0, struct.pack(">I", conn.out_chunk_size), csid=2)
            conn.send_command("connect", 1, {
                "app": app, "tcUrl": f"{'rtmps' if self.platform_tls else 'rtmp'}://{host}:{port}/{app}",
                "flashVer": "FMLE/3.0 (compatible; Theseus)",
                "type": "nonprivate"})
            stream_id = None
            deadline = time.time() + 10
            published = False
            while time.time() < deadline and not published:
                mtype, ts, payload, msid = conn.read_message()
                if mtype == 5:  # window ack size
                    conn.send_message(5, 0, struct.pack(">I", 2500000), csid=2)
                elif mtype == 4:  # user control : ping -> pong
                    if len(payload) >= 6 and struct.unpack(">H", payload[:2])[0] == 6:
                        conn.send_message(4, 0, struct.pack(">H", 7) + payload[2:6], csid=2)
                elif mtype in (20, 17):
                    vals = amf_decode_all(payload)
                    if not vals:
                        continue
                    if vals[0] == "_result" and len(vals) > 1 and vals[1] == 1:
                        conn.send_command("createStream", 2, None)
                    elif vals[0] == "_result" and len(vals) >= 4 and isinstance(vals[3], (int, float)) and stream_id is None:
                        stream_id = int(vals[3])
                        conn.send_command("publish", 0, None, key, "live", msid=stream_id)
                    elif vals[0] == "onStatus" and len(vals) >= 4 and isinstance(vals[3], dict):
                        code = vals[3].get("code", "")
                        if code == "NetStream.Publish.Start":
                            published = True
                        elif "Failed" in code or "BadName" in code:
                            raise RuntimeError(f"publication refusée par la plateforme : {code}")
            if not published:
                raise RuntimeError("publication aval : pas de NetStream.Publish.Start")
        finally:
            key = None  # ne survit pas à l'établissement de la publication
        self.egress = conn
        self.egress_stream_id = stream_id or 1
        self.egress_connections += 1
        log("egress_published", app=app, egress_connections=self.egress_connections,
            tls=self.platform_tls, **tls_info,
            key_version=getattr(self.key_provider, "last_key_version", None),
            note="stream key ZabAuth, mémoire seule, non loggée")
        threading.Thread(target=self._egress_reader, daemon=True).start()
        threading.Thread(target=self._filler_loop, daemon=True).start()
        threading.Thread(target=self._watchdog_loop, daemon=True).start()

    def _egress_reader(self):
        try:
            while not self.stop_flag.is_set():
                mtype, ts, payload, msid = self.egress.read_message()
                if mtype == 4 and len(payload) >= 6 and \
                        struct.unpack(">H", payload[:2])[0] == 6:
                    self.egress.send_message(4, 0, struct.pack(">H", 7) + payload[2:6], csid=2)
        except Exception as e:
            if not self.stop_flag.is_set():
                log("egress_lost", error=f"{type(e).__name__}: {e}")

    def _send_egress(self, mtype, ts, payload):
        ts = int(ts)
        if mtype == 9:
            ts = max(ts, self.last_video_egress_ts + 1) if self.last_video_egress_ts >= 0 else ts
            self.last_video_egress_ts = ts
        elif mtype == 8:
            ts = max(ts, self.last_audio_egress_ts + 1) if self.last_audio_egress_ts >= 0 else ts
            self.last_audio_egress_ts = ts
        self.last_egress_ts = max(self.last_egress_ts, ts)
        self.egress.send_message(mtype, ts, payload, msid=self.egress_stream_id)
        return ts

    # -- admission / commit sur frontière de GOP ---------------------------
    def _try_commit(self, gen, keyframe_ts):
        avc, aac = gen.avc_seq, gen.aac_seq
        if avc is None or aac is None:
            return False
        h = contract_hash(avc, aac)
        contract_change = False
        if self.contract is None:
            self.contract = (avc, aac, h)
        elif self.contract[2] != h:
            if self.strict_contract:
                gen.rejected = True
                log("generation_rejected", epoch=gen.epoch, reason="contrat média différent",
                    contract=self.contract[2], candidate=h)
                return False
            contract_change = True
            log("contract_change", epoch=gen.epoch, old=self.contract[2], new=h,
                note="sequence headers renvoyés avant IDR")
            self.contract = (avc, aac, h)
        with self.lock:
            first = self.active is None and self.last_egress_ts < 0
            target = 0 if first else self.last_egress_ts + 33
            gen.offset = target - keyframe_ts
            gen.target_ts = target
            gen.audio_target_ts = target
            gen.committed = True
            gen.first_keyframe_in_ts = keyframe_ts
            was_filler = self.filler_active
            self.filler_active = False
            previous = self.active.epoch if self.active else None
            self.active = gen
            if gen.metadata is not None and not self.metadata_sent:
                self._send_egress(18, 0, gen.metadata)
                self.metadata_sent = True
            if first or contract_change:
                self._send_egress(9, target, avc)
                self._send_egress(8, target, aac)
            self.handoffs.append({
                "epoch": gen.epoch, "previous_epoch": previous,
                "egress_target_ts": target, "keyframe_in_ts": keyframe_ts,
                "offset": gen.offset, "contract": h,
                "contract_change": contract_change, "after_filler": was_filler,
                "wall": round(time.time(), 3)})
            log("generation_committed", epoch=gen.epoch, previous_epoch=previous,
                egress_target_ts=target, offset=gen.offset, contract=h,
                contract_change=contract_change, after_filler=was_filler)
        return True

    def handle_media(self, gen, mtype, ts, payload):
        if gen.rejected:
            return
        gen.last_media_wall = time.monotonic()
        if mtype == 9 and not is_avc_sequence_header(payload):
            gen.video_arrivals.append((ts, gen.last_media_wall * 1000.0))
            del gen.video_arrivals[:-60]
        if mtype == 8 and not is_aac_sequence_header(payload):
            gen.last_audio_wall = gen.last_media_wall
            gen.audio_arrivals.append((ts, gen.last_media_wall * 1000.0))
            del gen.audio_arrivals[:-60]
        if mtype == 18:
            gen.metadata = payload
            return
        if mtype == 9 and is_avc_sequence_header(payload):
            gen.avc_seq = payload
            return
        if mtype == 8 and is_aac_sequence_header(payload):
            gen.aac_seq = payload
            return
        with self.lock:
            if self.active is gen:
                self._forward_active(gen, mtype, ts, payload)
            elif self.active is None and self.standby is not gen:
                # Pas d'active (démarrage ou trou sans standby) : commit
                # direct sur premier IDR, comportement historique.
                if not gen.committed:
                    if mtype == 9 and is_video_keyframe_nalu(payload):
                        if not self._try_commit(gen, ts):
                            gen.dropped_pre_commit += 1
                            return
                    else:
                        gen.dropped_pre_commit += 1
                        return
                self._forward_active(gen, mtype, ts, payload)
            else:
                # Hot standby : candidate chaude pendant que l'active vit.
                self._buffer_standby(gen, mtype, ts, payload)

    def _forward_active(self, gen, mtype, ts, payload):
        """Envoie un paquet de la génération active (lock détenu)."""
        if self.filler_active:
            # Reprise après silence (moteur figé puis reparti) : le filler
            # a avancé la timeline, on rebase l'offset pour rester monotone.
            self.filler_active = False
            delta = ((ts - gen.first_keyframe_in_ts + 2**31) % 2**32) - 2**31
            out_ts = gen.target_ts + delta
            if out_ts <= self.last_egress_ts:
                shift = self.last_egress_ts + 33 - out_ts
                gen.target_ts += shift
                if gen.audio_target_ts is not None:
                    gen.audio_target_ts += shift
                log("active_resumed_rebased", epoch=gen.epoch, shift_ms=shift)
        delta = ((ts - gen.first_keyframe_in_ts + 2**31) % 2**32) - 2**31
        gen.delta_min = delta if gen.delta_min is None else min(gen.delta_min, delta)
        gen.delta_max = delta if gen.delta_max is None else max(gen.delta_max, delta)
        base = gen.target_ts if mtype == 9 else (
            gen.audio_target_ts if gen.audio_target_ts is not None
            else gen.target_ts)
        out_ts = base + delta
        if mtype == 9:
            if out_ts < self.last_video_egress_ts - 1000:
                gen.dropped_stale += 1
                return
            sent_ts = self._send_egress(9, out_ts, payload)
            if gen.last_media_wall is not None:
                self.active_video_ref.append(
                    (sent_ts, gen.last_media_wall * 1000.0))
                del self.active_video_ref[:-60]
            gen.video_frames += 1
            if is_video_keyframe_nalu(payload):
                self.last_idr_payload = payload
        elif mtype == 8:
            if self.last_audio_egress_ts - out_ts > 2000 \
                    and gen.audio_target_ts is not None:
                # Audio actif durablement périmé (alignement initial
                # faux, skew moteur extrême) : rebaser l'offset audio
                # pour resynchroniser au lieu de jeter l'audio pour
                # toujours et de le remplacer par du silence.
                shift = self.last_audio_egress_ts + 21 - out_ts
                gen.audio_target_ts += shift
                out_ts += shift
                log("audio_resynced", epoch=gen.epoch, shift_ms=shift)
            if 66 < out_ts - self.last_audio_egress_ts <= 10000 \
                    and self.last_audio_egress_ts >= 0:
                # Trou PTS audio constaté à l'arrivée (skew moteur,
                # estimation d'alignement imparfaite) : remplir en
                # silence rétroactif avant de forwarder le vrai audio,
                # qui est préservé. Aucun contenu remplacé.
                nxt = self.last_audio_egress_ts + AAC_FRAME_MS
                filled = 0
                while nxt < out_ts - AAC_FRAME_MS / 2:
                    self._send_egress(8, round(nxt), SILENT_AAC_FLV)
                    self.audio_hole_filler_frames += 1
                    filled += 1
                    nxt += AAC_FRAME_MS
                if filled:
                    self.audio_hole_events += 1
                    log("audio_gap_filled_on_arrival", epoch=gen.epoch,
                        filled_ms=filled * round(AAC_FRAME_MS),
                        filler_frames=filled)
            if out_ts <= self.last_audio_egress_ts:
                # Déjà couvert (filler silence pendant un trou audio, ou
                # doublon) : jeter plutôt que compresser en clamp +1 ms.
                gen.dropped_stale += 1
                return
            sent_ts = self._send_egress(8, out_ts, payload)
            if gen.last_media_wall is not None:
                self.active_audio_ref.append(
                    (sent_ts, gen.last_media_wall * 1000.0))
                del self.active_audio_ref[:-60]
            gen.audio_frames += 1

    def _buffer_standby(self, gen, mtype, ts, payload):
        """Pré-buffer du GOP courant de la standby (lock détenu).

        La standby streame en continu ; on ne garde que le GOP courant
        (depuis le dernier IDR, borné en durée et en octets). À la
        bascule, on rejoue depuis l'IDR pré-bufferé : aucun temps
        d'attente de keyframe, continuité audio depuis le même GOP.
        """
        if gen.avc_seq is None or gen.aac_seq is None:
            gen.dropped_pre_commit += 1
            return
        if self.contract is not None and \
                contract_hash(gen.avc_seq, gen.aac_seq) != self.contract[2]:
            if self.strict_contract:
                gen.rejected = True
                log("standby_rejected", epoch=gen.epoch,
                    reason="contrat média différent (strict)")
                return
            log("standby_contract_change_pending", epoch=gen.epoch,
                note="sequence headers renvoyés à la bascule")
        if self.standby is not gen:
            if self.standby is not None:
                self.standby.superseded = True
                log("standby_superseded", epoch=self.standby.epoch,
                    by_epoch=gen.epoch)
            self.standby = gen
            gen.buffer, gen.buffer_idr_ts, gen.buffer_bytes = [], None, 0
            gen.standby_ready = False
            log("standby_registered", epoch=gen.epoch,
                active_epoch=self.active.epoch if self.active else None)
        arrival_ms = (gen.last_media_wall * 1000.0
                      if gen.last_media_wall is not None else None)
        if mtype == 9 and is_video_keyframe_nalu(payload):
            gen.buffer = [(mtype, ts, payload, arrival_ms)]
            gen.buffer_idr_ts = ts
            gen.buffer_bytes = len(payload)
            if not gen.standby_ready:
                gen.standby_ready = True
                log("standby_ready", epoch=gen.epoch,
                    note="GOP pré-bufferé, bascule possible sans attente IDR")
            if self.active is None:
                self.failover("standby_ready_during_gap")
            return
        if gen.buffer_idr_ts is None:
            gen.dropped_pre_commit += 1
            return
        delta = ((ts - gen.buffer_idr_ts + 2**31) % 2**32) - 2**31
        if mtype == 8 and (delta < -1000 or delta > STANDBY_BUFFER_MAX_MS):
            # Audio standby périmé/désynchronisé : jeter le paquet, pas
            # le GOP vidéo pré-bufferé (mesuré 2026-12-11 : un skew A/V
            # moteur détruisait la standby et forçait le filler).
            gen.dropped_stale += 1
            return
        if delta < -1000 or delta > STANDBY_BUFFER_MAX_MS or \
                gen.buffer_bytes + len(payload) > STANDBY_BUFFER_MAX_BYTES:
            # GOP anormalement long/gros : on abandonne ce GOP, la
            # standby redeviendra prête au prochain IDR.
            gen.buffer, gen.buffer_idr_ts, gen.buffer_bytes = [], None, 0
            gen.standby_ready = False
            log("standby_buffer_reset", epoch=gen.epoch, delta_ms=delta)
            return
        gen.buffer.append((mtype, ts, payload, arrival_ms))
        gen.buffer_bytes += len(payload)

    def _aligned_idr_target(self, gen):
        """Egress ts équivalent de l'IDR standby si les deux générations
        portent le même temps média au même instant mural (même source
        Concordia multi-client), sinon None (repli legacy).

        const_active = médiane(egress_ts - arrivée_murale) sur les
        dernières frames vidéo actives ; pour chaque frame vidéo du GOP
        standby, cible_IDR = arrivée + const_active - delta_IDR ;
        médiane sur le GOP. Robuste au jitter d'encodage des deux
        moteurs, sans supposer des payloads identiques."""
        if self.filler_active or not self.active_video_ref:
            return None
        consts = sorted(e - w for e, w in self.active_video_ref)
        const_active = consts[len(consts) // 2]
        estimates = []
        # Historique d'arrivées standby récent (1 s) : le GOP
        # pré-bufferé peut ne contenir qu'une frame si le kill tombe
        # juste après un IDR, mais les arrivées anciennes (rattrapage
        # au démarrage du moteur) polluent la corrélation.
        arrivals = gen.video_arrivals
        if arrivals:
            recent = [(ts, w) for ts, w in arrivals
                      if w >= arrivals[-1][1] - 1000.0]
            if len(recent) >= 3:
                arrivals = recent
        for ts, arrival_ms in arrivals:
            delta = ((ts - gen.buffer_idr_ts + 2**31) % 2**32) - 2**31
            estimates.append(arrival_ms + const_active - delta)
        if len(estimates) < 3:
            return None
        estimates.sort()
        return estimates[len(estimates) // 2]

    def _aligned_audio_target(self, gen, video_target):
        """Cible egress audio alignée par corrélation des arrivées
        audio standby. Un moteur peut timestamp son audio avec des
        secondes de skew vs sa vidéo à la jonction (mesuré 2,6 s) :
        aligner l'audio par sa propre corrélation restaure la synchro
        A/V aval au lieu de jeter des secondes d'audio comme périmé.
        None si corrélation invalide (repli : cible vidéo)."""
        if self.filler_active or not self.active_audio_ref \
                or len(gen.audio_arrivals) < 3:
            return None
        consts = sorted(e - w for e, w in self.active_audio_ref)
        const_active = consts[len(consts) // 2]
        arrivals = gen.audio_arrivals
        recent = [(ts, w) for ts, w in arrivals
                  if w >= arrivals[-1][1] - 2000.0]
        if len(recent) >= 3:
            arrivals = recent
        estimates = []
        for ts, arrival_ms in arrivals:
            delta = ((ts - gen.buffer_idr_ts + 2**31) % 2**32) - 2**31
            estimates.append(arrival_ms + const_active - delta)
        estimates.sort()
        target = estimates[len(estimates) // 2]
        # Skew A/V moteur mesuré jusqu'à 3,5 s : borne sur l'écart à la
        # cible vidéo, pas sur la timeline audio aval.
        if abs(target - video_target) > STANDBY_BUFFER_MAX_MS:
            return None
        return int(round(target))

    def failover(self, reason, previous_epoch=None):
        """Bascule automatique vers la standby pré-bufferée. Lock détenu
        ou acquis ici (RLock). Retourne True si bascule effectuée.

        Frame-accurate quand la corrélation murale est valide : le GOP
        standby est aligné sur la timeline aval (target = ts équivalent
        de son IDR), l'audio déjà entendu est jeté, la vidéo est
        rejouée depuis l'IDR (chaîne de référence) avec PTS clampés
        monotones par _send_egress. Sinon repli legacy : replay du GOP
        à last_egress+33 (continuité PTS, mais latence +âge du GOP)."""
        with self.lock:
            gen = self.standby
            if gen is None or not gen.standby_ready or not gen.buffer:
                return False
            previous = self.active.epoch if self.active else previous_epoch
            if self.active is not None:
                self.active.superseded = True
            last_video, last_audio = self.last_video_egress_ts, self.last_audio_egress_ts
            legacy_target = self.last_egress_ts + 33 if self.last_egress_ts >= 0 else 0
            aligned = self._aligned_idr_target(gen) \
                if self.last_egress_ts >= 0 else None
            aligned_raw = int(round(aligned)) if aligned is not None else None
            if aligned is not None and \
                    self.last_egress_ts - STANDBY_BUFFER_MAX_MS <= aligned \
                    <= legacy_target + 2000:
                if aligned <= legacy_target:
                    target = int(round(aligned))
                    alignment = "frame-accurate"
                else:
                    # Standby en avance média sur l'active (latence
                    # moteur plus faible, IDR récent) : aligner
                    # exactement créerait un saut PTS en avant.
                    # Clamp sur la cible legacy pour la vidéo, l'audio
                    # reste aligné par sa propre corrélation.
                    target = legacy_target
                    alignment = "frame-accurate-clamped"
            else:
                # Corrélation absente ou standby absurdement en retard
                # (source non alignée) : repli legacy explicite.
                target = legacy_target
                alignment = "legacy-replay"
            gen.committed = True
            gen.first_keyframe_in_ts = gen.buffer_idr_ts
            gen.target_ts = target
            audio_target = self._aligned_audio_target(gen, target) \
                if alignment.startswith("frame-accurate") else None
            gen.audio_target_ts = audio_target if audio_target is not None \
                else target
            gen.offset = target - gen.buffer_idr_ts
            contract_change = False
            h = contract_hash(gen.avc_seq, gen.aac_seq)
            if self.contract is None or self.contract[2] != h:
                contract_change = self.contract is not None
                self.contract = (gen.avc_seq, gen.aac_seq, h)
                self._send_egress(9, max(target, legacy_target), gen.avc_seq)
                self._send_egress(8, max(target, legacy_target), gen.aac_seq)
            self.active = gen
            self.standby = None
            self.filler_active = False
            replayed = 0
            dropped_audio = 0
            clamped_video = 0
            first_video_ts = first_audio_ts = None
            for mtype, ts, payload, _arrival_ms in gen.buffer:
                delta = ((ts - gen.buffer_idr_ts + 2**31) % 2**32) - 2**31
                if delta < 0 and not (mtype == 8
                                      and alignment.startswith(
                                          "frame-accurate")):
                    continue  # audio antérieur à l'IDR : silence < 1 trame
                if alignment.startswith("frame-accurate") and mtype == 8 \
                        and gen.audio_target_ts + delta <= last_audio:
                    # Audio déjà entendu via l'active : le jeter est ce
                    # qui ramène le gap audio à <= 1 trame AAC.
                    dropped_audio += 1
                    continue
                if mtype == 9 and target + delta <= self.last_video_egress_ts:
                    clamped_video += 1
                base = target if mtype == 9 else gen.audio_target_ts
                sent_ts = self._send_egress(mtype, base + delta, payload)
                if mtype == 9 and first_video_ts is None:
                    first_video_ts = sent_ts
                if mtype == 8 and first_audio_ts is None:
                    first_audio_ts = sent_ts
                replayed += 1
                if mtype == 9:
                    gen.video_frames += 1
                    if is_video_keyframe_nalu(payload):
                        self.last_idr_payload = payload
                else:
                    gen.audio_frames += 1
            gen.buffer, gen.buffer_bytes = [], 0
            record = {
                "epoch": gen.epoch, "previous_epoch": previous,
                "reason": reason, "egress_target_ts": target,
                "alignment": alignment,
                "aligned_raw_target_ts": aligned_raw,
                "audio_target_ts": gen.audio_target_ts,
                "audio_shift_ms": gen.audio_target_ts - target,
                "legacy_target_ts": legacy_target,
                "timeline_shift_ms": target - legacy_target,
                "video_gap_ms": (first_video_ts - last_video
                                 if first_video_ts is not None and last_video >= 0 else None),
                "audio_gap_ms": (first_audio_ts - last_audio
                                 if first_audio_ts is not None and last_audio >= 0 else None),
                "replayed_packets": replayed,
                "dropped_audio_replay": dropped_audio,
                "clamped_video_replay": clamped_video,
                "contract_change": contract_change,
                "wall": round(time.time(), 3)}
            self.failovers.append(record)
            self.handoffs.append({**record, "after_filler": False})
            log("failover", **record)
            return True

    def _start_filler_locked(self, reason):
        if self.last_idr_payload is None or self.stop_flag.is_set():
            return False
        self.filler_active = True
        self._filler_base_wall = time.monotonic()
        self._filler_base_ts = self.last_egress_ts
        self._filler_next_audio = self.last_audio_egress_ts + AAC_FRAME_MS
        self._filler_next_video = self.last_video_egress_ts + self.filler_video_ms
        log("filler_started", reason=reason,
            filler_video_ms=self.filler_video_ms,
            last_egress_ts=self.last_egress_ts)
        return True

    def _watchdog_loop(self):
        """Détection moteur figé (pas d'EOF, plus de média) : bascule
        standby si prête, sinon filler. Couvre le hang, pas que le crash."""
        while not self.stop_flag.is_set():
            time.sleep(0.02)
            with self.lock:
                gen = self.active
                if gen is None or gen.last_media_wall is None:
                    continue
                silence_ms = (time.monotonic() - gen.last_media_wall) * 1000
                if silence_ms < self.watchdog_ms:
                    continue
                if self.standby is not None and self.standby.standby_ready:
                    log("watchdog_silence", epoch=gen.epoch,
                        silence_ms=round(silence_ms))
                    self.failover("watchdog_silence")
                elif not self.filler_active:
                    log("watchdog_silence", epoch=gen.epoch,
                        silence_ms=round(silence_ms), standby_ready=False)
                    self._start_filler_locked("watchdog_silence")

    def generation_disconnected(self, gen):
        with self.lock:
            was_active = self.active is gen
            was_standby = self.standby is gen
            if was_standby:
                self.standby = None
                log("standby_disconnected", epoch=gen.epoch)
            if was_active:
                self.active = None
                # Bascule immédiate si standby chaude, sinon filler.
                if not self.failover("active_disconnected", previous_epoch=gen.epoch):
                    self._start_filler_locked("active_disconnected")
            log("generation_disconnected", epoch=gen.epoch, was_active=was_active,
                was_standby=was_standby,
                video_frames=gen.video_frames, audio_frames=gen.audio_frames,
                dropped_pre_commit=gen.dropped_pre_commit,
                dropped_stale=gen.dropped_stale,
                delta_min=gen.delta_min, delta_max=gen.delta_max,
                filler_started=self.filler_active,
                last_egress_ts=self.last_egress_ts)

    def _filler_loop(self):
        while not self.stop_flag.is_set():
            time.sleep(0.005)
            with self.lock:
                if self.egress is None:
                    continue
                if not self.filler_active:
                    self._audio_hole_filler_locked()
                    continue
                now_ts = self._filler_base_ts + (time.monotonic() - self._filler_base_wall) * 1000
                try:
                    while self._filler_next_audio <= now_ts:
                        self._send_egress(8, round(self._filler_next_audio), SILENT_AAC_FLV)
                        self.filler_audio_frames += 1
                        self._filler_next_audio += AAC_FRAME_MS
                    if self._filler_next_video <= now_ts and self.last_idr_payload:
                        self._send_egress(9, round(self._filler_next_video),
                                          self.last_idr_payload)
                        self.filler_video_frames += 1
                        self._filler_next_video += self.filler_video_ms
                except Exception as e:
                    log("filler_error", error=f"{type(e).__name__}: {e}")
                    self.filler_active = False

    def _audio_hole_filler_locked(self):
        """Trou audio en régime établi : la vidéo active continue mais
        l'audio décroche (skew moteur, source qui hoquette). Injecter du
        silence AAC à cadence normale jusqu'à la timeline vidéo, pour
        que le gap audio aval reste ~1 trame au lieu d'un trou de
        secondes. L'audio actif qui reprend en retard est jeté comme
        périmé (voir _forward_active). Lock détenu."""
        gen = self.active
        if gen is None or gen.last_audio_wall is None:
            return
        if self.last_audio_egress_ts < 0 or self.last_video_egress_ts < 0:
            return
        silence_ms = (time.monotonic() - gen.last_audio_wall) * 1000
        behind_ms = self.last_video_egress_ts - self.last_audio_egress_ts
        # Seuil 2 s : l'audio moteur arrive en rafales et son PTS
        # retarde structurellement sur la vidéo (~1,2 s mesuré) ;
        # injecter du silence jusqu'à la timeline vidéo pousse
        # last_audio devant le vrai audio, qui est ensuite jeté comme
        # périmé en boucle (mesuré : 604 s de silence sur un soak de
        # 615 s, gaps PTS parfaits mais contenu détruit). Le trou PTS
        # est comblé rétroactivement à l'arrivée du vrai audio ; ce
        # filler-ci ne sert que si l'audio est vraiment mort.
        if silence_ms < 2000 or behind_ms < 250:
            if self._audio_hole_open and silence_ms < 2000:
                self._audio_hole_open = False
                log("audio_hole_closed", epoch=gen.epoch,
                    filler_frames=self.audio_hole_filler_frames)
            return
        if not self._audio_hole_open:
            self._audio_hole_open = True
            self.audio_hole_events += 1
            log("audio_hole_filler_started", epoch=gen.epoch,
                silence_ms=round(silence_ms), behind_ms=behind_ms)
        try:
            # Borne : n'avancer le PTS audio que du silence mural écoulé.
            # Un behind énorme vient d'un skew d'offset, pas d'une mort
            # audio de cette durée ; remplir jusqu'à la vidéo injectait
            # des dizaines de secondes de silence en rafale (mesuré).
            limit = min(self.last_video_egress_ts - 50,
                        self.last_audio_egress_ts + silence_ms)
            nxt = self.last_audio_egress_ts + AAC_FRAME_MS
            while nxt <= limit:
                self._send_egress(8, round(nxt), SILENT_AAC_FLV)
                self.audio_hole_filler_frames += 1
                nxt += AAC_FRAME_MS
        except Exception as e:
            log("audio_hole_filler_error", error=f"{type(e).__name__}: {e}")

    # -- ingest : serveur RTMP local pour le moteur ------------------------
    def _handle_engine_slot(self, sock, addr):
        try:
            self._handle_engine(sock, addr)
        finally:
            self._ingest_slots.release()

    def serve_ingest(self, host, port):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((host, port))
        srv.listen(4)
        srv.settimeout(0.5)
        log("ingest_listening", host=host, port=port)
        while not self.stop_flag.is_set():
            try:
                client, addr = srv.accept()
            except socket.timeout:
                continue
            # Bound pre-auth connections: handshake flood must not
            # accumulate unbounded threads (engines are 2 by design).
            if not self._ingest_slots.acquire(blocking=False):
                log("engine_refused", reason="too many ingest connections")
                client.close()
                continue
            threading.Thread(target=self._handle_engine_slot,
                             args=(client, addr), daemon=True).start()

    def _handle_engine(self, sock, addr):
        gen = Generation()
        # Handshake/command phase is time-bounded (slowloris); the
        # timeout is lifted once publish is accepted (media is
        # continuous, watchdog handles stalls).
        sock.settimeout(15)
        conn = RTMPConn(sock)
        try:
            conn.handshake_server()
            conn.send_message(1, 0, struct.pack(">I", conn.out_chunk_size), csid=2)
            conn.send_message(5, 0, struct.pack(">I", 2500000), csid=2)
            conn.send_message(6, 0, struct.pack(">I", 2500000) + b"\x02", csid=2)
            log("engine_connected", epoch=gen.epoch, addr=f"{addr[0]}:{addr[1]}")
            while not self.stop_flag.is_set():
                mtype, ts, payload, msid = conn.read_message()
                if mtype in (8, 9, 18):
                    self.handle_media(gen, mtype, ts, payload)
                elif mtype == 4:
                    if len(payload) >= 6 and struct.unpack(">H", payload[:2])[0] == 6:
                        conn.send_message(4, 0, struct.pack(">H", 7) + payload[2:6], csid=2)
                elif mtype in (20, 17):
                    vals = amf_decode_all(payload)
                    if not vals:
                        continue
                    name, txn = vals[0], vals[1] if len(vals) > 1 else 0
                    if name == "connect":
                        conn.send_command("_result", txn,
                            {"fmsVer": "FMS/3,5,7,7009", "capabilities": 31.0},
                            {"level": "status", "code": "NetConnection.Connect.Success",
                             "description": "Connection succeeded.",
                             "objectEncoding": 0.0})
                    elif name == "createStream":
                        conn.send_command("_result", txn, None, 1.0)
                    elif name in ("releaseStream", "FCPublish"):
                        conn.send_command("_result", txn, None, None)
                    elif name == "publish":
                        # Identifiant d'ingest local : jamais la stream key
                        # plateforme (propriété ZabAuth). Comparaison en
                        # temps constant, valeur jamais loggée.
                        presented = vals[3] if len(vals) > 3 else None
                        if self.ingest_id is not None and not (
                                isinstance(presented, str) and
                                hmac.compare_digest(presented, self.ingest_id)):
                            log("engine_publish_rejected", epoch=gen.epoch,
                                reason="identifiant ingest invalide")
                            conn.send_command("onStatus", 0, None,
                                {"level": "error",
                                 "code": "NetStream.Publish.BadName",
                                 "description": "Invalid ingest id."}, msid=1)
                            break
                        sock.settimeout(None)
                        log("engine_publish", epoch=gen.epoch,
                            ingest_id_present=bool(presented),
                            ingest_id_checked=self.ingest_id is not None)
                        conn.send_command("onStatus", 0, None,
                            {"level": "status", "code": "NetStream.Publish.Start",
                             "description": "Start publishing.", "details": "",
                             "clientid": 1.0}, msid=1)
                    elif name in ("deleteStream", "closeStream", "FCUnpublish"):
                        log("engine_unpublish", epoch=gen.epoch, command=name)
                        break
        except Exception as e:
            log("engine_connection_closed", epoch=gen.epoch,
                error=f"{type(e).__name__}: {e}")
        finally:
            self.generation_disconnected(gen)
            try:
                sock.close()
            except OSError:
                pass

    def stats(self):
        return {
            "egress_connections": self.egress_connections,
            "handoffs": self.handoffs,
            "failovers": self.failovers,
            "active_epoch": self.active.epoch if self.active else None,
            "standby_epoch": self.standby.epoch if self.standby else None,
            "filler_video_frames": self.filler_video_frames,
            "filler_audio_frames": self.filler_audio_frames,
            "audio_hole_filler_frames": self.audio_hole_filler_frames,
            "audio_hole_events": self.audio_hole_events,
            "last_egress_ts": self.last_egress_ts,
            "contract": self.contract[2] if self.contract else None,
        }

def disable_core_dumps():
    """La stream key vit en mémoire : pas de core dump qui la figerait sur
    disque. POSIX uniquement, gardé (Windows : no-op documenté, WER à
    désactiver côté déploiement)."""
    if sys.platform == "win32":
        return "win32: no-op (désactiver Windows Error Reporting au déploiement)"
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        return "RLIMIT_CORE=0"
    except Exception as e:
        return f"échec {type(e).__name__}"

def main():
    ap = argparse.ArgumentParser(description="Theseus — egress RTMP(S) persistant, hot standby")
    ap.add_argument("--ingest-host", default="127.0.0.1")
    ap.add_argument("--ingest-port", type=int, default=1935)
    ap.add_argument("--platform-host", default="127.0.0.1")
    ap.add_argument("--platform-port", type=int, default=1936)
    ap.add_argument("--platform-app", default="live")
    ap.add_argument("--platform-tls", action="store_true",
                    help="RTMPS : TLS + vérification de certificat obligatoire")
    ap.add_argument("--platform-ca", default=None,
                    help="CA bundle PEM pour vérifier le certificat plateforme")
    ap.add_argument("--platform-server-name", default=None,
                    help="nom vérifié dans le certificat (défaut : platform-host)")
    ap.add_argument("--destination", default="plateforme-locale",
                    help="identifiant de destination demandé à ZabAuth")
    ap.add_argument("--zabauth-url", default=os.environ.get("ZABAUTH_URL", "http://127.0.0.1:8899"))
    ap.add_argument("--zabauth-path", default="/api/v1/stream-key")
    ap.add_argument("--strict-contract", action="store_true")
    ap.add_argument("--filler-video-ms", type=int, default=200)
    ap.add_argument("--watchdog-ms", type=int, default=400,
                    help="silence moteur avant bascule/filler (moteur figé)")
    args = ap.parse_args()
    loopback = args.ingest_host in ("127.0.0.1", "localhost", "::1")
    ingest_id = os.environ.get("THESEUS_INGEST_ID")
    if not loopback and not ingest_id:
        print("ingest non-loopback sans THESEUS_INGEST_ID : refusé "
              "(surface réseau, revue sécurité)", file=sys.stderr)
        return 2
    token = os.environ.get("THESEUS_ZABAUTH_TOKEN")
    if not token:
        print("THESEUS_ZABAUTH_TOKEN manquant (credential Theseus→ZabAuth)", file=sys.stderr)
        return 2
    log("theseus_start", core_dumps=disable_core_dumps(),
        ingest_loopback=loopback, ingest_id_checked=ingest_id is not None,
        platform_tls=args.platform_tls, watchdog_ms=args.watchdog_ms,
        filler_video_ms=args.filler_video_ms)
    provider = ZabAuthKeyProvider(args.zabauth_url, token, args.destination,
                                  path=args.zabauth_path)
    theseus = Theseus(args.platform_host, args.platform_port, args.platform_app,
                      provider, strict_contract=args.strict_contract,
                      platform_tls=args.platform_tls, tls_ca=args.platform_ca,
                      tls_server_name=args.platform_server_name,
                      filler_video_ms=args.filler_video_ms,
                      watchdog_ms=args.watchdog_ms, ingest_id=ingest_id)
    theseus.connect_egress()
    try:
        theseus.serve_ingest(args.ingest_host, args.ingest_port)
    except KeyboardInterrupt:
        pass
    finally:
        theseus.stop_flag.set()
        log("theseus_stats", **theseus.stats())
        if theseus.egress:
            try:
                theseus.egress.sock.close()
            except OSError:
                pass
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
