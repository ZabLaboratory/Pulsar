#!/usr/bin/env python3
"""Pulsar objectif 2, Phase 7, chantier 3 — AV1 logiciel re-tourné sur le
corpus 30 s v2 (2026-12-09).

But : remplacer la borne supérieure 1 s (SYNTHESE-OBJECTIF-2.md §3.1 :
SVT-AV1 −66 % / +2,1 dB, libaom screen-content −61 % / +11,4 dB sur 1 s de
vraies frames, fond quasi statique) par une mesure 30 s sur le corpus
Phase 5 v2 (1280x720 @30 fps, 900 frames, Takes 300/600, overlay Vision
réel). VOD seulement — AV1 logiciel 3-6 fps, hors live, rien pour le
15 janvier.

Variantes (options EXACTES des phases 0-1, bench.py lignes 121-125) :
  P7_E_svtav1_p8_crf32 : libsvtav1 -preset 8 -crf 32 -g 300
  P7_F_aom_av1_sc_crf32: libaom-av1 -cpu-used 5 -crf 32 -b:v 0 -g 300
                         -lag-in-frames 0 -row-mt 1 -enable-intrabc 1
                         -enable-palette 1
Encodage : ffmpeg système 8.1.2 (libsvtav1 + libaom-av1 présents).
Mesures : mêmes métriques que phase 5 (débit, PSNR global + bande texte
crop=750:125:60:255, SSIM, vitesse, keyframes, PSNR/VMAF 10 frames après
chaque Take), via bench_phase1.measure (REF/TAKES/TEXT_CROP surchargés).
VMAF : ffmpeg statique 7.0.2 (libvmaf + libdav1d), modèle vmaf_v0.6.1,
option model=path= (cf. phase 5 §4).
Référence x264 sur le même corpus : phase5/results_phase5.json (A stock,
B Take-aware) + results_vmaf.json — relue ici, jamais ré-encodée.
Sorties : phase7/out/P7_*.mkv (non poussés), phase7/results_phase7_av1.json,
phase7/out/vmaf_P7_*.json, rapport phase7/ch3-av1-30s.md.
"""
import json, os, re, subprocess, sys, time

P7 = os.path.expanduser("~/workspace/pulsar-encoder/phase7")
P5 = os.path.expanduser("~/workspace/pulsar-encoder/phase5")
OUT = os.path.join(P7, "out")
os.makedirs(OUT, exist_ok=True)
REF = os.path.join(P5, "corpus_lossless.mkv")
FF_STATIC = os.path.join(P5, "ffmpeg-7.0.2-amd64-static", "ffmpeg")
MODEL = os.path.join(P5, "ffmpeg-7.0.2-amd64-static", "model", "vmaf_v0.6.1.json")
TAKES = [300, 600]
TEXT_CROP = "crop=750:125:60:255"

sys.path.insert(0, os.path.expanduser("~/workspace/pulsar-encoder/bench"))
import bench_phase1 as b1
b1.N, b1.DUR_S, b1.TAKES = 900, 30, TAKES
b1.TEXT_CROP = TEXT_CROP
b1.REF = REF

ENCODES = {
    "P7_E_svtav1_p8_crf32": ["-c:v", "libsvtav1", "-preset", "8", "-crf", "32",
                             "-g", "300", "-pix_fmt", "yuv420p"],
    "P7_F_aom_av1_sc_crf32": ["-c:v", "libaom-av1", "-cpu-used", "5", "-crf", "32",
                              "-b:v", "0", "-g", "300", "-lag-in-frames", "0",
                              "-row-mt", "1", "-enable-intrabc", "1",
                              "-enable-palette", "1", "-pix_fmt", "yuv420p"],
}

def encode(name, out):
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF] + ENCODES[name] + ["-an", out]
    return b1.run(cmd, timeout=3600)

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
    results_path = os.path.join(P7, "results_phase7_av1.json")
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
        res["vmaf"] = vmaf(name)
        results[name] = res
        print(json.dumps({name: res}, indent=1), flush=True)
        json.dump(results, open(results_path, "w"), indent=1)
    json.dump(results, open(results_path, "w"), indent=1)

if __name__ == "__main__":
    main()
