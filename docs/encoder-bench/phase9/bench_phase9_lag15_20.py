#!/usr/bin/env python3
"""Pulsar objectif 2, Phase 9, chantier 4 — Coude lag 15 / lag 20 (2026-12-09).

Question (Phase 8, ch. 3) : le coude qualité/débit libaom screen-content
est entre lag 10 (175,4 kbps, texte 45,97 dB, chute systématique en régime
établi) et lag 25 (199,0 kbps, texte 53,23 dB). Ce chantier mesure les deux
points intermédiaires lag 15 et lag 20, toutes autres options EXACTES de F,
pour localiser le coude : à partir de quel lag le PSNR texte récupère-t-il ?

Variantes :
  P9_F15_aom_av1_sc_crf32_lag15 : libaom-av1 -cpu-used 5 -crf 32 -b:v 0
      -g 300 -lag-in-frames 15 -row-mt 1 -enable-intrabc 1 -enable-palette 1
  P9_F20_aom_av1_sc_crf32_lag20 : idem, -lag-in-frames 20
Corpus : phase5/corpus_lossless.mkv (402 Mo, sha256 c6d51001...af7df),
1280x720 @30, 900 frames, Takes 300/600, overlay Vision réel.
Encodage : ffmpeg système 8.1.2. Mesures : mêmes métriques que phase 8
(débit, PSNR global + bande texte crop=750:125:60:255, SSIM, vitesse,
keyframes, PSNR/VMAF des 10 frames après chaque Take), via
bench_phase1.measure, + PSNR texte par segment S0/S1/S2 (frames 0-299 /
300-599 / 600-899, n 1-based 1-300 / 301-600 / 601-900 dans le log PSNR)
pour vérifier si la chute texte est en régime établi comme pour lag 10.
VMAF : ffmpeg statique 7.0.2, modèle vmaf_v0.6.1, option model=path=.
Références (non ré-encodées) : phase8/results_phase8_lag25.json (F25, F10)
+ phase7/results_phase7_av1.json (E SVT, F lag 0).
Sorties : phase9/out/P9_*.mkv (non poussés), phase9/results_phase9_lag15_20.json,
phase9/out/vmaf_P9_*.json, rapport phase9/ch4-libaom-lag-coude-15-20.md.
"""
import json, os, re, subprocess, sys, time

P9 = os.path.expanduser("~/workspace/pulsar-encoder/phase9")
P8 = os.path.expanduser("~/workspace/pulsar-encoder/phase8")
P5 = os.path.expanduser("~/workspace/pulsar-encoder/phase5")
BENCH = os.path.expanduser("~/workspace/pulsar-encoder/bench")
OUT = os.path.join(P9, "out")
os.makedirs(OUT, exist_ok=True)
REF = os.path.join(P5, "corpus_lossless.mkv")
FF_STATIC = os.path.join(P5, "ffmpeg-7.0.2-amd64-static", "ffmpeg")
MODEL = os.path.join(P5, "ffmpeg-7.0.2-amd64-static", "model", "vmaf_v0.6.1.json")
TAKES = [300, 600]
TEXT_CROP = "crop=750:125:60:255"
SEGMENTS = {"S0": (1, 300), "S1": (301, 600), "S2": (601, 900)}  # n 1-based

sys.path.insert(0, BENCH)
import bench_phase1 as b1
b1.N, b1.DUR_S, b1.TAKES = 900, 30, TAKES
b1.TEXT_CROP = TEXT_CROP
b1.REF = REF

BASE_AOM = ["-c:v", "libaom-av1", "-cpu-used", "5", "-crf", "32",
            "-b:v", "0", "-g", "300"]
ENCODES = {
    "P9_F15_aom_av1_sc_crf32_lag15": BASE_AOM + ["-lag-in-frames", "15",
        "-row-mt", "1", "-enable-intrabc", "1", "-enable-palette", "1",
        "-pix_fmt", "yuv420p"],
    "P9_F20_aom_av1_sc_crf32_lag20": BASE_AOM + ["-lag-in-frames", "20",
        "-row-mt", "1", "-enable-intrabc", "1", "-enable-palette", "1",
        "-pix_fmt", "yuv420p"],
}

def encode(name, out):
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF] + ENCODES[name] + ["-an", out]
    return b1.run(cmd, timeout=5400)

def text_segments(name):
    """PSNR texte par segment S0/S1/S2 + min, depuis le log PSNR texte
    écrit par bench_phase1.quality (bench/out/psnr_phase1_<tag>_text.log)."""
    log = os.path.join(BENCH, "out", f"psnr_phase1_{name}_text.log")
    per = []
    if os.path.exists(log):
        for line in open(log):
            mm = re.search(r"n:(\d+) .*psnr_y:([\d.]+)", line)
            if mm:
                per.append((int(mm.group(1)), float(mm.group(2))))
    if len(per) != 900:
        return {"error": f"log texte {len(per)} lignes (attendu 900)"}
    out = {}
    for seg, (lo, hi) in SEGMENTS.items():
        vals = [v for n, v in per if lo <= n <= hi]
        out[seg] = round(sum(vals) / len(vals), 2)
    out["min_frame"] = round(min(v for _, v in per), 2)
    out["n_frames"] = len(per)
    return out

def vmaf(name):
    enc = os.path.join(OUT, name + ".mkv")
    log = os.path.join(OUT, f"vmaf_{name}.json")
    if os.path.exists(log):
        print(f"{name}: log VMAF déjà présent, lecture", flush=True)
    else:
        fc = (f"[0:v][1:v]libvmaf=model=path={MODEL}:n_threads=4:"
              f"log_path={log}:log_fmt=json")
        t0 = time.time()
        r = subprocess.run([FF_STATIC, "-y", "-v", "info", "-i", REF, "-i", enc,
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
        vals = frames[t:t + 10]
        after[str(t)] = round(sum(vals) / len(vals), 2)
    return {"vmaf_mean": round(pooled["mean"], 2),
            "vmaf_min": round(pooled["min"], 2),
            "vmaf_harmonic_mean": round(pooled["harmonic_mean"], 2),
            "vmaf_p1": round(sorted(frames)[len(frames) // 100], 2),
            "vmaf_after_take": after,
            "model": "vmaf_v0.6.1", "n_frames": len(frames)}

def main():
    results_path = os.path.join(P9, "results_phase9_lag15_20.json")
    results = {}
    if os.path.exists(results_path):
        results = json.load(open(results_path))
    only = sys.argv[1:] or list(ENCODES)
    for name in only:
        out = os.path.join(OUT, name + ".mkv")
        if name in results and "error" not in results[name] and "vmaf_mean" in results[name]:
            print(f"{name}: déjà complet, skip", flush=True)
            continue
        r, dt = encode(name, out)
        if r.returncode != 0:
            print(f"{name}: ENCODE FAILED {r.stderr[-400:]}", flush=True)
            results[name] = {"error": r.stderr[-400:]}
            json.dump(results, open(results_path, "w"), indent=1)
            continue
        res = b1.measure(name, out, dt)
        res["encoder_opts"] = " ".join(ENCODES[name])
        res["psnr_text_segments"] = text_segments(name)
        res["vmaf"] = vmaf(name)
        results[name] = res
        print(json.dumps({name: res}, indent=1), flush=True)
        json.dump(results, open(results_path, "w"), indent=1)
    json.dump(results, open(results_path, "w"), indent=1)

if __name__ == "__main__":
    main()
