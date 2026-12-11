#!/usr/bin/env python3
"""Theseus MVP — cellule d'egress RTMP qui survit au remplacement du moteur.

Architecture (docs/trinity/theseus.md, proposition du 11 août 2026) :
  Pulsar génération N   ─┐
  Pulsar génération N+1 ─┼─► Theseus ── une seule publication RTMP ──► plateforme
  filler (freeze+silence)┘

Décision Mathias (2026-12-11) : la stream key appartient à ZabAuth.
Theseus la récupère par demande authentifiée au moment de publier, la garde
en mémoire uniquement, ne la logge jamais, ne la persiste jamais. Le moteur
(Pulsar) ne la reçoit jamais : il publie en local vers Theseus avec un
identifiant d'ingest local sans valeur hors de la machine. La rotation
reste côté ZabAuth ; Theseus re-demande la clé à chaque (re)publication.

MVP, périmètre strict :
- ingest RTMP local (H.264/AAC uniquement), une génération active à la fois ;
- admission d'une génération candidate sur frontière de GOP : sequence
  headers AVC/AAC comparés au contrat de la première génération, commit au
  premier IDR (keyframe NALU) ;
- timeline aval monotone : timestamps transposés par offset par génération ;
- pendant le trou (moteur mort) : filler = freeze de la dernière keyframe
  (IDR répété à 2 fps) + silence AAC à cadence normale (1024/48000 s) ;
- aucune reconnexion aval pendant un remplacement moteur.

Hors périmètre : RTMPS/TLS réel (la plateforme est un récepteur RTMP local
dans les preuves), changement de codec/résolution/framerate à chaud,
redondance de Theseus lui-même, dashboard, relay générique.

Stdlib uniquement. Aucun flux externe dans les tests : 127.0.0.1 seulement.
"""
import argparse, hashlib, json, os, socket, struct, sys, threading, time
import urllib.request, urllib.error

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

