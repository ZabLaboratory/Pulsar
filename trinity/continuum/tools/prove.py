#!/usr/bin/env python3
"""Continuum MVP proof: scenario, kill -9 recovery, replay identity, EDL
round-trip, append latency. Usage: prove.py <path-to-continuum_tool> [workdir]"""
import hashlib, os, re, shutil, signal, subprocess, sys

TOOL = os.path.abspath(sys.argv[1])
WORK = sys.argv[2] if len(sys.argv) > 2 else "/tmp/continuum-proof"
shutil.rmtree(WORK, ignore_errors=True); os.makedirs(WORK)
fails = []
def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")
    if not ok: fails.append(name)
def run(*args, expect=0):
    r = subprocess.run([TOOL, *args], capture_output=True, text=True)
    if expect is not None and r.returncode != expect:
        print(r.stdout, r.stderr); raise SystemExit(f"command failed: {args}")
    return r

# 1. Scripted scenario: 600 events, fsync per append
j = os.path.join(WORK, "show.journal")
out = run("append-many", j, "600").stdout
print(out.strip())
m = dict(re.findall(r"(\w+)=([\w.\-]+)", out))
check("scenario count", m["count"] == "600")
lat = re.search(r"p50=([\d.]+) p95=([\d.]+) max=([\d.]+)", out)
check("append latency measured (fsync)", bool(lat),
      f"p50={lat.group(1)}us p95={lat.group(2)}us max={lat.group(3)}us" if lat else "")

# 2. Deterministic replay = original bytes; cursors
orig = open(j, "rb").read()
replay = run("replay", j).stdout.encode()
check("replay byte-identical", replay == orig,
      f"sha256={hashlib.sha256(orig).hexdigest()[:16]}")
check("replay cursor seq 100..199", len(run("replay", j, "--from-seq", "100", "--to-seq", "199").stdout.splitlines()) == 100)
check("replay cursor media", len(run("replay", j, "--from-media-ns", str(300*40_000_000)).stdout.splitlines()) == 300)
v = run("verify", j).stdout
check("verify chain + sequence hash", f"sequence_hash={m['sequence_hash']}" in v and "torn_tail=0" in v, v.strip())

# 3. EDL export + round-trip vs takes read back from replay
edl = os.path.join(WORK, "show.edl")
print(run("export-edl", j, edl).stdout.strip())
print(open(edl).read())
segs = [dict(re.findall(r"(\w+)=([\w\-]+)", l)) for l in run("parse-edl", edl).stdout.splitlines()]
takes = [l.split("\t") for l in replay.decode().splitlines() if l.split("\t")[4] == "take"]
ok = len(segs) == len(takes) and all(
    s["source"] == t[7] and s["take_seq"] == t[1] and int(s["in_frame"]) == int(t[2]) // 40_000_000
    for s, t in zip(segs, takes))
check("EDL round-trip vs journal takes", ok, f"segments={len(segs)} takes={len(takes)}")

# 4. kill -9 mid-write: acked events must survive, chain must verify, resume works
kj = os.path.join(WORK, "kill.journal")
p = subprocess.Popen([TOOL, "append-many", kj, "100000", "--ack", "--payload-bytes", "4096"],
                     stdout=subprocess.PIPE, text=True)
last_ack = -1
while last_ack < 60:
    line = p.stdout.readline()
    if not line: break
    if line.startswith("ACK"): last_ack = int(line.split()[1])
p.send_signal(signal.SIGKILL); p.wait()
v = run("verify", kj).stdout; print("after kill -9:", v.strip(), f"last_ack={last_ack}")
vm = dict(re.findall(r"(\w+)=([\w.\-]+)", v))
check("kill -9: no acked event lost", int(vm["count"]) > last_ack,
      f"recovered={vm['count']} last_ack={last_ack} torn_bytes={vm['torn_bytes']}")
out = run("resume-append", kj, "10").stdout; print(out.strip())
rm = dict(re.findall(r"(\w+)=([\w.\-]+)", out))
check("resume after kill continues seq/chain", int(rm["count"]) == int(vm["count"]) + 10)
check("post-resume verify clean", "torn_tail=0" in run("verify", kj).stdout)

# 5. Deterministic torn tail + middle corruption
tj = os.path.join(WORK, "torn.journal"); shutil.copy(j, tj)
with open(tj, "ab") as f: f.write(b"v1\t600\tpartial")
v = run("verify", tj).stdout
check("torn tail detected", "torn_tail=1" in v and "count=600" in v, v.strip())
out = run("resume-append", tj, "1").stdout
check("torn tail truncated on recovery", "recovered_torn_bytes=14" in out and "count=601" in out, out.strip().splitlines()[0])
cj = os.path.join(WORK, "corrupt.journal"); data = bytearray(orig)
i = data.find(b"CAM07"); data[i] = ord("X"); open(cj, "wb").write(data)
r = run("verify", cj, expect=None)
check("middle corruption rejected", r.returncode == 1 and "corrupt" in r.stderr, r.stderr.strip())

# 6. Latency without fsync (upper bound of journal cost alone)
out = run("append-many", os.path.join(WORK, "nofsync.journal"), "2000", "--no-fsync").stdout
print(out.strip())
check("append latency measured (no fsync)", "append_latency_us" in out)

print("PROOF", "FAIL " + ",".join(fails) if fails else "ALL PASS")
sys.exit(1 if fails else 0)
