#!/usr/bin/env python3
"""Fetch a file from GitHub at an arbitrary ref (branch, tag, SHA).

Same credential flow as custom.github-direct gh.py (dynamic_credentials
surrogate, api.github.com only). gh.py `get` has no --ref, so this script
fills the gap: it is what lets us verify anchors at the fork pin
bd73b922 instead of the default branch.

Usage:
  python3 fetch_at_ref.py <owner> <repo> <path> <ref> [--out <file>]
  python3 fetch_at_ref.py --ref-info <owner> <repo> <ref>   # resolve ref -> sha
  python3 fetch_at_ref.py --heads <owner> <repo>            # list branch heads
"""
import argparse
import base64
import json
import sys
import urllib.parse
import urllib.request
import urllib.error

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

API = "https://api.github.com"
ALLOWED = ["api.github.com"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def call(method, path, body=None):
    url = API + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    add_surrogate_to_request(req, "custom.github-direct", allowed_hosts=ALLOWED)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=60) as resp:
            return resp.status, read_json_response(resp)
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode("utf-8", errors="replace"))
        except Exception:
            err = {"message": "HTTP error, body unreadable"}
        return e.code, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("owner")
    ap.add_argument("repo")
    ap.add_argument("path", nargs="?", default=None)
    ap.add_argument("ref", nargs="?", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--ref-info", action="store_true")
    ap.add_argument("--heads", action="store_true")
    ap.add_argument("--create-branch", default=None,
                    help="create branch named VALUE from <ref> (ref = base sha)")
    args = ap.parse_args()

    if args.heads:
        status, out = call("GET", f"/repos/{args.owner}/{args.repo}/git/matching-refs/heads/")
        print(json.dumps({"status": status, "result": out}, ensure_ascii=False))
        return 0 if status == 200 else 1

    if args.create_branch:
        body = {"ref": f"refs/heads/{args.create_branch}", "sha": args.ref}
        status, out = call("POST", f"/repos/{args.owner}/{args.repo}/git/refs", body)
        print(json.dumps({"status": status, "result": out}, ensure_ascii=False))
        return 0 if status in (200, 201) else 1

    if args.ref_info:
        ref = args.ref or args.path
        status, out = call("GET", f"/repos/{args.owner}/{args.repo}/git/refs/heads/{urllib.parse.quote(ref, safe='')}")
        if status != 200:
            status, out = call("GET", f"/repos/{args.owner}/{args.repo}/git/refs/tags/{urllib.parse.quote(ref, safe='')}")
        if status != 200:
            status, out = call("GET", f"/repos/{args.owner}/{args.repo}/commits/{urllib.parse.quote(ref, safe='')}")
        print(json.dumps({"status": status, "result": out}, ensure_ascii=False))
        return 0 if status == 200 else 1

    if not args.path or not args.ref:
        print("path and ref required for fetch", file=sys.stderr)
        return 2
    qref = urllib.parse.quote(args.ref, safe="")
    status, out = call("GET", f"/repos/{args.owner}/{args.repo}/contents/{args.path}?ref={qref}")
    if status != 200:
        print(json.dumps({"status": status, "result": out}, ensure_ascii=False), file=sys.stderr)
        return 1
    if isinstance(out, dict) and out.get("encoding") == "base64":
        raw = base64.b64decode(out["content"])
    else:
        print(json.dumps({"status": status, "result": out}, ensure_ascii=False), file=sys.stderr)
        return 1
    if args.out:
        with open(args.out, "wb") as f:
            f.write(raw)
        print(f"wrote {args.out} ({len(raw)} bytes, sha {out.get('sha')})")
    else:
        sys.stdout.buffer.write(raw)
    return 0


if __name__ == "__main__":
    sys.exit(main())
