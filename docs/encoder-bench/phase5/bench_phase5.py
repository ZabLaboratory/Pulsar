#!/usr/bin/env python3
"""Pulsar encoder bench — Phase 5, chantier 5 : corpus vraie scène + VMAF (2026-12-09).

But : sortir de la borne supérieure des phases 0-4 (corpus compteur quasi
statique, 2,5 % de pixels changent, 1-10 s, PSNR saturé, pas de VMAF).
Corpus 30 s, 1280x720 @30 fps, 900 frames, 2 Takes (frames 300 et 600) :
  - fond JEU (SYNTHÉTIQUE, documenté) : dégradé + bandes sinusoïdales
    animées + 12 unités mobiles + grain (sigma 4) — texture et mouvement
    continus, pas un fond statique.
  - CAMÉRA PiP 320x180 (SYNTHÉTIQUE, stand-in, pas une vraie webcam) :
    dégradé animé + blob mobile + grain, coin bas-droite (S0/S2) /
    bas-gauche (S1, après Take 1).
  - OVERLAY VISION RÉEL : bande 750x125 (x=60,y=255) extraite telle quelle
    des 60 vraies frames Vision native-burst
    (~/workspace/linux-port-work/linux-port/frames-60/0001..0060.png,
    rendu Solar/Vision lavapipe, scène native-burst, compteur 0001/0512..).
    Une vraie frame par 15 frames de corpus (compteur +2/s, cycle complet
    0001->0060 sur les 30 s, sans rupture de boucle). Le fond sombre de la
    bande est conservé : c'est un panneau overlay, pixels réels intacts.
  - Titres de segment + ticker (SYNTHÉTIQUE, PIL/DejaVu).
  - Take 1 (n=300) : palette jeu bleu->orange, caméra change de coin,
    titre change, sens du mouvement inversé. Take 2 (n=600) : palette
    orange->vert, titre change, direction inversée. Changements francs
    (toute la frame) — contrairement aux Takes phase 1 (~2 % pixels),
    le scenecut a ici une chance de les détecter : c'est le test de M.
Étiquetage : chaque couche est marquée RÉEL ou SYNTHÉTIQUE dans ce fichier,
dans corpus_manifest.json et dans le rapport. Aucune frame synthétique
n'est présentée comme réelle.

Variantes (toutes x264 CBR 2500k, high, yuv420p, 30 fps, 900 fr) :
  A stock        : veryfast zerolatency g60 sc40 (Pulsar actuel)
  B Take-aware   : veryfast g300 sc0 + IDR forcées n=300,600
  M GOP10 sc40   : veryfast g300 sc40 (voie par défaut, scenecut seul)
  H Take+VBV4k   : B + maxrate/bufsize 4000k
  J medium       : H en preset medium
  K ROI combinée : B + addroi texte -0.1 + addroi plein écran +0.1
  L ROI texte    : B + addroi texte -0.1 seul
Bande texte mesurée = crop 750:125:60:255 (le panneau Vision réel, compteur
complet x 65..776 — la bbox 560x120 des pixels qui changent, reprise des
bancs précédents, tronquait les deux zéros fixes de tête).
Métriques : débit, PSNR global + bande texte, SSIM, vitesse, keyframes,
PSNR des 10 frames après chaque Take, % pixels changés du corpus,
VMAF (si ffmpeg avec libvmaf disponible, sinon documenté absent).

Ne touche PAS à bench.py / bench_phase1.py / bench_phase2_gop.py ni à
leurs results_*.json. Sorties : phase5/corpus_lossless.mkv,
phase5/out/P5_*.mkv, phase5/results_phase5.json, phase5/corpus_manifest.json.
"""
import json, os, subprocess, sys, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, N = 1280, 720, 30, 900
TAKES = [300, 600]
P5 = os.path.expanduser("~/workspace/pulsar-encoder/phase5")
OUT = os.path.join(P5, "out")
os.makedirs(OUT, exist_ok=True)
REAL_DIR = os.path.expanduser("~/workspace/linux-port-work/linux-port/frames-60")
REF = os.path.join(P5, "corpus_lossless.mkv")
TEXT_CROP = "crop=750:125:60:255"   # panneau Vision réel, compteur COMPLET
TEXT_ROI = dict(x=60, y=255, w=750, h=125)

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
# palettes par segment : (fond haut, fond bas, accent, sens mouvement)
SEG = [
    dict(top=(14, 42, 66), bot=(8, 18, 30), acc=(0, 180, 255), dir=1,
         title="LIVE — MAP 1  ·  JEU + CAM + OVERLAY VISION"),
    dict(top=(66, 32, 10), bot=(30, 14, 6), acc=(255, 120, 40), dir=-1,
         title="LIVE — MAP 2  ·  TAKE 1  ·  CAM A GAUCHE"),
    dict(top=(10, 58, 26), bot=(6, 26, 12), acc=(90, 255, 140), dir=1,
         title="LIVE — MAP 3  ·  TAKE 2  ·  FINALE"),
]
# unités mobiles : (x0, y0, vx, vy, rayon, couleur) déterministes par segment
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

