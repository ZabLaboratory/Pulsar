#!/usr/bin/env python3
"""VMAF sur le corpus v3 (Phase 7, chantier 5) — ffmpeg statique 7.0.2
(johnvansickle.com), filtre libvmaf, modèle vmaf_v0.6.1.json fourni dans
le bundle Phase 5. Même méthode que phase5/measure_vmaf.py, chemins v3.
Usage : python3 measure_vmaf_v3.py [P7V3_A_stock ...] (défaut : toutes les
variantes de results_phase7_corpus_v3.json). Sorties :
results_vmaf_v3.json + logs out/vmaf_<nom>.json (log_fmt=json de libvmaf).
"""
import json, os, re, subprocess, sys, time

P7 = os.path.expanduser("~/workspace/pulsar-encoder/phase7")
P5 = os.path.expanduser("~/workspace/pulsar-encoder/phase5")
FF = os.path.join(P5, "ffmpeg-7.0.2-amd64-static", "ffmpeg")
MODEL = os.path.join(P5, "ffmpeg-7.0.2-amd64-static", "model", "vmaf_v0.6.1.json")
REF = os.path.join(P7, "corpus_v3_lossless.mkv")
TAKES = [300, 600]

def vmaf(name):
    enc = os.path.join(P7, "out", name + ".mkv")
    log = os.path.join(P7, "out", f"vmaf_{name}.json")
    if os.path.exists(log):
        print(f"{name}: log déjà présent, lecture")
    else:
        fc = (f"[0:v][1:v]libvmaf=model=path={MODEL}:n_threads=4:"
              f"log_path={log}:log_fmt=json")
        t0 = time.time()
        r = subprocess.run([FF, "-y", "-v", "info", "-i", REF, "-i", enc,
                            "-filter_complex", fc, "-f", "null", "-"],
                           capture_output=True, text=True, timeout=3600)
        dt = time.time() - t0
        m = re.search(r"VMAF score: ([\d.]+)", r.stderr)
        print(f"{name}: VMAF={m.group(1) if m else '?'} en {dt:.0f}s "
              f"({900/dt:.1f} fps)", flush=True)
        if r.returncode != 0:
            return {"error": r.stderr[-300:]}
    d = json.load(open(log))
    pooled = d["pooled_metrics"]["vmaf"]
    frames = [f["metrics"]["vmaf"] for f in d["frames"]]
    after = {}
    for t in TAKES:
        vals = frames[t:t + 10]  # frames 301..310, 601..610 (0-indexed t..t+9)
        after[str(t)] = round(sum(vals) / len(vals), 2)
    return {"vmaf_mean": round(pooled["mean"], 2),
            "vmaf_min": round(pooled["min"], 2),
            "vmaf_harmonic_mean": round(pooled["harmonic_mean"], 2),
            "vmaf_p1": round(sorted(frames)[len(frames) // 100], 2),
            "vmaf_after_take": after,
            "model": "vmaf_v0.6.1", "n_frames": len(frames)}

def main():
    res = json.load(open(os.path.join(P7, "results_phase7_corpus_v3.json")))
    names = sys.argv[1:] or [k for k in res if "error" not in res[k]]
    out = {}
    rp = os.path.join(P7, "results_vmaf_v3.json")
    if os.path.exists(rp):
        out = json.load(open(rp))
    for n in names:
        out[n] = vmaf(n)
        json.dump(out, open(rp, "w"), indent=1)
    print(json.dumps(out, indent=1))

if __name__ == "__main__":
    main()
