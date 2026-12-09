#!/usr/bin/env python3
"""Pulsar objectif 2, Phase 10, chantier 2/3 — Coude libaom lag-in-frames
15 / 20 sur le corpus v3 (fond reel / dur) (2026-12-09).

Question (Phase 9, ch. 4) : sur le corpus v2, le coude est franc entre
lag 15 (176,1 kbps, texte 46,45 dB, regime effondre) et lag 20 (195,6 kbps,
texte 53,50 dB, = lag 25). Ce chantier re-tourne lag 15 et lag 20 sur le
corpus v3 (fond testsrc2 reel + grain sigma 8, 22,37 % pixels changes,
x4,3 vs v2), toutes autres options EXACTES de F (CRF 32, cpu-used 5,
intraBC + palette, -g 300) : le coude entre 15 et 20 tient-il sur fond
reel, ou se deplace-t-il ?

Variantes :
  P10_F15_aom_av1_sc_crf32_lag15_v3 : libaom-av1 -cpu-used 5 -crf 32 -b:v 0
      -g 300 -lag-in-frames 15 -row-mt 1 -enable-intrabc 1 -enable-palette 1
  P10_F20_aom_av1_sc_crf32_lag20_v3 : idem, -lag-in-frames 20
Corpus : phase7/corpus_v3_lossless.mkv (482 760 628 o, sha256
e2157c4f53e1ff11ea3de9b2a00cf9e36e63cc882d8bc8213b920618ed65f2e3 verifie
avant le run), 1280x720 @30, 900 frames, Takes 300/600, overlay Vision
reel, bande texte crop=750:125:60:255.
Encodage : ffmpeg systeme 8.1.2. Mesures : memes metriques que phases 7-9
(debit, PSNR global + bande texte, SSIM, vitesse, keyframes, PSNR/VMAF
10 frames apres chaque Take), via bench_phase1.measure, + PSNR texte par
segment S0/S1/S2 (frames 0-299 / 300-599 / 600-899). VMAF : ffmpeg
statique 7.0.2, modele vmaf_v0.6.1, option model=path=.
References (non re-encodees) : phase9/results_phase9_ch3.json (F25 v3
1 885,6 kbps / texte 52,14 dB, F0 v3, E SVT v3), phase9/
results_phase9_lag15_20.json (F15/F20 v2), phase8/results_phase8_lag25.json
(F25/F10 v2).
Sorties : phase10/out/P10_*.mkv (non pousses), phase10/
results_phase10_lag15_20_v3.json, phase10/out/vmaf_P10_*.json, rapport
phase10/coude-lag15-20-v3.md.
Usage : python3 bench_phase10_lag15_20_v3.py [P10_...]  (defaut : les 2
variantes, lag 15 puis lag 20).
"""
import hashlib, json, os, re, subprocess, sys, time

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
SEGMENTS = {"S0": (1, 300), "S1": (301, 600), "S2": (601, 900)}  # n 1-based

sys.path.insert(0, os.path.expanduser("~/workspace/pulsar-encoder/bench"))
import bench_phase1 as b1
b1.N, b1.DUR_S, b1.TAKES = 900, 30, TAKES
b1.TEXT_CROP = TEXT_CROP
b1.REF = REF

BASE_AOM = ["-c:v", "libaom-av1", "-cpu-used", "5", "-crf", "32",
            "-b:v", "0", "-g", "300"]
ENCODES = {
    "P10_F15_aom_av1_sc_crf32_lag15_v3": BASE_AOM + ["-lag-in-frames", "15",
        "-row-mt", "1", "-enable-intrabc", "1", "-enable-palette", "1",
        "-pix_fmt", "yuv420p"],
    "P10_F20_aom_av1_sc_crf32_lag20_v3": BASE_AOM + ["-lag-in-frames", "20",
        "-row-mt", "1", "-enable-intrabc", "1", "-enable-palette", "1",
        "-pix_fmt", "yuv420p"],
}

def check_corpus():
    h = hashlib.sha256()
    with open(REF, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    got = h.hexdigest()
    print(f"corpus v3 sha256: {got} (attendu {REF_SHA256[:12]}...)", flush=True)
    assert got == REF_SHA256, "SHA256 corpus v3 NON CONFORME — arret"

def encode(name, out):
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF] + ENCODES[name] + ["-an", out]
    return b1.run(cmd, timeout=7200)

def text_segments(name):
    """PSNR texte par segment S0/S1/S2 + min, depuis le log PSNR texte
    ecrit par bench_phase1.quality (bench/out/psnr_phase1_<tag>_text.log)."""
    log = os.path.join(os.path.expanduser("~/workspace/pulsar-encoder/bench"),
                       "out", f"psnr_phase1_{name}_text.log")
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
    check_corpus()
    results_path = os.path.join(P10, "results_phase10_lag15_20_v3.json")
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
