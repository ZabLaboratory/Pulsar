#!/usr/bin/env python3
"""Pulsar objectif 2 — Phase 8, chantier 4 : re-mesure aq-mode 3 a CBR 6000k
et combinaison AQ3 + ROI (2026-12-09).

Questions tranchees (Phase 7 ch4, renversement) :
  - aq-mode 3 : +2,36 dB texte sur compteur a CBR 6000k (budget inutilise,
    +12,6 % bits) mais -2,15 dB texte / VMAF -1,34 sur corpus reel 30 s v2
    a CBR 2500k (budget sature, redistribution perdante).
  - Non mesures : aq-mode 3 a CBR 6000k sur contenu reel, et AQ3 + ROI.

Variantes (toutes x264 veryfast zerolatency high, yuv420p, 30 fps,
900 frames, bande texte crop=750:125:60:255, fond crop=300:200:950:150) :
  M  = GOP 10 s scenecut 40 (voie par defaut, = B sur contenu reel)
  K  = ROI combinee (texte -0.1 + plein ecran +0.1), GOP_TAKE Phase 5
  L  = ROI texte seul (-0.1), GOP_TAKE Phase 5
  AQ0 = aq-mode defaut x264 (1) ; AQ3 = -aq-mode 3
  CBR 2500k (live) et 6000k (budget non sature suppose)
Corpus : v2 = phase5/corpus_lossless.mkv ; v3 = phase7/corpus_v3_lossless.mkv.
Methodes : Phase 5 (PSNR moyenne par frame) + VMAF vmaf_v0.6.1 (ffmpeg
statique 7.0.2, model=path=) + PSNR fond (supplement ch4).
Controles historiques : M/K/L v2 2500k (Phase 5, reproduits a 2 decimales
par ch4 pour M) et v3 2500k (Phase 7 ch5) ; K/L 2500k re-encodes ici en
run pour un controle meme-run de AQ3+ROI.
Ne touche PAS aux benches ni aux resultats des phases 1-7.
Sorties : phase8/out/P8_*.mkv, phase8/results_phase8_ch4.json,
logs PSNR dans bench/out/psnr_phase1_*.log, logs VMAF phase8/out/vmaf_*.json.
Usage : python3 bench_phase8_ch4.py [v2|v3|all] [--skip-vmaf]
"""
import json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
FF = "ffmpeg"
FF_STATIC = os.path.expanduser("~/workspace/pulsar-encoder/phase5/ffmpeg-7.0.2-amd64-static/ffmpeg")
MODEL = os.path.expanduser("~/workspace/pulsar-encoder/phase5/ffmpeg-7.0.2-amd64-static/model/vmaf_v0.6.1.json")
REFS = {
    "v2": os.path.expanduser("~/workspace/pulsar-encoder/phase5/corpus_lossless.mkv"),
    "v3": os.path.expanduser("~/workspace/pulsar-encoder/phase7/corpus_v3_lossless.mkv"),
}
TEXT_CROP = "crop=750:125:60:255"
FOND_CROP = "crop=300:200:950:150"
ROI = dict(x=60, y=255, w=750, h=125)
GOP_TAKE = ["-g", "300", "-sc_threshold", "0",
            "-force_key_frames", "expr:eq(n,300)+eq(n,600)", "-forced-idr", "1"]

sys.path.insert(0, os.path.expanduser("~/workspace/pulsar-encoder/bench"))
import bench_phase1 as b1
b1.N, b1.DUR_S, b1.TAKES = 900, 30, [300, 600]
b1.TEXT_CROP = TEXT_CROP

# (nom, corpus, cbr_kbps, kind, aq3)
VARIANTS = [
    # --- v2 : M a 6000k, controle + AQ3 (question 1) ---
    ("V2-6000-M-AQ0", "v2", 6000, "M", False),
    ("V2-6000-M-AQ3", "v2", 6000, "M", True),
    # --- v2 : ROI 2500k, controles meme-run + AQ3 (question 2) ---
    ("V2-2500-K-AQ0", "v2", 2500, "K", False),
    ("V2-2500-K-AQ3", "v2", 2500, "K", True),
    ("V2-2500-L-AQ0", "v2", 2500, "L", False),
    ("V2-2500-L-AQ3", "v2", 2500, "L", True),
    # --- v2 : ROI 6000k, controles + AQ3 ---
    ("V2-6000-K-AQ0", "v2", 6000, "K", False),
    ("V2-6000-K-AQ3", "v2", 6000, "K", True),
    ("V2-6000-L-AQ0", "v2", 6000, "L", False),
    ("V2-6000-L-AQ3", "v2", 6000, "L", True),
    # --- v3 : M a 6000k ---
    ("V3-6000-M-AQ0", "v3", 6000, "M", False),
    ("V3-6000-M-AQ3", "v3", 6000, "M", True),
    # --- v3 : ROI 2500k + AQ3 (controles = Phase 7 ch5) ---
    ("V3-2500-K-AQ3", "v3", 2500, "K", True),
    ("V3-2500-L-AQ3", "v3", 2500, "L", True),
    # --- v3 : ROI 6000k, controles + AQ3 ---
    ("V3-6000-K-AQ0", "v3", 6000, "K", False),
    ("V3-6000-K-AQ3", "v3", 6000, "K", True),
    ("V3-6000-L-AQ0", "v3", 6000, "L", False),
    ("V3-6000-L-AQ3", "v3", 6000, "L", True),
]

