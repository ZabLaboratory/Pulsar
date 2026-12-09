#!/usr/bin/env python3
"""Pulsar objectif 2, Phase 7, chantier 5 — Corpus v3 à fond réel (2026-12-09).

But : sortir du fond « jeu » synthétique v2 (Phase 5) pour tester si les
gains ROI (+8,84 dB K, +4,31 dB L sur v2) et l'alignement scenecut (M = B,
keyframes 0, 300, 600) tiennent sur un fond nettement plus dur.
Corpus 30 s, 1280x720 @30 fps, 900 frames, 2 Takes (frames 300 et 600) :
  - fond TESTSRC2 (RÉEL — signal de test broadcast standard, source lavfi
    ffmpeg, 30 s continues, pas un modèle numpy) : mires couleur, cercle
    mobile, damier haute fréquence, ligne diagonale balayante, timecode.
    Sondé avant construction (3 s, 720p30, veryfast CRF 23) : 2 691 kbps
    contre 1 294 kbps pour le corpus v2 (x2,1) — le fond v3 coûte deux fois
    plus de bits à qualité égale. Une vraie capture de jeu exigerait le PC
    (pas faisable ici) — testsrc2 est le repli nommé par la mission.
  - durcissement (SYNTHÉTIQUE, repris de v2, étiqueté) : grain sigma 8
    (v2 : sigma 4), 12 unités mobiles, bandes sinusoïdales animées.
  - CAMÉRA PiP 320x180 (SYNTHÉTIQUE, stand-in, identique v2).
  - OVERLAY VISION RÉEL : bande 750x125 (x=60,y=255) extraite telle quelle
    des 60 vraies frames Vision
    (~/workspace/goals/banc-de-test-isol-solar-vision-zabrender/files/
    bench/linux-port/frames/frames-60/0001..0060.png — md5 identique au
    chemin v2 ~/workspace/linux-port-work/linux-port/frames-60).
    Une vraie frame par 15 frames de corpus (compteur +2/s, cycle complet
    0001->0060 sur les 30 s, sans rupture de boucle).
  - Titres de segment + ticker (SYNTHÉTIQUES, identiques v2).
  - Take 1 (n=300) : fond testsrc2 miroir horizontal + canaux inversés,
    caméra change de coin, titre change. Take 2 (n=600) : miroir vertical
    + permutation R<->G, titre change. Changements francs (toute la frame).
Géométrie texte / ROI STRICTEMENT identique à v2 (crop 750:125:60:255,
ROI x=60 y=255 w=750 h=125) : la seule variable v2 -> v3 est le fond.

Variantes (toutes x264 CBR 2500k, high, yuv420p, 30 fps, 900 fr — options
EXACTES de la Phase 5) :
  A stock      : veryfast zerolatency g60 sc40 (Pulsar actuel)
  B Take-aware : veryfast g300 sc0 + IDR forcées n=300,600
  M GOP10 sc40 : veryfast g300 sc40 (voie par défaut, scenecut seul)
  K ROI combinée : B + addroi texte -0.1 + addroi plein écran +0.1
  L ROI texte    : B + addroi texte -0.1 seul
(H VBV 4000k et J medium NON repris : abandonnés en Phase 5, gains évaporés.)
Métriques : débit, PSNR global + bande texte, SSIM, vitesse, keyframes,
PSNR des 10 frames après chaque Take, % pixels changés du corpus,
dureté (CRF 23 3 s, gradient/laplacien), VMAF (measure_vmaf_v3.py).

Ne touche PAS à phase5/ ni à bench.py / bench_phase1.py / bench_phase2_gop.py.
Sorties : phase7/corpus_v3_lossless.mkv (NON poussé), phase7/out/P7V3_*.mkv
(NON poussés), phase7/results_phase7_corpus_v3.json,
phase7/corpus_v3_stats.json, phase7/corpus_v3_manifest.json.
"""
import hashlib
import json, os, subprocess, sys, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, N = 1280, 720, 30, 900
TAKES = [300, 600]
P7 = os.path.expanduser("~/workspace/pulsar-encoder/phase7")
OUT = os.path.join(P7, "out")
os.makedirs(OUT, exist_ok=True)
REAL_DIR = os.path.expanduser(
    "~/workspace/goals/banc-de-test-isol-solar-vision-zabrender/files/"
    "bench/linux-port/frames/frames-60")
REF = os.path.join(P7, "corpus_v3_lossless.mkv")
TEXT_CROP = "crop=750:125:60:255"   # panneau Vision réel, compteur COMPLET
TEXT_ROI = dict(x=60, y=255, w=750, h=125)
GRAIN_SIGMA = 8  # v2 : 4

sys.path.insert(0, os.path.expanduser("~/workspace/pulsar-encoder/bench"))
import bench_phase1 as b1
b1.N, b1.DUR_S, b1.TAKES = N, 30, TAKES
b1.TEXT_CROP = TEXT_CROP
b1.REF = REF

