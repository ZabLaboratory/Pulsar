#!/usr/bin/env python3
"""Pulsar encoder bench — Phase 1 (2026-12-09), objectif 2.

Extensions du banc 2026-12-08 (bench.py, inchangé) :
  H  Take-aware x264 CBR + réserve VBV (maxrate/bufsize 4000k, moyenne 2500k)
     — l'IDR de coupe affamée par le VBV à 2500k (§3.1 du rapport) doit pouvoir
     emprunter des bits ; le débit moyen reste 2500k.
  I  Idem H, réserve 5000k (borne haute de la réserve).
  J  Idem H, preset medium (record / qualité max ; coût CPU à mesurer).
  K  ROI combinée fond+texte via deux filtres addroi chaînés (texte qoffset
     -0.1, fond qoffset +0.1). Attendu d'après la recherche 2026-12-08 §5.4 :
     seule la première ROI est honorée en CLI — ce variant le vérifie.
  L  ROI texte seule (addroi, qoffset -0.1) — référence ROI mono.
Métriques ajoutées : PSNR bande texte (crop 1160x180 à x=60,y=470, lignes
d'overlay du banc synthétique), moyenne + 10 frames après chaque Take.
VMAF : ABSENT de ce ffmpeg (seul vmafmotion) — non mesuré, pas simulé.

Ne touche pas à bench.py ni à results.json / results_all.json.
Sorties : out/H_*.mkv etc. + results_phase1.json.
"""
import json, os, re, subprocess, sys, time

ROOT = os.path.expanduser("~/workspace/pulsar-encoder/bench")
REF = os.path.join(ROOT, "source_lossless.mkv")
TAKES = [75, 150, 225]
N, DUR_S = 300, 10

# Bande texte du banc synthétique : lignes d'overlay y=470..650, x=60..1220
TEXT_CROP = "crop=1160:180:60:470"

def run(cmd, timeout=1200):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r, time.time() - t0

def probe(path):
    r, _ = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=bit_rate,nb_frames,r_frame_rate",
                "-show_entries", "format=size,duration", "-of", "json", path])
    return json.loads(r.stdout)

def keyframes(path):
    r, _ = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "frame=key_frame", "-of", "csv=p=0", path])
    return [i for i, line in enumerate(r.stdout.strip().split("\n"))
            if line.strip().rstrip(",") == "1"]

def psnr_stats(ref, enc, filt, tag):
    """PSNR par frame (stats file) entre ref et enc, avec filtre crop optionnel."""
    log = os.path.join(ROOT, "out", f"psnr_phase1_{tag}.log")
    if filt:
        fc = f"[0:v]{filt}[r];[1:v]{filt}[e];[r][e]psnr=stats_file={log}"
    else:
        fc = f"[0:v][1:v]psnr=stats_file={log}"
    r, _ = run(["ffmpeg", "-y", "-v", "info", "-i", ref, "-i", enc,
                "-filter_complex", fc, "-f", "null", "-"])
    per = []
    if os.path.exists(log):
        for line in open(log):
            mm = re.search(r"n:(\d+) .*psnr_y:([\d.]+)", line)
            if mm:
                per.append((int(mm.group(1)), float(mm.group(2))))
    if not per:
        return None, {}
    avg = round(sum(v for _, v in per) / len(per), 2)
    after = {}
    for t in TAKES:
        vals = [v for n, v in per if t + 1 <= n <= t + 10]
        after[t] = round(sum(vals) / len(vals), 2) if vals else None
    return avg, after

def quality(ref, enc, tag):
    psnr_avg, after = psnr_stats(ref, enc, None, tag + "_full")
    psnr_text, after_text = psnr_stats(ref, enc, TEXT_CROP, tag + "_text")
    r2, _ = run(["ffmpeg", "-y", "-v", "info", "-i", ref, "-i", enc,
                 "-filter_complex", "[0:v][1:v]ssim", "-f", "null", "-"])
    m2 = re.search(r"SSIM Y:([\d.]+).*All:([\d.]+)", r2.stderr)
    return psnr_avg, (float(m2.group(2)) if m2 else None), after, psnr_text, after_text

