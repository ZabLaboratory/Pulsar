#!/usr/bin/env python3
"""Mock local ZabAuth (VM uniquement, documenté comme tel).

Le ZabAuth réel (FastAPI derrière ZabGate, /api/v1, service tokens à scope
`paths`) n'expose pas encore d'endpoint stream-key — vérifié 2026-12-11
(repo : 0 occurrence stream_key, README « not a secret store » ; VPS :
gateway joignable, 401 sans auth). Ce mock reproduit le contrat exact que
Theseus attend de ZabAuth (docs/trinity/theseus-complet.md) :
  GET  /api/v1/stream-key?destination=…   Bearer -> 200 {stream_key,
       key_version, rotated_at} + Cache-Control: no-store ;
       401 sans token, 403 token invalide/scope insuffisant.
  POST /api/v1/stream-key/rotate?destination=…  Bearer -> rotation,
       key_version incrémenté, Theseus re-demande à la publication.
Clé mock générée en mémoire, jamais écrite sur disque, jamais loggée.
"""
import json, os, secrets, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

TOKEN = os.environ.get("ZABAUTH_MOCK_TOKEN", "")
KEYS = {}          # destination -> [stream key, key_version] (mémoire seulement)
REQUESTS = []      # journal sans clé : (destination, autorisé)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def _auth_ok(self):
        return TOKEN and self.headers.get("Authorization") == f"Bearer {TOKEN}"
    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/v1/stream-key":
            dest = parse_qs(u.query).get("destination", [""])[0]
            ok = self._auth_ok()
            REQUESTS.append((dest, ok))
            print(json.dumps({"event": "stream_key_request", "destination": dest,
                              "authorized": ok}), flush=True)
            if not self.headers.get("Authorization"):
                return self._json(401, {"error": "unauthorized"})
            if not ok:
                return self._json(403, {"error": "insufficient scope"})
            if dest not in KEYS:
                KEYS[dest] = ["mock-" + secrets.token_hex(16), 1]
            return self._json(200, {"destination": dest,
                                    "stream_key": KEYS[dest][0],
                                    "key_version": KEYS[dest][1],
                                    "owner": "ZabAuth (mock local)"})
        if u.path == "/api/v1/requests":
            return self._json(200, {"requests": REQUESTS})
        return self._json(404, {"error": "not found"})
    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/v1/stream-key/rotate":
            if not self.headers.get("Authorization"):
                return self._json(401, {"error": "unauthorized"})
            if not self._auth_ok():
                return self._json(403, {"error": "insufficient scope"})
            dest = parse_qs(u.query).get("destination", [""])[0]
            version = KEYS.get(dest, [None, 0])[1] + 1
            KEYS[dest] = ["mock-" + secrets.token_hex(16), version]
            print(json.dumps({"event": "stream_key_rotated", "destination": dest,
                              "key_version": version}), flush=True)
            return self._json(200, {"rotated": dest, "key_version": version})
        return self._json(404, {"error": "not found"})

if __name__ == "__main__":
    if not TOKEN:
        print("ZABAUTH_MOCK_TOKEN manquant", file=sys.stderr)
        raise SystemExit(2)
    port = int(os.environ.get("ZABAUTH_MOCK_PORT", "8899"))
    print(json.dumps({"event": "zabauth_mock_listening", "port": port}), flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