def font(sz):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
        if os.path.exists(p):
            return ImageFont.truetype(p, sz)
    return ImageFont.load_default()

F_TITLE, F_SMALL = font(30), font(20)
SEG = [
    dict(title="LIVE — MAP 1  ·  TESTSRC2 + CAM + OVERLAY VISION", dir=1),
    dict(title="LIVE — MAP 2  ·  TAKE 1  ·  CAM A GAUCHE", dir=-1),
    dict(title="LIVE — MAP 3  ·  TAKE 2  ·  FINALE", dir=1),
]
UNITS = []
rng = np.random.RandomState(42)
for s in range(3):
    us = []
    for _ in range(12):
        us.append((int(rng.randint(60, 1100)), int(rng.randint(120, 560)),
                   float(rng.uniform(2, 6)) * (1 if rng.rand() > .5 else -1),
                   float(rng.uniform(1, 3)) * (1 if rng.rand() > .5 else -1),
                   int(rng.randint(14, 42)),
                   tuple(int(c) for c in rng.randint(90, 255, 3))))
    UNITS.append(us)

XS, YS = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
REAL = [np.asarray(Image.open(os.path.join(REAL_DIR, f"{k:04d}.png")).convert("RGB"))
        for k in range(1, 61)]

def seg_transform(bg, s):
    """Coupe franche au Take : le fond testsrc2 change de miroir/permutation."""
    if s == 0:
        return bg
    if s == 1:
        return np.ascontiguousarray(bg[:, ::-1, ::-1])  # miroir H + BGR
    return np.ascontiguousarray(bg[::-1, :, [1, 0, 2]])  # miroir V + R<->G

def make_frame(i, bg):
    s = 0 if i < 300 else (1 if i < 600 else 2)
    seg, t = SEG[s], i / FPS
    arr = seg_transform(bg, s).astype(np.float32)
    # bandes sinusoïdales animées (reprises v2) + grain sigma 8
    arr += 18 * np.sin((XS * 0.011 + YS * 0.007) + seg["dir"] * t * 1.6)[..., None]
    arr += 10 * np.sin((XS * 0.004 - YS * 0.009) - seg["dir"] * t * 0.9)[..., None]
    gr = np.random.RandomState(1000 + i)
    arr += gr.normal(0, GRAIN_SIGMA, (H, W, 1)).astype(np.float32)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img)
    # unités mobiles (jeu, reprises v2)
    for (x0, y0, vx, vy, r, col) in UNITS[s]:
        x = (x0 + vx * seg["dir"] * i) % 1180 + 40
        y = (y0 + vy * i) % 480 + 110
        d.ellipse([x - r, y - r, x + r, y + r], fill=col, outline=(255, 255, 255))
        d.rectangle([x - r // 2, y - r // 2, x + r // 2, y + r // 2], fill=(20, 20, 20))
    # barre titre (synthétique)
    d.rectangle([0, 0, W, 56], fill=(0, 180, 255) if s == 0 else
                ((255, 120, 40) if s == 1 else (90, 255, 140)))
    d.text((24, 12), seg["title"], font=F_TITLE, fill=(10, 16, 22))
    # overlay Vision RÉEL : bande 750x125 de la vraie frame, collée telle quelle
    k = (i // 15) % 60
    panel = Image.fromarray(REAL[k][255:380, 60:810])
    img.paste(panel, (60, 255))
    d.rectangle([60, 255, 810, 380], outline=(255, 255, 255), width=2)
    # caméra PiP SYNTHÉTIQUE 320x180 (identique v2)
    cx = 928 if s != 1 else 32
    cy = 500
    cam = np.zeros((180, 320, 3), dtype=np.float32)
    cyv, cxv = np.meshgrid(np.arange(180, dtype=np.float32), np.arange(320, dtype=np.float32), indexing="ij")
    cam[..., 0] = 120 + 60 * np.sin((cxv * 0.02 + t * 2.0))
    cam[..., 1] = 90 + 50 * np.sin((cyv * 0.03 - t * 1.5))
    cam[..., 2] = 110 + 40 * np.cos((cxv + cyv) * 0.015 + t)
    bx, by = 160 + 60 * np.sin(t * 1.2), 90 + 35 * np.cos(t * 0.9)
    rr = ((cxv - bx) ** 2 + (cyv - by) ** 2)
    cam[rr < 45 ** 2] = [235, 200, 170]
    cam += np.random.RandomState(2000 + i).normal(0, 5, (180, 320, 1))
    img.paste(Image.fromarray(np.clip(cam, 0, 255).astype(np.uint8), "RGB"), (cx, cy))
    d.rectangle([cx, cy, cx + 320, cy + 180], outline=(0, 180, 255), width=3)
    d.text((cx + 10, cy + 8), "CAM (synth.)", font=F_SMALL, fill=(255, 255, 255))
    # ticker bas (synthétique)
    d.rectangle([0, H - 36, W, H], fill=(24, 32, 42))
    tick = "SCORE 12 — 9   ·   " * 12
    off = (i * 6) % 300
    d.text((20 - off, H - 32), tick, font=F_SMALL, fill=(0, 180, 255))
    return img, np.asarray(img)

def ref_valid():
    if not os.path.exists(REF):
        return False
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=nb_frames",
                        "-of", "csv=p=0", REF], capture_output=True, text=True)
    return r.stdout.strip() == str(N)

def spatial_stats(arr):
    """Dureté spatiale : gradient moyen + laplacien moyen (canal Y approx = R)."""
    g = arr[..., 0].astype(np.float32)
    gx = np.abs(np.diff(g, axis=1)).mean()
    gy = np.abs(np.diff(g, axis=0)).mean()
    lap = np.abs(g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1]
                 - g[1:-1, :-2] - g[1:-1, 2:]).mean()
    return round(float((gx + gy) / 2), 2), round(float(lap), 2)