BASE = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-b:v", "2500k", "-profile:v", "high", "-pix_fmt", "yuv420p"]
GOP = ["-g", "300", "-sc_threshold", "0",
       "-force_key_frames", "expr:eq(n,75)+eq(n,150)+eq(n,225)", "-forced-idr", "1"]

ENCODES = {
    # H/I/J : GOP Take + réserve VBV (maxrate/bufsize > moyenne)
    "H_take_vbv4k": BASE + ["-maxrate", "4000k", "-bufsize", "4000k"] + GOP,
    "I_take_vbv5k": BASE + ["-maxrate", "5000k", "-bufsize", "5000k"] + GOP,
    "J_take_vbv4k_medium": ["-c:v", "libx264", "-preset", "medium", "-tune", "zerolatency",
        "-b:v", "2500k", "-maxrate", "4000k", "-bufsize", "4000k",
        "-profile:v", "high", "-pix_fmt", "yuv420p"] + GOP,
    # K/L : ROI via addroi (filtre ffmpeg -> side-data ROI lue par libx264).
    # addroi x/y/w/h en pixels, qoffset en unités ROI (priorité x -51 QP).
    # K = deux addroi chaînés (texte -0.1 puis fond +0.1) ; L = texte seul.
    "K_roi_combined": None,  # construit à part (filtre vidéo)
    "L_roi_text_only": None,
}

def encode(name, out):
    if name == "K_roi_combined":
        vf = ("addroi=x=60:y=470:w=1160:h=180:qoffset=-0.1,"
              "addroi=x=0:y=0:w=1280:h=720:qoffset=0.1")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF, "-vf", vf] + BASE + \
              ["-maxrate", "2500k", "-bufsize", "2500k"] + GOP + ["-an", out]
    elif name == "L_roi_text_only":
        vf = "addroi=x=60:y=470:w=1160:h=180:qoffset=-0.1"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF, "-vf", vf] + BASE + \
              ["-maxrate", "2500k", "-bufsize", "2500k"] + GOP + ["-an", out]
    else:
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF] + ENCODES[name] + ["-an", out]
    return run(cmd)

def measure(name, out, dt):
    p = probe(out)
    kf = keyframes(out)
    psnr, ssim, after, psnr_text, after_text = quality(REF, out, name)
    size = os.path.getsize(out)
    return {"bitrate_kbps": round(size * 8 / DUR_S / 1000, 1),
            "size_kb": round(size / 1024, 1),
            "encode_fps": round(N / dt, 1), "encode_s": round(dt, 1),
            "psnr_avg": psnr, "ssim_all": ssim,
            "psnr_text_band": psnr_text, "psnr_text_after_take": after_text,
            "psnr_after_take": after, "keyframes": kf}

def main():
    assert os.path.exists(REF), "source_lossless.mkv manquante — lancer bench.py d'abord"
    only = sys.argv[1:] or list(ENCODES)
    results = {}
    # Mesure bande texte sur les sorties A/B existantes (sans ré-encoder)
    for name in ["A_obs_stock_x264_cbr", "B_take_aware_x264_cbr"]:
        out = os.path.join(ROOT, "out", name + ".mkv")
        if os.path.exists(out):
            psnr, ssim, after, psnr_text, after_text = quality(REF, out, name)
            results[name + "_textband_only"] = {
                "psnr_avg": psnr, "ssim_all": ssim,
                "psnr_text_band": psnr_text, "psnr_text_after_take": after_text,
                "psnr_after_take": after}
            print(json.dumps({name + "_textband_only": results[name + "_textband_only"]}, indent=1), flush=True)
    for name in only:
        out = os.path.join(ROOT, "out", name + ".mkv")
        r, dt = encode(name, out)
        if r.returncode != 0:
            print(f"{name}: FAILED {r.stderr[-400:]}")
            results[name] = {"error": r.stderr[-400:]}
            continue
        res = measure(name, out, dt)
        results[name] = res
        print(json.dumps({name: res}, indent=1), flush=True)
    json.dump(results, open(os.path.join(ROOT, "results_phase1.json"), "w"), indent=1)

if __name__ == "__main__":
    main()
