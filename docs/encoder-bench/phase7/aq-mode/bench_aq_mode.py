#!/usr/bin/env python3
"""Banc A/B aq-mode 3 vs defaut — Pulsar Phase 7, chantier 4 (2026-12-09).

Deux paires, memes conditions que les mesures d'origine, une seule variable
(aq-mode 3) :

  Paire R — recherche initiale (recherche §5.1, variantes B vs F) :
    source  : vision-144fps/pulsar-encoder/work/src720.mkv (720p60, 5 s, 300 fr)
    encodage: veryfast zerolatency high, CBR 6000k (minrate/maxrate/bufsize
              6000k), GOP 10 s (-g 600), scenecut 40, -r 60
    metriques (methode recherche) : PSNR AGREGE (moyenne des mse_avg ->
              10*log10(65025/mse)), PSNR min par frame, PSNR texte agrege
              (crop 560:120:248:256), SSIM moyen (All), I-frames, ips.
    Reference historique : B 3449,2 kbps / 64,20 dB / texte 54,52 ;
              F 3891,2 kbps (+12,6 %) / 67,18 dB / texte 56,84 (+2,31).
  Paire V2 — corpus reel 30 s Phase 5 (corpus_lossless.mkv, 720p30, 900 fr) :
    encodage: identique a la variante M Phase 5 (BASE CBR 2500k
              minrate/maxrate/bufsize 2500k, veryfast zerolatency high,
              -g 300 -sc_threshold 40) +/- aq-mode 3
    metriques (methode Phase 5, bench_phase1) : PSNR MOYENNE PAR FRAME
              (pas l'agrege recherche — ne pas comparer entre methodes, cf.
              SYNTHESE §9 D1), PSNR texte (crop 750:125:60:255), SSIM,
              PSNR apres Takes 300/600, keyframes, ips.
  VMAF (supplementaire, les deux paires) : ffmpeg statique 7.0.2 +
    modele vmaf_v0.6.1, comparatif entre variantes seulement (modele
    calibre 1080p applique a du 720p, meme reserve que Phase 5).

Ne touche PAS aux benches ni aux resultats des phases 1-5.
Sorties : out/*.mkv, out/metrics_*.log, results_aq_mode.json (+ VMAF dedans).
Usage : python3 bench_aq_mode.py [--skip-vmaf] [--skip-R] [--skip-V2]
"""
import json, math, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
FF = "ffmpeg"
FF_STATIC = os.path.expanduser("~/workspace/pulsar-encoder/phase5/ffmpeg-7.0.2-amd64-static/ffmpeg")
MODEL = os.path.expanduser("~/workspace/pulsar-encoder/phase5/ffmpeg-7.0.2-amd64-static/model/vmaf_v0.6.1.json")
SRC_R = os.path.expanduser("~/workspace/vision-144fps/pulsar-encoder/work/src720.mkv")
SRC_V2 = os.path.expanduser("~/workspace/pulsar-encoder/phase5/corpus_lossless.mkv")
CROP_R = "crop=560:120:248:256"

sys.path.insert(0, os.path.expanduser("~/workspace/pulsar-encoder/bench"))
import bench_phase1 as b1
b1.N, b1.DUR_S, b1.TAKES = 900, 30, [300, 600]
b1.TEXT_CROP = "crop=750:125:60:255"
b1.REF = SRC_V2


def run(cmd, timeout=3600):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r, time.time() - t0


def psnr_agg(log):
    """Methode recherche : moyenne des mse_avg -> PSNR agrege + min psnr_avg."""
    mses, mins = [], None
    for line in open(log):
        m = re.search(r"mse_avg:([\d.e+-]+)", line)
        p = re.search(r"psnr_avg:([\d.]+)", line)
        if m:
            mses.append(float(m.group(1)))
        if p:
            v = float(p.group(1))
            mins = v if mins is None or v < mins else mins
    if not mses:
        return None, None
    mean = sum(mses) / len(mses)
    agg = round(10 * math.log10(65025 / mean), 2) if mean > 0 else float("inf")
    return agg, mins


def ssim_avg(log):
    vals = []
    for line in open(log):
        m = re.search(r"All:([\d.]+)", line)
        if m:
            vals.append(float(m.group(1)))
    return round(sum(vals) / len(vals), 6) if vals else None


def keyframes(path):
    r, _ = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "frame=key_frame", "-of", "csv=p=0", path])
    return [i for i, line in enumerate(r.stdout.strip().split("\n"))
            if line.strip().rstrip(",") == "1"]