def build_corpus():
    if ref_valid():
        print("corpus déjà construit et valide:", REF)
        return REF
    if os.path.exists(REF):
        print("corpus existant invalide/corrompu, reconstruction")
        os.remove(REF)
    src = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-f", "lavfi",
         "-i", f"testsrc2=size={W}x{H}:rate={FPS}",
         "-t", "30", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE)
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-preset", "ultrafast", "-crf", "0",
         "-pix_fmt", "yuv420p", REF], stdin=subprocess.PIPE)
    changed12, changed30, prev = [], [], None
    grads, laps = [], []
    t0 = time.time()
    for i in range(N):
        buf = src.stdout.read(W * H * 3)
        if len(buf) < W * H * 3:
            raise RuntimeError(f"testsrc2: frame {i} tronquée "
                               f"({len(buf)} o lus)")
        bg = np.frombuffer(buf, dtype=np.uint8).reshape(H, W, 3)
        img, arr = make_frame(i, bg)
        if prev is not None:
            d = np.abs(arr.astype(np.int16) - prev.astype(np.int16)).max(axis=2)
            changed12.append(float((d > 12).mean() * 100))
            changed30.append(float((d > 30).mean() * 100))
        prev = arr
        if i in (0, 300, 600):
            img.save(os.path.join(P7, f"sample_v3_frame_{i:04d}.png"))
            g, l = spatial_stats(arr)
            grads.append(g)
            laps.append(l)
        enc.stdin.write(img.tobytes())
        if i % 150 == 0:
            print(f"  frame {i}/900 ({time.time()-t0:.0f}s)", flush=True)
    enc.stdin.close()
    enc.wait()
    src.wait()
    if enc.returncode != 0:
        if os.path.exists(REF):
            os.remove(REF)
        raise RuntimeError("ffmpeg corpus failed")
    stats = {"frames": N, "fps": FPS, "duration_s": 30, "takes": TAKES,
             "background": "testsrc2 30 s (lavfi, réel) + grain sigma 8 + "
                           "12 unités mobiles + bandes sinusoïdales (synth.)",
             "changed_pct_thr12_mean": round(sum(changed12) / len(changed12), 2),
             "changed_pct_thr12_median": round(float(np.median(changed12)), 2),
             "changed_pct_thr30_mean": round(sum(changed30) / len(changed30), 2),
             "changed_pct_thr30_median": round(float(np.median(changed30)), 2),
             "changed_pct_thr12_at_takes": {str(t): round(changed12[t - 1], 2) for t in TAKES},
             "changed_pct_thr12_per_segment": {
                 "S0_0_299": round(sum(changed12[0:299]) / 299, 2),
                 "S1_300_599": round(sum(changed12[299:599]) / 300, 2),
                 "S2_600_899": round(sum(changed12[599:]) / 300, 2)},
             "grad_mean_samples_0_300_600": grads,
             "laplacian_mean_samples_0_300_600": laps,
             "build_s": round(time.time() - t0, 1)}
    json.dump(stats, open(os.path.join(P7, "corpus_v3_stats.json"), "w"), indent=1)
    print(json.dumps(stats, indent=1), flush=True)
    return REF

BASE = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k",
        "-profile:v", "high", "-pix_fmt", "yuv420p"]
GOP_TAKE = ["-g", "300", "-sc_threshold", "0",
            "-force_key_frames", "expr:eq(n,300)+eq(n,600)", "-forced-idr", "1"]
ENCODES = {
    "P7V3_A_stock": BASE + ["-g", "60", "-sc_threshold", "40"],
    "P7V3_B_take_aware": BASE + GOP_TAKE,
    "P7V3_M_gop10_sc40": BASE + ["-g", "300", "-sc_threshold", "40"],
    "P7V3_K_roi_combined": None,
    "P7V3_L_roi_text_only": None,
}