def _amf_decode(data, off):
    t = data[off]; off += 1
    if t == 0x00:
        return struct.unpack(">d", data[off:off+8])[0], off + 8
    if t == 0x01:
        return data[off] != 0, off + 1
    if t == 0x02:
        n = struct.unpack(">H", data[off:off+2])[0]
        return data[off+2:off+2+n].decode(errors="replace"), off + 2 + n
    if t in (0x03, 0x08):
        if t == 0x08:
            off += 4  # ecma array count (indicative)
        obj = {}
        while True:
            n = struct.unpack(">H", data[off:off+2])[0]; off += 2
            if n == 0:
                off += 1  # end marker 0x09
                break
            key = data[off:off+n].decode(errors="replace"); off += n
            obj[key], off = _amf_decode(data, off)
        return obj, off
    if t in (0x05, 0x06):
        return None, off
    if t == 0x0a:
        n = struct.unpack(">I", data[off:off+4])[0]; off += 4
        arr = []
        for _ in range(n):
            v, off = _amf_decode(data, off)
            arr.append(v)
        return arr, off
    if t == 0x0c:
        n = struct.unpack(">I", data[off:off+4])[0]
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

    La clé n'existe qu'en mémoire, le temps de la publication. Jamais
    loggée, jamais persistée. Rotation côté ZabAuth : re-demande à chaque
    (re)publication. En VM, ZabAuth est un mock local (voir zabauth_mock.py)
    documenté comme tel ; l'interface est la même.
    """
    def __init__(self, base_url, auth_token, destination):
        self.base_url = base_url.rstrip("/")
        self.auth_token = auth_token      # credential Theseus→ZabAuth, pas la stream key
        self.destination = destination

    def fetch_stream_key(self):
        req = urllib.request.Request(
            f"{self.base_url}/v1/stream-key?destination={self.destination}",
            headers={"Authorization": f"Bearer {self.auth_token}",
                     "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"ZabAuth refuse la demande de clé : HTTP {e.code}") from None
        key = body.get("stream_key")
        if not key:
            raise RuntimeError("ZabAuth : réponse sans stream_key")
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

class Theseus:
    def __init__(self, platform_host, platform_port, platform_app,
                 key_provider, strict_contract=False):
        self.platform = (platform_host, platform_port, platform_app)
        self.key_provider = key_provider
        self.strict_contract = strict_contract
        self.egress = None
        self.egress_stream_id = 1
        self.lock = threading.Lock()
        self.contract = None            # (avc_seq, aac_seq, hash)
        self.active = None              # Generation committée
        self.last_egress_ts = -1
        self.last_video_egress_ts = -1
        self.last_audio_egress_ts = -1
        self.last_idr_payload = None
        self.metadata_sent = False
        self.filler_active = False
        self.filler_video_frames = 0
        self.filler_audio_frames = 0
        self.handoffs = []
        self.egress_connections = 0
        self.stop_flag = threading.Event()

    # -- egress : une seule publication, clé demandée à ZabAuth -----------
    def connect_egress(self):
        host, port, app = self.platform
        key = self.key_provider.fetch_stream_key()   # mémoire seule
        try:
            sock = socket.create_connection((host, port), timeout=10)
            conn = RTMPConn(sock)
            conn.handshake_client()
            sock.settimeout(None)
            conn.send_message(1, 0, struct.pack(">I", conn.out_chunk_size), csid=2)
            conn.send_command("connect", 1, {
                "app": app, "tcUrl": f"rtmp://{host}:{port}/{app}",
                "flashVer": "FMLE/3.0 (compatible; Theseus-MVP)",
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
            note="stream key ZabAuth, mémoire seule, non loggée")
        threading.Thread(target=self._egress_reader, daemon=True).start()
        threading.Thread(target=self._filler_loop, daemon=True).start()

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
        if mtype == 18:
            gen.metadata = payload
            return
        if mtype == 9 and is_avc_sequence_header(payload):
            gen.avc_seq = payload
            return
        if mtype == 8 and is_aac_sequence_header(payload):
            gen.aac_seq = payload
            return
        if not gen.committed:
            if mtype == 9 and is_video_keyframe_nalu(payload):
                if not self._try_commit(gen, ts):
                    gen.dropped_pre_commit += 1
                    return
            else:
                gen.dropped_pre_commit += 1
                return
        if self.active is not gen:
            return  # génération supplantée : ses paquets ne passent plus
        with self.lock:
            if self.active is not gen:
                return
            # Timestamps moteur modulo 2^32 (l'audio OBS peut arriver wrappé
            # négatif) : déplier en delta signé relatif à la keyframe de commit.
            delta = ((ts - gen.first_keyframe_in_ts + 2**31) % 2**32) - 2**31
            gen.delta_min = delta if gen.delta_min is None else min(gen.delta_min, delta)
            gen.delta_max = delta if gen.delta_max is None else max(gen.delta_max, delta)
            out_ts = gen.target_ts + delta
            if mtype == 9:
                if out_ts < self.last_video_egress_ts - 1000:
                    gen.dropped_stale += 1
                    return  # paquet périmé ; sinon clamp monotone dans _send_egress
                sent = self._send_egress(9, out_ts, payload)
                gen.video_frames += 1
                if is_video_keyframe_nalu(payload):
                    self.last_idr_payload = payload
            elif mtype == 8:
                if out_ts < self.last_audio_egress_ts - 1000:
                    gen.dropped_stale += 1
                    return
                self._send_egress(8, out_ts, payload)
                gen.audio_frames += 1

    def generation_disconnected(self, gen):
        with self.lock:
            was_active = self.active is gen
            if was_active:
                self.active = None
                if self.last_idr_payload is not None and not self.stop_flag.is_set():
                    self.filler_active = True
                    self._filler_base_wall = time.monotonic()
                    self._filler_base_ts = self.last_egress_ts
                    self._filler_next_audio = self.last_audio_egress_ts + AAC_FRAME_MS
                    self._filler_next_video = self.last_video_egress_ts + 500
            log("generation_disconnected", epoch=gen.epoch, was_active=was_active,
                video_frames=gen.video_frames, audio_frames=gen.audio_frames,
                dropped_pre_commit=gen.dropped_pre_commit, dropped_stale=gen.dropped_stale, delta_min=gen.delta_min, delta_max=gen.delta_max,
                filler_started=self.filler_active,
                last_egress_ts=self.last_egress_ts)

    # -- filler : freeze dernière keyframe + silence AAC -------------------
    def _filler_loop(self):
        while not self.stop_flag.is_set():
            time.sleep(0.005)
            with self.lock:
                if not self.filler_active or self.egress is None:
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
                        self._filler_next_video += 500
                except Exception as e:
                    log("filler_error", error=f"{type(e).__name__}: {e}")
                    self.filler_active = False

    # -- ingest : serveur RTMP local pour le moteur ------------------------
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
            threading.Thread(target=self._handle_engine, args=(client, addr),
                             daemon=True).start()

    def _handle_engine(self, sock, addr):
        gen = Generation()
        sock.settimeout(None)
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
                        # Identifiant d'ingest local, sans valeur : jamais la
                        # stream key plateforme (propriété ZabAuth).
                        log("engine_publish", epoch=gen.epoch,
                            ingest_id_present=bool(len(vals) > 3 and vals[3]))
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
            "filler_video_frames": self.filler_video_frames,
            "filler_audio_frames": self.filler_audio_frames,
            "last_egress_ts": self.last_egress_ts,
            "contract": self.contract[2] if self.contract else None,
        }

def main():
    ap = argparse.ArgumentParser(description="Theseus MVP — egress RTMP persistant")
    ap.add_argument("--ingest-host", default="127.0.0.1")
    ap.add_argument("--ingest-port", type=int, default=1935)
    ap.add_argument("--platform-host", default="127.0.0.1")
    ap.add_argument("--platform-port", type=int, default=1936)
    ap.add_argument("--platform-app", default="live")
    ap.add_argument("--destination", default="plateforme-locale",
                    help="identifiant de destination demandé à ZabAuth")
    ap.add_argument("--zabauth-url", default=os.environ.get("ZABAUTH_URL", "http://127.0.0.1:8899"))
    ap.add_argument("--strict-contract", action="store_true")
    args = ap.parse_args()
    token = os.environ.get("THESEUS_ZABAUTH_TOKEN")
    if not token:
        print("THESEUS_ZABAUTH_TOKEN manquant (credential Theseus→ZabAuth)", file=sys.stderr)
        return 2
    provider = ZabAuthKeyProvider(args.zabauth_url, token, args.destination)
    theseus = Theseus(args.platform_host, args.platform_port, args.platform_app,
                      provider, strict_contract=args.strict_contract)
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
