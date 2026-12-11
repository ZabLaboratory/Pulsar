#!/usr/bin/env python3
"""Continuum complete proof (non-engine): writer frontier/correlation/expiry,
kill -9 writer recovery, rotation+prune retention, 1 h journal compaction.
Usage: prove_complete.py <build-dir> [workdir]"""
import json, os, pathlib, shutil, signal, socket, subprocess, sys, time

BUILD = pathlib.Path(sys.argv[1]).resolve()
WORK = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else pathlib.Path("/tmp/continuum-complete-proof")
TOOL = BUILD / "continuum_tool"
WRITER = BUILD / "continuum_writer"
shutil.rmtree(WORK, ignore_errors=True); WORK.mkdir(parents=True)
fails = []
def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)
    if not ok: fails.append(name)
def run(*args, expect=0):
    r = subprocess.run([str(TOOL), *map(str, args)], capture_output=True, text=True)
    if expect is not None and r.returncode != expect:
        print(r.stdout, r.stderr); raise SystemExit(f"command failed: {args}")
    return r
def parse_journal(path):
    evs = []
    for line in pathlib.Path(path).read_text().splitlines():
        f = line.split("\t")
        evs.append({"seq": int(f[1]), "media_ns": int(f[2]), "type": f[4],
                    "intent_id": f[5], "source_id": f[7], "payload": f[8]})
    return evs

class Client:
    def __init__(self, sock):
        self.sock = socket.socket(socket.AF_UNIX); self.sock.connect(str(sock))
        self.f = self.sock.makefile("rw")
    def send(self, obj):
        self.f.write(json.dumps(obj) + "\n"); self.f.flush()
        return json.loads(self.f.readline())
    def close(self): self.sock.close()

def start_writer(tag, extra=(), token="tok-complete"):
    journal = WORK / f"{tag}.journal"; sock = WORK / f"{tag}.sock"
    log = open(WORK / f"{tag}-writer.log", "wb")
    env = dict(os.environ, CONTINUUM_WRITER_TOKEN=token)
    proc = subprocess.Popen([str(WRITER), "--journal", str(journal),
                             "--socket", str(sock), *extra],
                            stdout=log, stderr=subprocess.STDOUT, env=env)
    for _ in range(200):
        log_path = WORK / f"{tag}-writer.log"
        if log_path.exists() and "continuum_writer ready" in log_path.read_text(errors="replace"):
            break
        time.sleep(0.05)
    return proc, journal, sock, log

# 1. Frontier, token, duplicate, correlation, expiry, clamp
proc, journal, sock, log = start_writer("frontier", ["--intent-window-ms", "1500"])
c = Client(sock)
base = {"media_time_ns": 1_000_000_000, "wall_time_ns": time.time_ns(),
        "output_id": "PGM", "token": "tok-complete"}
check("orion intent accepted", c.send({**base, "emitter": "orion", "type": "intent",
      "intent_id": "o1", "source_id": "Scene B"})["ok"])
ack = c.send({**base, "emitter": "engine", "type": "take", "source_id": "Scene B",
              "media_time_ns": 1_100_000_000})
check("engine take correlated by writer", ack["ok"] and ack["seq"] == 1, str(ack))
check("orion may not claim execution (take)",
      not c.send({**base, "emitter": "orion", "type": "take",
                  "source_id": "Scene A"})["ok"])
check("engine may not decide (intent)",
      not c.send({**base, "emitter": "engine", "type": "intent",
                  "intent_id": "x"})["ok"])
check("iso may not take",
      not c.send({**base, "emitter": "iso", "type": "take",
                  "source_id": "camA"})["ok"])
check("duplicate intent_id rejected",
      not c.send({**base, "emitter": "orion", "type": "intent",
                  "intent_id": "o1", "source_id": "Scene A"})["ok"])
check("bad token rejected",
      not c.send({**base, "emitter": "orion", "type": "marker",
                  "token": "wrong"})["ok"])
check("oversized payload rejected",
      not c.send({**base, "emitter": "engine", "type": "marker",
                  "payload": "x" * 9000})["ok"])
# expiry: intent then a later-wall event past the window
c.send({**base, "emitter": "orion", "type": "intent", "intent_id": "o-expire",
        "source_id": "Scene A", "media_time_ns": 1_200_000_000})
time.sleep(1.7)
c.send({**base, "emitter": "engine", "type": "marker",
        "media_time_ns": 3_000_000_000, "wall_time_ns": time.time_ns(),
        "payload": "kind=later"})
# clamp: regressing media is clamped + noted, never dropped/reordered
c.send({**base, "emitter": "engine", "type": "marker",
        "media_time_ns": 500_000_000, "wall_time_ns": time.time_ns(),
        "payload": "kind=regressed"})
c.close(); proc.send_signal(signal.SIGTERM); proc.wait(); log.close()
evs = parse_journal(journal)
check("take carries correlated intent_id",
      evs[1]["intent_id"] == "o1" and "correlated=writer" in evs[1]["payload"])