def quality_research(ref, enc, tag, fps=60):
    """PSNR/SSIM methode recherche initiale (agreges), filtre fps/settb AVTB."""
    base = os.path.join(OUT, f"metrics_{tag}")
    fc = (f"[0:v]fps={fps},settb=AVTB,format=yuv420p,split=3[v0a][v0b][v0c];"
          f"[1:v]fps={fps},settb=AVTB,format=yuv420p,split=3[v1a][v1b][v1c];"
          f"[v0a][v1a]psnr=stats_file={base}.psnr.log[psnr];"
          f"[v0b][v1b]ssim=stats_file={base}.ssim.log[ssim];"
          f"[v0c]{CROP_R}[c0];[v1c]{CROP_R}[c1];"
          f"[c0][c1]psnr=stats_file={base}.textpsnr.log[text]")
    r, _ = run([FF, "-v", "info", "-i", ref, "-i", enc, "-filter_complex", fc,
                "-map", "[psnr]", "-map", "[ssim]", "-map", "[text]",
                "-f", "null", "-"])
    psnr, psnr_min = psnr_agg(base + ".psnr.log")
    tpsnr, tpsnr_min = psnr_agg(base + ".textpsnr.log")
    return {"psnr_agg": psnr, "psnr_min": psnr_min,
            "psnr_text_agg": tpsnr, "psnr_text_min": tpsnr_min,
            "ssim_all": ssim_avg(base + ".ssim.log")}


def vmaf(ref, enc, tag, n_frames):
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
    return {"vmaf_mean": round(d["pooled_metrics"]["vmaf"]["mean"], 2),
            "vmaf_min": round(d["pooled_metrics"]["vmaf"]["min"], 2),
            "vmaf_p1": round(sorted(frames)[len(frames) // 100], 2),
            "model": "vmaf_v0.6.1", "n_frames": len(frames)}


def encode_r(name, aq):
    out = os.path.join(OUT, name + ".mkv")
    args = ["-r", "60", "-preset", "veryfast", "-tune", "zerolatency",
            "-profile:v", "high", "-b:v", "6000k", "-minrate", "6000k",
            "-maxrate", "6000k", "-bufsize", "6000k", "-g", "600",
            "-sc_threshold", "40"]
    if aq:
        args += ["-aq-mode", "3"]
    r, dt = run([FF, "-y", "-v", "error", "-i", SRC_R, "-an",
                 "-c:v", "libx264"] + args + [out])
    if r.returncode != 0:
        return {"error": r.stderr[-400:]}
    size = os.path.getsize(out)
    res = {"bitrate_kbps": round(size * 8 / 5 / 1000, 1),
           "encode_fps": round(300 / dt, 1), "encode_s": round(dt, 1),
           "keyframes": keyframes(out)}
    res.update(quality_research(SRC_R, out, name))
    return res


def encode_v2(name, aq):
    out = os.path.join(OUT, name + ".mkv")
    args = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
            "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k",
            "-profile:v", "high", "-pix_fmt", "yuv420p",
            "-g", "300", "-sc_threshold", "40"]
    if aq:
        args += ["-aq-mode", "3"]
    r, dt = run([FF, "-y", "-v", "error", "-i", SRC_V2] + args + ["-an", out])
    if r.returncode != 0:
        return {"error": r.stderr[-400:]}
    res = b1.measure(name, out, dt)
    res["keyframes"] = keyframes(out)
    return res


def main():
    skip_vmaf = "--skip-vmaf" in sys.argv
    results = {}
    if os.path.exists(os.path.join(HERE, "results_aq_mode.json")):
        results = json.load(open(os.path.join(HERE, "results_aq_mode.json")))
    if "--skip-R" not in sys.argv:
        for name, aq in [("R-B_aqdefaut", False), ("R-F_aqmode3", True)]:
            print(f"{name}: encodage...", flush=True)
            res = encode_r(name, aq)
            res["variant"] = ("B recherche (CBR 6000k, GOP 10s, sc40, aq defaut)"
                              if not aq else
                              "F recherche + aq-mode 3")
            res["method"] = "recherche-agrege (mse_avg)"
            results[name] = res
            print(json.dumps({name: res}, indent=1), flush=True)
    if "--skip-V2" not in sys.argv:
        for name, aq in [("V2-AQ0_defaut", False), ("V2-AQ3_aqmode3", True)]:
            print(f"{name}: encodage...", flush=True)
            res = encode_v2(name, aq)
            res["variant"] = ("M Phase 5 (CBR 2500k, GOP 10s, sc40, aq defaut)"
                              if not aq else
                              "M Phase 5 + aq-mode 3")
            res["method"] = "phase5-moyenne-par-frame"
            results[name] = res
            print(json.dumps({name: res}, indent=1), flush=True)
    if not skip_vmaf:
        for name, ref, n in [("R-B_aqdefaut", SRC_R, 300), ("R-F_aqmode3", SRC_R, 300),
                             ("V2-AQ0_defaut", SRC_V2, 900), ("V2-AQ3_aqmode3", SRC_V2, 900)]:
            if name in results and "error" not in results[name]:
                print(f"{name}: VMAF...", flush=True)
                results[name].update(vmaf(ref, os.path.join(OUT, name + ".mkv"), name, n))
                print(json.dumps({name: results[name].get("vmaf_mean")}, indent=1), flush=True)
    json.dump(results, open(os.path.join(HERE, "results_aq_mode.json"), "w"), indent=1)
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
