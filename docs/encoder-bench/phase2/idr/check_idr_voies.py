#!/usr/bin/env python3
"""Vérification des ancres des trois voies IDR au Take (chantier 3/4).

Usage :
  python3 check_idr_voies.py --pulsar-dir <checkout Pulsar> --obs-dir <checkout ZabLaboratory/obs-studio>
  (les deux checkouts doivent être présents en local ; le script ne fait que
  du grep sur les fichiers, il ne modifie rien.)

Vérifie, avec fichier + ligne exacte, les faits sur lesquels reposent les
trois dossiers du rapport CHANTIER3-IDR-TAKE-2026-12-09.md :
  V1-1  obs_encoder_info n'a PAS de callback request_keyframe (amont non
        plus : obs-encoder.h 32.2.2 lu intégralement) -> patch 62 nécessaire
  V1-2  obs.h : API ROI exportée (contexte de la déclaration patch 62)
  V1-3  x264 : init_pic_data puis add_roi puis x264_encoder_encode ;
        packet->keyframe = pic_out->b_keyframe
  V1-4  NVENC : NV_ENC_PIC_PARAMS sans FORCEIDR dans l'encode ; EOS seul
  V1-5  QSV : aucun chemin de forçage IDR (ForceKey/InsertIdr absents)
  V1-6  stub : videoEncoder_ est un membre de PulsarRuntimeTelemetry,
        pas de PulsarFrontendAPI (correction [C2] du patch 62)
  V1-7  stub : OnDualLaneCutCommitted existe, site du hook après
        vendor->takeCommitted
  V2-1  obs_output_set_video_encoder refuse si la sortie est active
  V2-2  obs_output_remove_encoder refuse si la sortie est active
  V2-3  libobs attend la première keyframe avant d'envoyer (reprise propre)
  V3-1  nvenc_update : resetEncoder=1 + forceIDR=1, seulement si
        can_change_bitrate
  V3-2  CQP/lossless : can_change_bitrate = false (voie 3 morte en CQP)
  V3-3  obs_encoder_update défère si actif (reconfigure_requested=true)
  V3-4  do_encode consomme reconfigure_requested au prochain encode
  V3-5  obs_encoder_update fusionne les settings (settings vides = rien
        ne change, le reconfigure est quand même déclenché)

Sortie : une ligne PASS/FAIL par check, avec fichier:ligne. Code de sortie
0 si tout est conforme à l'état documenté, 1 sinon.
"""
import argparse
import os
import re
import sys

CHECKS = [
    ("V1-1", "obs-studio", "libobs/obs-encoder.h",
     r"request_keyframe", False),  # attendu : ABSENT
    ("V1-2", "obs-studio", "libobs/obs.h",
     r"EXPORT uint32_t obs_encoder_get_roi_increment", True),
    ("V1-3a", "obs-studio", "plugins/obs-x264/obs-x264.c",
     r"packet->keyframe = pic_out->b_keyframe", True),
    ("V1-3b", "obs-studio", "plugins/obs-x264/obs-x264.c",
     r"ret = x264_encoder_encode\(obsx264->context", True),
    ("V1-4a", "obs-studio", "plugins/obs-nvenc/nvenc.c",
     r"NV_ENC_PIC_FLAG_FORCEIDR", False),  # attendu : ABSENT de l'encode
    ("V1-4b", "obs-studio", "plugins/obs-nvenc/nvenc.c",
     r"params\.encodePicFlags = NV_ENC_PIC_FLAG_EOS;", True),
    ("V1-5", "obs-studio", "plugins/obs-qsv11/obs-qsv11.c",
     r"ForceKey|InsertIdr", False),  # attendu : ABSENT
    ("V1-6", "pulsar", "plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp",
     r"obs_encoder_t \*videoEncoder_ = nullptr;", True),
    ("V1-7", "pulsar", "plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp",
     r"void PulsarFrontendAPI::OnDualLaneCutCommitted", True),
    ("V2-1", "obs-studio", "libobs/obs-output.c",
     r"tried to set video encoder on output", True),
    ("V2-2", "obs-studio", "libobs/obs-output.c",
     r"void obs_output_remove_encoder\(struct obs_output \*output", True),
    ("V2-3", "obs-studio", "libobs/obs-encoder.c",
     r"always wait for first keyframe", True),
    ("V3-1a", "obs-studio", "plugins/obs-nvenc/nvenc.c",
     r"params\.forceIDR = 1;", True),
    ("V3-1b", "obs-studio", "plugins/obs-nvenc/nvenc.c",
     r"params\.resetEncoder = 1;", True),
    ("V3-2", "obs-studio", "plugins/obs-nvenc/nvenc.c",
     r"enc->can_change_bitrate = false;", True),
    ("V3-3", "obs-studio", "libobs/obs-encoder.c",
     r"encoder->reconfigure_requested = true;", True),
    ("V3-4", "obs-studio", "libobs/obs-encoder.c",
     r"if \(encoder->reconfigure_requested\) \{", True),
    ("V3-5", "obs-studio", "libobs/obs-encoder.c",
     r"obs_data_apply\(encoder->context\.settings, settings\);", True),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pulsar-dir", required=True)
    ap.add_argument("--obs-dir", required=True)
    args = ap.parse_args()
    roots = {"pulsar": args.pulsar_dir, "obs-studio": args.obs_dir}
    failures = 0
    for name, root_key, rel, pattern, expect_present in CHECKS:
        path = os.path.join(roots[root_key], rel)
        if not os.path.exists(path):
            print(f"{name}: SKIP fichier absent {path}")
            failures += 1
            continue
        text = open(path, errors="replace").read()
        hits = [(i + 1, line) for i, line in enumerate(text.splitlines())
                if re.search(pattern, line)]
        found = bool(hits)
        ok = (found == expect_present)
        status = "PASS" if ok else "FAIL"
        if not ok:
            failures += 1
        if expect_present:
            detail = f"{rel}:{hits[0][0]}" if hits else "non trouvé"
        else:
            detail = "absent (attendu)" if not hits else f"PRÉSENT inattendu {rel}:{hits[0][0]}"
        print(f"{name}: {status} — {detail}")
    print(f"\n{len(CHECKS) - failures}/{len(CHECKS)} checks conformes à l'état documenté")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
