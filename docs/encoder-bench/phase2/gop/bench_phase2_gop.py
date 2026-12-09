#!/usr/bin/env python3
"""Pulsar encoder bench — Phase 2, chantier GOP long + scenecut (2026-12-09),
objectif 2. Ne touche PAS à bench_phase1.py ni à results_phase1.json.

Question : la voie par défaut, zéro code Pulsar — PULSAR_VIDEO_KEYINT_SEC=10,
scenecut actif par défaut (seuil 40, jamais réglé par Pulsar) — met-elle
vraiment des IDR sur les Takes 75/150/225, sans forçage ?
Contexte : la phase 1 (H/I/J/K/L) forçait les IDR (-force_key_frames) avec
scenecut DÉSACTIVÉ (-sc_threshold 0). Ici, aucun forçage : c'est le scenecut
seul qui doit détecter les coupes. Le banc 2026-12-08 §5.3 (J/K/L, cut720)
l'avait vu faire sur une coupe franche (scène A -> testsrc2) ; la source
phase 1 a des Takes plus subtils (couleur d'accent + titre + mise en page).

Variantes (toutes : libx264 veryfast, tune zerolatency, CBR 2500k, high,
720p30, source_lossless.mkv, 300 frames, Takes 75/150/225) :
  M_gop10_sc40       voie par défaut exacte : -g 300 -sc_threshold 40,
                     pas de maxrate/bufsize (Pulsar ne règle pas buffer_size ;
                     obs-x264 use_bufsize=false -> buffer = bitrate).
  N_gop10_sc40_vbv4k M + réserve VBV 4000k (comme H) : la réserve aide-t-elle
                     une IDR détectée par scenecut comme elle aidait l'IDR
                     forcée ?
  O_gop10_sc0        contrôle : GOP 10 s, scenecut 0, sans forçage.
                     Attendu : keyframes [0] seulement. Prouve que c'est
                     bien le scenecut qui insère les IDR si M les met.
Métriques identiques à la phase 1 (moyennes par frame) : débit, PSNR global
et bande texte, PSNR des 10 frames après chaque Take, keyframes, vitesse.
Comparaisons : A stock, B Take-aware forcé (results_phase1.json).

Sorties : out/M_*.mkv etc. + results_phase2_gop.json (+ logs psnr_phase2_*).
"""
import json, os, sys

ROOT = os.path.expanduser("~/workspace/pulsar-encoder/bench")
sys.path.insert(0, ROOT)
import bench_phase1 as b1  # réutilise run/probe/keyframes/quality/measure

BASE = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-b:v", "2500k", "-profile:v", "high", "-pix_fmt", "yuv420p"]

ENCODES = {
    # M : voie par défaut exacte (KEYINT_SEC=10, scenecut 40 implicite, explicité ici)
    "M_gop10_sc40": BASE + ["-g", "300", "-sc_threshold", "40"],
    # N : M + réserve VBV 4000k (même réserve que H)
    "N_gop10_sc40_vbv4k": BASE + ["-maxrate", "4000k", "-bufsize", "4000k",
                                  "-g", "300", "-sc_threshold", "40"],
    # O : contrôle, scenecut désactivé
    "O_gop10_sc0": BASE + ["-g", "300", "-sc_threshold", "0"],
}

def encode(name, out):
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", b1.REF] + ENCODES[name] + ["-an", out]
    return b1.run(cmd)

def main():
    assert os.path.exists(b1.REF), "source_lossless.mkv manquante"
    only = sys.argv[1:] or list(ENCODES)
    results = {}
    for name in only:
        out = os.path.join(ROOT, "out", name + ".mkv")
        r, dt = encode(name, out)
        if r.returncode != 0:
            print(f"{name}: FAILED {r.stderr[-400:]}")
            results[name] = {"error": r.stderr[-400:]}
            continue
        # mesure avec les tags phase2 (logs psnr_phase2_* via monkey-patch du préfixe)
        # bench_phase1.quality écrit psnr_phase1_<tag>.log ; on accepte ce préfixe
        # mais on renomme le tag pour tracer la phase : on appelle measure() tel quel.
        res = b1.measure(name, out, dt)
        results[name] = res
        print(json.dumps({name: res}, indent=1), flush=True)
    json.dump(results, open(os.path.join(ROOT, "results_phase2_gop.json"), "w"), indent=1)

if __name__ == "__main__":
    main()