def encode(name, out):
    r = TEXT_ROI
    if name == "P7V3_K_roi_combined":
        vf = (f"addroi=x={r['x']}:y={r['y']}:w={r['w']}:h={r['h']}:qoffset=-0.1,"
              f"addroi=x=0:y=0:w=1280:h=720:qoffset=0.1")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF, "-vf", vf] + BASE + GOP_TAKE + ["-an", out]
    elif name == "P7V3_L_roi_text_only":
        vf = f"addroi=x={r['x']}:y={r['y']}:w={r['w']}:h={r['h']}:qoffset=-0.1"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF, "-vf", vf] + BASE + GOP_TAKE + ["-an", out]
    else:
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF] + ENCODES[name] + ["-an", out]
    return b1.run(cmd)

def hardness_crf23():
    """Dureté en bits : 3 premières secondes du corpus v3 à CRF 23 veryfast
    (même méthode que la sonde v2/testsrc2 : v2 = 1 294 kbps, testsrc2 seul
    = 2 691 kbps)."""
    tmp = os.path.join(P7, "out", "_v3_crf23_3s.mkv")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", REF, "-t", "3",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                        "-pix_fmt", "yuv420p", tmp], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    kbps = round(os.path.getsize(tmp) * 8 / 3 / 1000)
    os.remove(tmp)
    return kbps

def main():
    build_corpus()
    only = sys.argv[1:] or list(ENCODES)
    results = {}
    rp = os.path.join(P7, "results_phase7_corpus_v3.json")
    if os.path.exists(rp):
        results = json.load(open(rp))
    for name in only:
        out = os.path.join(OUT, name + ".mkv")
        r, dt = encode(name, out)
        if r.returncode != 0:
            print(f"{name}: FAILED {r.stderr[-400:]}", flush=True)
            results[name] = {"error": r.stderr[-400:]}
            continue
        res = b1.measure(name, out, dt)
        res["log_prefix"] = "psnr_phase1_"
        results[name] = res
        print(json.dumps({name: res}, indent=1), flush=True)
        json.dump(results, open(rp, "w"), indent=1)
    crf = hardness_crf23()
    print("dureté CRF23 3 s (v3):", crf, "kbps (v2: 1294, testsrc2 seul: 2691)")
    stats = json.load(open(os.path.join(P7, "corpus_v3_stats.json")))
    stats["hardness_crf23_3s_kbps"] = crf
    json.dump(stats, open(os.path.join(P7, "corpus_v3_stats.json"), "w"), indent=1)
    # manifest (sha256 référence + encodes)
    man = {"corpus": "pulsar-phase7-corpus-v3",
           "date": "2026-12-09",
           "format": {"width": 1280, "height": 720, "fps": 30, "frames": 900,
                      "duration_s": 30, "takes_frames": [300, 600],
                      "takes_s": [10, 20]},
           "reference_file": "corpus_v3_lossless.mkv",
           "reference": {"size_bytes": os.path.getsize(REF),
                         "sha256": hashlib.sha256(open(REF, "rb").read()).hexdigest(),
                         "codec": "libx264 crf 0 ultrafast, yuv420p"},
           "layers": [
               {"name": "fond testsrc2", "source": "RÉEL",
                "detail": "signal de test broadcast standard ffmpeg lavfi, "
                          "30 s continues ; miroir H + BGR (S1), miroir V + "
                          "R<->G (S2) aux Takes"},
               {"name": "grain + unités + bandes", "source": "SYNTHÉTIQUE",
                "detail": "grain sigma 8 (v2 : 4), 12 unités mobiles, bandes "
                          "sinusoïdales — repris de v2"},
               {"name": "caméra PiP 320x180", "source": "SYNTHÉTIQUE (stand-in)",
                "detail": "identique v2, bas-droite (S0/S2), bas-gauche (S1)"},
               {"name": "overlay compteur Vision",
                "source": "RÉEL — vraies frames Solar/Vision",
                "detail": "bande 750x125 (x=60, y=255), frames-60 du goal, "
                          "une vraie frame par 15 frames de corpus"},
               {"name": "titres + ticker", "source": "SYNTHÉTIQUE",
                "detail": "PIL / DejaVu Sans Bold, identique v2"}],
           "variants": list(ENCODES),
           "encodes_sha256": {}}
    for name in ENCODES:
        p = os.path.join(OUT, name + ".mkv")
        if os.path.exists(p):
            man["encodes_sha256"][name] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    json.dump(man, open(os.path.join(P7, "corpus_v3_manifest.json"), "w"), indent=1)
    json.dump(results, open(rp, "w"), indent=1)

if __name__ == "__main__":
    main()