def make_frame(i):
    s = 0 if i < 300 else (1 if i < 600 else 2)
    seg, t = SEG[s], i / FPS
    top = np.array(seg["top"], dtype=np.float32)
    bot = np.array(seg["bot"], dtype=np.float32)
    g = (YS / H)[..., None]
    base = top * (1 - g) + bot * g
    bands = 18 * np.sin((XS * 0.011 + YS * 0.007) + seg["dir"] * t * 1.6)[..., None]
    bands += 10 * np.sin((XS * 0.004 - YS * 0.009) - seg["dir"] * t * 0.9)[..., None]
    arr = base + bands
    gr = np.random.RandomState(1000 + i)
    arr += gr.normal(0, 4, (H, W, 1)).astype(np.float32)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img)
    # unités mobiles (jeu)
    for (x0, y0, vx, vy, r, col) in UNITS[s]:
        x = (x0 + vx * seg["dir"] * i) % 1180 + 40
        y = (y0 + vy * i) % 480 + 110
        d.ellipse([x - r, y - r, x + r, y + r], fill=col, outline=(255, 255, 255))
        d.rectangle([x - r // 2, y - r // 2, x + r // 2, y + r // 2], fill=(20, 20, 20))
    # barre titre (synthétique)
    d.rectangle([0, 0, W, 56], fill=seg["acc"])
    d.text((24, 12), seg["title"], font=F_TITLE, fill=(10, 16, 22))
    # overlay Vision RÉEL : bande 560x120 de la vraie frame, collée telle quelle
    k = (i // 15) % 60
    panel = Image.fromarray(REAL[k][255:380, 60:810])
    img.paste(panel, (60, 255))
    d.rectangle([60, 255, 810, 380], outline=(255, 255, 255), width=2)
    # caméra PiP SYNTHÉTIQUE 320x180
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
    d.rectangle([cx, cy, cx + 320, cy + 180], outline=seg["acc"], width=3)
    d.text((cx + 10, cy + 8), "CAM (synth.)", font=F_SMALL, fill=(255, 255, 255))
    # ticker bas (synthétique)
    d.rectangle([0, H - 36, W, H], fill=(24, 32, 42))
    tick = "SCORE 12 — 9   ·   " * 12
    off = (i * 6) % 300
    d.text((20 - off, H - 32), tick, font=F_SMALL, fill=seg["acc"])
    return img, np.asarray(img)

def ref_valid():
    if not os.path.exists(REF):
        return False
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=nb_frames",
                        "-of", "csv=p=0", REF], capture_output=True, text=True)
    return r.stdout.strip() == str(N)

def build_corpus():
    if ref_valid():
        print("corpus déjà construit et valide:", REF)
        return REF
    if os.path.exists(REF):
        print("corpus existant invalide/corrompu, reconstruction")
        os.remove(REF)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "ultrafast", "-crf", "0",
           "-pix_fmt", "yuv420p", REF]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    changed12, changed30, prev = [], [], None
    t0 = time.time()
    for i in range(N):
        img, arr = make_frame(i)
        if prev is not None:
            d = np.abs(arr.astype(np.int16) - prev.astype(np.int16)).max(axis=2)
            changed12.append(float((d > 12).mean() * 100))
            changed30.append(float((d > 30).mean() * 100))
        prev = arr
        if i in (0, 300, 600):
            img.save(os.path.join(P5, f"sample_frame_{i:04d}.png"))
        p.stdin.write(img.tobytes())
        if i % 150 == 0:
            print(f"  frame {i}/900 ({time.time()-t0:.0f}s)", flush=True)
    p.stdin.close(); p.wait()
    if p.returncode != 0:
        if os.path.exists(REF):
            os.remove(REF)
        raise RuntimeError("ffmpeg corpus failed")
    stats = {"frames": N, "fps": FPS, "duration_s": 30, "takes": TAKES,
             "changed_pct_thr12_mean": round(sum(changed12) / len(changed12), 2),
             "changed_pct_thr12_median": round(float(np.median(changed12)), 2),
             "changed_pct_thr30_mean": round(sum(changed30) / len(changed30), 2),
             "changed_pct_thr30_median": round(float(np.median(changed30)), 2),
             "changed_pct_thr12_at_takes": {str(t): round(changed12[t - 1], 2) for t in TAKES},
             "changed_pct_thr12_per_segment": {
                 "S0_0_299": round(sum(changed12[0:299]) / 299, 2),
                 "S1_300_599": round(sum(changed12[299:599]) / 300, 2),
                 "S2_600_899": round(sum(changed12[599:]) / 300, 2)},
             "build_s": round(time.time() - t0, 1)}
    json.dump(stats, open(os.path.join(P5, "corpus_stats.json"), "w"), indent=1)
    print(json.dumps(stats, indent=1), flush=True)
    return REF

