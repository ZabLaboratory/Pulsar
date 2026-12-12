#!/usr/bin/env python3
"""Pulsar encoder bench — Phase 3, chantier GOP 10 s (2026-12-09), objectif 2.

Re-valide le banc phase 2 (M/N/O) et quantifie le piege corrige :
  M_gop10_sc40       GOP 10 s + scenecut 40 (voie par defaut, re-run phase 2)
  N_gop10_sc40_vbv4k M + reserve VBV 4000k (re-run, abandonnee en phase 2)
  O_gop10_sc0        GOP 10 s, scenecut 0 (controle, re-run)
  Q_trap_gop2_sc40   SIMULATION DU PIEGE : GOP 2 s + scenecut 40, soit ce que
                     produisait reellement le repli applyX264Defaults quand
                     PULSAR_VIDEO_KEYINT_SEC=10 etait ignore (keyint_sec=2
                     en dur). Q doit etre ~= A (stock) : c'est le cout du
                     piege, ~+10 % de debit vs M, et la preuve que le repli
                     ne faisait pas ce que l'operateur demandait.

Toutes : libx264 veryfast, tune zerolatency, CBR 2500k, high, 720p30,
source_lossless.mkv, 300 frames, Takes 75/150/225. Metriques identiques
aux phases 1-2 (moyennes par frame). VMAF absent de ce ffmpeg.

Dependance : bench_phase1.py vendore dans le meme dossier (copie
octet-pour-octet de docs/encoder-bench/phase1/bench_phase1.py) ; ce
script ne touche pas aux resultats des phases 1 et 2. La source
source_lossless.mkv est cherchee dans ~/workspace/pulsar-encoder/bench
puis a cote du script.

Sorties : out/<variante>.mkv + results_phase3_gop10.json (+ logs psnr).
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import bench_phase1 as b1  # vendore, fonctions run/probe/keyframes/quality/measure

for cand in (os.path.expanduser("~/workspace/pulsar-encoder/bench/source_lossless.mkv"),
             os.path.join(ROOT, "source_lossless.mkv")):
    if os.path.exists(cand):
        b1.REF = cand
        break
b1.ROOT = ROOT  # logs PSNR -> ROOT/out/psnr_phase1_*.log
os.makedirs(os.path.join(ROOT, "out"), exist_ok=True)

BASE = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-b:v", "2500k", "-profile:v", "high", "-pix_fmt", "yuv420p"]

ENCODES = {
    "M_gop10_sc40": BASE + ["-g", "300", "-sc_threshold", "40"],
    "N_gop10_sc40_vbv4k": BASE + ["-maxrate", "4000k", "-bufsize", "4000k",
                                  "-g", "300", "-sc_threshold", "40"],
    "O_gop10_sc0": BASE + ["-g", "300", "-sc_threshold", "0"],
    # Q : le piege — ce que le repli x264 produisait avec KEYINT_SEC=10 demande
    "Q_trap_gop2_sc40": BASE + ["-g", "60", "-sc_threshold", "40"],
}


def encode(name, out):
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", b1.REF] + ENCODES[name] + ["-an", out]
    return b1.run(cmd)


def main():
    assert os.path.exists(b1.REF), "source_lossless.mkv introuvable"
    only = sys.argv[1:] or list(ENCODES)
    results = {}
    for name in only:
        out = os.path.join(ROOT, "out", name + ".mkv")
        r, dt = encode(name, out)
        if r.returncode != 0:
            print(f"{name}: FAILED {r.stderr[-400:]}")
            results[name] = {"error": r.stderr[-400:]}
            continue
        res = b1.measure(name, out, dt)
        results[name] = res
        print(json.dumps({name: res}, indent=1), flush=True)
    json.dump(results, open(os.path.join(ROOT, "results_phase3_gop10.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