DESCR = {
    "M": "GOP10 sc40 (voie defaut)",
    "K": "ROI combinee texte -0.1 + fond +0.1 (GOP_TAKE)",
    "L": "ROI texte seul -0.1 (GOP_TAKE)",
}


def run(cmd, timeout=3600):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r, time.time() - t0


def encode(name, corpus, cbr, kind, aq3):
    ref = REFS[corpus]
    out = os.path.join(OUT, name + ".mkv")
    base = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
            "-b:v", f"{cbr}k", "-maxrate", f"{cbr}k", "-bufsize", f"{cbr}k",
            "-profile:v", "high", "-pix_fmt", "yuv420p"]
    gop = ["-g", "300", "-sc_threshold", "40"] if kind == "M" else GOP_TAKE
    opts = list(base + gop)
    if aq3:
        opts += ["-aq-mode", "3"]
    if kind == "K":
        vf = (f"addroi=x={ROI['x']}:y={ROI['y']}:w={ROI['w']}:h={ROI['h']}:qoffset=-0.1,"
              f"addroi=x=0:y=0:w=1280:h=720:qoffset=0.1")
        cmd = [FF, "-y", "-v", "error", "-i", ref, "-vf", vf] + opts + ["-an", out]
    elif kind == "L":
        vf = f"addroi=x={ROI['x']}:y={ROI['y']}:w={ROI['w']}:h={ROI['h']}:qoffset=-0.1"
        cmd = [FF, "-y", "-v", "error", "-i", ref, "-vf", vf] + opts + ["-an", out]
    else:
        cmd = [FF, "-y", "-v", "error", "-i", ref] + opts + ["-an", out]
    r, dt = run(cmd)
    if r.returncode != 0:
        return {"error": r.stderr[-400:]}, out
    b1.REF = ref
    res = b1.measure(name, out, dt)
    fond_avg, fond_after = b1.psnr_stats(ref, out, FOND_CROP, name + "_fond")
    res["psnr_fond_band"] = fond_avg
    res["psnr_fond_after_take"] = fond_after
    res["fond_crop"] = FOND_CROP
    res["variant"] = (f"{corpus} CBR {cbr}k {DESCR[kind]} "
                      f"{'+ aq-mode 3' if aq3 else 'aq defaut'}")
    res["method"] = "phase5-moyenne-par-frame"
    return res, out


def vmaf(ref, enc, tag):
    log = os.path.join(OUT, f"vmaf_{tag}.json")
    if not os.path.exists(log):
        fc = (f"[0:v][1:v]libvmaf=model=path={MODEL}:n_threads=4:"
              f"log_path={log}:log_fmt=json")
        r, dt = run([FF_STATIC, "-y", "-v", "info", "-i", ref, "-i", enc,
                     "-filter_complex", fc, "-f", "null", "-"])
        if r.returncode != 0:
            return {"error": r.stderr[-300:]}
    d = json.load(open(log))
    frames = [f["metrics"]["vmaf"] for f in d["frames"]]
    s = sorted(frames)
    return {"vmaf_mean": round(d["pooled_metrics"]["vmaf"]["mean"], 2),
            "vmaf_min": round(d["pooled_metrics"]["vmaf"]["min"], 2),
            "vmaf_p1": round(s[len(s) // 100], 2),
            "model": "vmaf_v0.6.1", "n_frames": len(frames)}


def main():
    sel = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in ("v2", "v3", "all") else "all"
    skip_vmaf = "--skip-vmaf" in sys.argv
    res_path = os.path.join(HERE, "results_phase8_ch4.json")
    results = json.load(open(res_path)) if os.path.exists(res_path) else {}
    for name, corpus, cbr, kind, aq3 in VARIANTS:
        if sel != "all" and not name.startswith(sel.upper() + "-"):
            continue
        if name in results and "error" not in results[name] and "psnr_avg" in results[name]:
            print(f"{name}: deja mesure, passe", flush=True)
            continue
        print(f"{name}: encodage + qualite...", flush=True)
        res, out = encode(name, corpus, cbr, kind, aq3)
        results[name] = res
        json.dump(results, open(res_path, "w"), indent=1)
        print(json.dumps({name: res}, indent=1), flush=True)
    if not skip_vmaf:
        for name, corpus, cbr, kind, aq3 in VARIANTS:
            if sel != "all" and not name.startswith(sel.upper() + "-"):
                continue
            if name not in results or "error" in results[name]:
                continue
            if "vmaf_mean" in results[name]:
                continue
            print(f"{name}: VMAF...", flush=True)
            results[name].update(vmaf(REFS[corpus], os.path.join(OUT, name + ".mkv"), name))
            json.dump(results, open(res_path, "w"), indent=1)
            print(json.dumps({name: results[name].get("vmaf_mean")}, indent=1), flush=True)
    json.dump(results, open(res_path, "w"), indent=1)
    print("TERMINE", json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