BASE = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k",
        "-profile:v", "high", "-pix_fmt", "yuv420p"]
GOP_TAKE = ["-g", "300", "-sc_threshold", "0",
            "-force_key_frames", "expr:eq(n,300)+eq(n,600)", "-forced-idr", "1"]
ENCODES = {
    "P5_A_stock": BASE + ["-g", "60", "-sc_threshold", "40"],
    "P5_B_take_aware": BASE + GOP_TAKE,
    "P5_M_gop10_sc40": BASE + ["-g", "300", "-sc_threshold", "40"],
    "P5_H_take_vbv4k": ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-b:v", "2500k", "-maxrate", "4000k", "-bufsize", "4000k",
        "-profile:v", "high", "-pix_fmt", "yuv420p"] + GOP_TAKE,
    "P5_J_take_vbv4k_medium": ["-c:v", "libx264", "-preset", "medium", "-tune", "zerolatency",
        "-b:v", "2500k", "-maxrate", "4000k", "-bufsize", "4000k",
        "-profile:v", "high", "-pix_fmt", "yuv420p"] + GOP_TAKE,
    "P5_K_roi_combined": None,
    "P5_L_roi_text_only": None,
}

def encode(name, out):
    r = TEXT_ROI
    if name == "P5_K_roi_combined":
        vf = (f"addroi=x={r['x']}:y={r['y']}:w={r['w']}:h={r['h']}:qoffset=-0.1,"
              f"addroi=x=0:y=0:w=1280:h=720:qoffset=0.1")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF, "-vf", vf] + BASE + GOP_TAKE + ["-an", out]
    elif name == "P5_L_roi_text_only":
        vf = f"addroi=x={r['x']}:y={r['y']}:w={r['w']}:h={r['h']}:qoffset=-0.1"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF, "-vf", vf] + BASE + GOP_TAKE + ["-an", out]
    else:
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", REF] + ENCODES[name] + ["-an", out]
    return b1.run(cmd)

def main():
    build_corpus()
    only = sys.argv[1:] or list(ENCODES)
    results = {}
    if os.path.exists(os.path.join(P5, "results_phase5.json")):
        results = json.load(open(os.path.join(P5, "results_phase5.json")))
    for name in only:
        out = os.path.join(OUT, name + ".mkv")
        r, dt = encode(name, out)
        if r.returncode != 0:
            print(f"{name}: FAILED {r.stderr[-400:]}", flush=True)
            results[name] = {"error": r.stderr[-400:]}
            continue
        res = b1.measure(name, out, dt)
        res["log_prefix"] = "psnr_phase1_"  # quality() écrit psnr_phase1_<tag>.log
        results[name] = res
        print(json.dumps({name: res}, indent=1), flush=True)
        json.dump(results, open(os.path.join(P5, "results_phase5.json"), "w"), indent=1)
    json.dump(results, open(os.path.join(P5, "results_phase5.json"), "w"), indent=1)

if __name__ == "__main__":
    main()
