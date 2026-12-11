#!/usr/bin/env python3
"""Mock local ZabAuth (VM uniquement, documenté comme tel).

ZabAuth réel est inaccessible depuis cette VM. Ce mock reproduit le contrat
dont Theseus dépend : demande authentifiée (Bearer) -> stream key de la
destination, rotation côté ZabAuth (POST /v1/rotate, authentifié, change la
clé sans que Theseus la persiste). La clé mock est générée en mémoire au
démarrage, jamais écrite sur disque, jamais loggée. Aucune clé réelle.
"""
import json, os, secrets, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

TOKEN = os.environ.get("ZABAUTH_MOCK_TOKEN", "")
KEYS = {}          # destination -> stream key (mémoire du mock seulement)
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
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/v1/stream-key":
            dest = parse_qs(u.query).get("destination", [""])[0]
            ok = self._auth_ok()
            REQUESTS.append((dest, ok))
            print(json.dumps({"event": "stream_key_request", "destination": dest,
                              "authorized": ok}), flush=True)
            if not ok:
                return self._json(401, {"error": "unauthorized"})
            if dest not in KEYS:
                KEYS[dest] = "mock-" + secrets.token_hex(16)
            return self._json(200, {"destination": dest, "stream_key": KEYS[dest],
                                    "owner": "ZabAuth (mock local)"})
        if u.path == "/v1/requests":
            return self._json(200, {"requests": REQUESTS})
        return self._json(404, {"error": "not found"})
    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/v1/rotate":
            if not self._auth_ok():
                return self._json(401, {"error": "unauthorized"})
            dest = parse_qs(u.query).get("destination", [""])[0]
            KEYS[dest] = "mock-" + secrets.token_hex(16)
            print(json.dumps({"event": "stream_key_rotated", "destination": dest}),
                  flush=True)
            return self._json(200, {"rotated": dest})
        return self._json(404, {"error": "not found"})

if __name__ == "__main__":
    if not TOKEN:
        print("ZABAUTH_MOCK_TOKEN manquant", file=sys.stderr)
        raise SystemExit(2)
    port = int(os.environ.get("ZABAUTH_MOCK_PORT", "8899"))
    print(json.dumps({"event": "zabauth_mock_listening", "port": port}), flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
