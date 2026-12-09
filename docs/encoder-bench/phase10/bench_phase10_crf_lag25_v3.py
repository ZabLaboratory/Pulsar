#!/usr/bin/env python3
"""Pulsar objectif 2, Phase 10, chantier 1/3 — Courbe libaom lag 25
CRF 28 / CRF 36 sur le corpus v3 (fond reel / dur) (2026-12-09).

Question : la courbe CRF lag 25 mesuree en Phase 9 ch. 2 sur le corpus v2
(CRF 28 : 229,6 kbps / texte 54,88 dB ; CRF 32 : 199,0 kbps / 53,23 dB ;
CRF 36 : 174,3 kbps / 51,81 dB) tient-elle sur fond reel ? Le gain lag 25
vs SVT (-41,1 % a CRF 32 sur v3, Phase 9 ch. 3) se resserre-t-il ou
s'elargit-il quand le budget monte ?
Variantes (options F EXACTES de la Phase 7, seul le CRF change) :
  P10_F25_aom_av1_sc_crf28_lag25_v3 : libaom-av1 -cpu-used 5 -crf 28 -b:v 0
      -g 300 -lag-in-frames 25 -row-mt 1 -enable-intrabc 1 -enable-palette 1
  P10_F25_aom_av1_sc_crf36_lag25_v3 : idem, -crf 36
Corpus : phase7/corpus_v3_lossless.mkv (482 760 628 o, sha256
e2157c4f53e1ff11ea3de9b2a00cf9e36e63cc882d8bc8213b920618ed65f2e3 verifie
avant le run), 1280x720 @30, 900 frames, Takes 300/600, fond testsrc2
reel 30 s + grain sigma 8 (22,37 % pixels changes), overlay compteur
Vision reel, bande texte crop=750:125:60:255.
Encodage : ffmpeg systeme 8.1.2. Mesures : memes metriques que phases 7-9
(debit, PSNR global + bande texte, SSIM, vitesse, keyframes, PSNR/VMAF
10 frames apres chaque Take), via bench_phase1.measure. VMAF : ffmpeg
statique 7.0.2, modele vmaf_v0.6.1, option model=path=.
References v3 (non re-encodees) : phase9/results_phase9_ch3.json
(F25 CRF 32 : 1 885,6 kbps / 37,00 dB / texte 52,14 dB / VMAF 99,72 ;
E SVT p8 CRF 32 : 3 202,0 kbps / 36,97 dB / texte 49,18 dB / VMAF 99,77 ;
F0 lag 0 CRF 32 : 14 615,0 kbps / 40,17 dB / texte 52,51 dB / VMAF 100,00).
References v2 (non re-encodees) : phase9/results_phase9_lag25_crf.json
(CRF 28/36) + phase8/results_phase8_lag25.json (F25 CRF 32).
Sorties : phase10/out/P10_*.mkv (non pousses), phase10/results_phase10_crf_lag25_v3.json,
phase10/out/vmaf_P10_*.json, rapport phase10/crf-lag25-v3.md.
Usage : python3 bench_phase10_crf_lag25_v3.py [P10_...]  (defaut : les 2 variantes).
"""
import json, os, re, subprocess, sys, time

P10 = os.path.expanduser("~/workspace/pulsar-encoder/phase10")
P7 = os.path.expanduser("~/workspace/pulsar-encoder/phase7")
P5 = os.path.expanduser("~/workspace/pulsar-encoder/phase5")
OUT = os.path.join(P10, "out")
os.makedirs(OUT, exist_ok=True)
REF = os.path.join(P7, "corpus_v3_lossless.mkv")
REF_SHA256 = "e2157c4f53e1ff11ea3de9b2a00cf9e36e63cc882d8bc8213b920618ed65f2e3"
FF_STATIC = os.path.join(P5, "ffmpeg-7.0.2-amd64-static", "ffmpeg")
MODEL = os.path.join(P5, "ffmpeg-7.0.2-amd64-static", "model", "vmaf_v0.6.1.json")
TAKES = [300, 600]
TEXT_CROP = "crop=750:125:60:255"

sys.path.insert(0, os.path.expanduser("~/workspace/pulsar-encoder/bench"))
import bench_phase1 as b1
b1.N, b1.DUR_S, b1.TAKES = 900, 30, TAKES
b1.TEXT_CROP = TEXT_CROP
b1.REF = REF

def aom(crf):
    return ["-c:v", "libaom-av1", "-cpu-used", "5", "-crf", str(crf),
            "-b:v", "0", "-g", "300", "-lag-in-frames", "25",
            "-row-mt", "1", "-enable-intrabc", "1", "-enable-palette", "1",
            "-pix_fmt", "yuv420p"]

ENCODES = {
    "P10_F25_aom_av1_sc_crf28_lag25_v3": aom(28),
    "P10_F25_aom_av1_sc_crf36_lag25_v3": aom(36),
}

def encode(name, out):
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF] + ENCODES[name] + ["-an", out]
    return b1.run(cmd, timeout=7200)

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
    results_path = os.path.join(P10, "results_phase10_crf_lag25_v3.json")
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