aborts = [e for e in evs if e["type"] == "abort"]
check("expired intent aborted by writer",
      len(aborts) == 1 and aborts[0]["intent_id"] == "o-expire" and
      "intent_expired" in aborts[0]["payload"], str(aborts))
check("regressing media clamped + noted",
      evs[-1]["media_ns"] == 3_000_000_000 and
      "media_clamped_from=500000000" in evs[-1]["payload"], str(evs[-1]))
check("journal 0600", (journal.stat().st_mode & 0o777) == 0o600,
      oct(journal.stat().st_mode & 0o777))
print(run("verify", journal).stdout.strip())

# 2. kill -9 writer: acked events survive, restart resumes chain
proc, journal, sock, log = start_writer("kill")
c = Client(sock)
last_ack = -1
for i in range(50):
    ack = c.send({"emitter": "engine", "type": "marker",
                  "media_time_ns": i * 40_000_000, "wall_time_ns": time.time_ns(),
                  "payload": f"i={i}", "token": "tok-complete"})
    last_ack = ack["seq"]
c.close()
proc.send_signal(signal.SIGKILL); proc.wait(); log.close()
proc, journal, sock, log = start_writer("kill")
c = Client(sock)
ack = c.send({"emitter": "engine", "type": "marker",
              "media_time_ns": 50 * 40_000_000, "wall_time_ns": time.time_ns(),
              "payload": "after-kill", "token": "tok-complete"})
c.close(); proc.send_signal(signal.SIGTERM); proc.wait(); log.close()
evs = parse_journal(journal)
check("kill -9 writer: 0 acked lost, chain resumes",
      len(evs) == 51 and ack["seq"] == 50 and
      [e["seq"] for e in evs] == list(range(51)),
      f"count={len(evs)} last_ack_before_kill={last_ack}")

# 3. Writer rotation + prune retention
proc, journal, sock, log = start_writer(
    "rotate", ["--rotate-bytes", "4096", "--keep-segments", "2", "--no-fsync"])
c = Client(sock)
for i in range(300):
    ack = c.send({"emitter": "engine", "type": "mutation",
                  "media_time_ns": i * 40_000_000, "wall_time_ns": time.time_ns(),
                  "source_id": "camA", "payload": f"i={i};pad={'x'*40}",
                  "token": "tok-complete"})
    assert ack["ok"], ack
c.close(); proc.send_signal(signal.SIGTERM); proc.wait(); log.close()
manifest = pathlib.Path(str(journal) + ".manifest")
print(manifest.read_text())
out = run("verify-manifest", WORK, manifest).stdout.strip()
print(out)
segs = [l for l in manifest.read_text().splitlines() if l.startswith("segment")]
pruned = [l for l in segs if "pruned=1" in l]
retained_files = sorted(p.name for p in WORK.glob("segment-*.journal"))
check("rotation produced segments, prune kept newest 2",
      len(segs) >= 4 and len(pruned) == len(segs) - 2 and
      len(retained_files) == 2,
      f"segments={len(segs)} pruned={len(pruned)} files={retained_files}")
# active journal anchored on last manifest segment
last = dict(kv.split("=", 1) for kv in segs[-1].split()[1:])
out = run("verify-anchored", journal, int(last["last_seq"]) + 1,
          last["head_hash"], last["last_media_ns"]).stdout.strip()
print(out)
active = parse_journal(journal)
total = int(last["last_seq"]) + 1 + len(active)
check("rotated chain complete: manifest + active = 300 events",
      total == 300 and "anchored_ok" in out,
      f"manifest_up_to={last['last_seq']} active={len(active)}")

# 4. One hour of show events: size, compaction, prune, tamper
hour = WORK / "hour.journal"
t0 = time.time()
out = run("append-many", hour, "90000", "--no-fsync").stdout.strip()
print(out)
size = hour.stat().st_size
evs_count = 90000
check("1 h journal (90000 events @25fps grid) size measured",
      size > 0, f"bytes={size} bytes/event={size/evs_count:.1f} "
      f"append_wall={time.time()-t0:.1f}s media_span=3600s")
archive = WORK / "hour-archive.journal"
hmanifest = WORK / "hour.manifest"
print(run("compact", hour, "75000", archive, hmanifest).stdout.strip())
out = run("verify-manifest", WORK, hmanifest).stdout.strip(); print(out)
check("compaction split verifies (archive+suffix=90000)",
      "verified_events=90000" in out, out)
print(run("prune", WORK, hmanifest, "1").stdout.strip())
out = run("verify-manifest", WORK, hmanifest).stdout.strip(); print(out)
check("after prune retained 10 min verifies on retained anchor",
      "verified_events=15000" in out and not archive.exists(), out)
check("retained size after compaction",
      hour.stat().st_size < size // 4,
      f"before={size} after={hour.stat().st_size}")
data = bytearray(hour.read_bytes()); data[100] ^= 1
hour.write_bytes(bytes(data))
r = run("verify-manifest", WORK, hmanifest, expect=None)
check("tampered retained segment rejected",
      r.returncode == 1, r.stderr.strip())

print("PROVE_COMPLETE", "FAIL " + ",".join(fails) if fails else "ALL PASS")
sys.exit(1 if fails else 0)
