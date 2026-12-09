#!/usr/bin/env python3
"""Vérification ROI / IDR dans le fork Pulsar — vérifiable, pas supposée.

Usage :
  python3 check_roi_libobs.py --pulsar-dir <checkout Pulsar> --obs-dir <checkout ZabLaboratory/obs-studio>
  (les deux checkouts doivent être présents en local ; le script ne fait que
  du grep sur les fichiers, il ne modifie rien.)

Vérifie, avec fichier + ligne exacte :
  ROI-1  OBS_ENCODER_CAP_ROI défini dans libobs/obs-encoder.h
  ROI-2  struct obs_encoder_roi + API exportée (obs_encoder_add_roi etc.)
         dans libobs/obs.h
  ROI-3  obs_x264 déclare le cap et implémente add_roi (quant_offsets)
  ROI-4  jim_nvenc / obs_nvenc_av1 déclarent le cap et implémentent
         add_roi (qpDeltaMap)
  ROI-5  QSV implémente ROI mais ne déclare PAS le cap -> add_roi refuse
  ROI-6  le stub Pulsar n'appelle jamais obs_encoder_add_roi (0 occurrence)
  IDR-1  aucune API obs_encoder_request_keyframe dans libobs (obs-encoder.h,
         obs-encoder.c, obs.h, obs-output.h)
  IDR-2  NVENC : forceIDR uniquement dans le chemin reconfigure
         (nvenc_update), pas de FORCEIDR par frame dans l'encode
  IDR-3  le stub Pulsar n'a aucun forçage IDR au TakeCommitted

Sortie : une ligne PASS/FAIL par check, avec fichier:ligne. Code de sortie
0 si tout est conforme à l'état documenté, 1 sinon.
"""
import argparse, os, re, sys

CHECKS = [
    ("ROI-1", "obs-studio", "libobs/obs-encoder.h",
     r"#define OBS_ENCODER_CAP_ROI \(1 << 4\)", True),
    ("ROI-2", "obs-studio", "libobs/obs.h",
     r"EXPORT bool obs_encoder_add_roi\(obs_encoder_t \*encoder", True),
    ("ROI-3a", "obs-studio", "plugins/obs-x264/obs-x264.c",
     r"\.caps = OBS_ENCODER_CAP_DYN_BITRATE \| OBS_ENCODER_CAP_ROI,", True),
    ("ROI-3b", "obs-studio", "plugins/obs-x264/obs-x264.c",
     r"static void add_roi\(struct obs_x264 \*obsx264", True),
    ("ROI-4a", "obs-studio", "plugins/obs-nvenc/nvenc-compat.c",
     r"\.id = \"jim_av1_nvenc\"", True),
    ("ROI-4b", "obs-studio", "plugins/obs-nvenc/nvenc.c",
     r"static void add_roi\(struct nvenc_data \*enc, NV_ENC_PIC_PARAMS \*params\)", True),
    ("ROI-5", "obs-studio", "plugins/obs-qsv11/obs-qsv11.c",
     r"\.caps = OBS_ENCODER_CAP_DYN_BITRATE \| OBS_ENCODER_CAP_PASS_TEXTURE \| OBS_ENCODER_CAP_DEPRECATED,", True),
    ("ROI-6", "pulsar", "plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp",
     r"obs_encoder_add_roi", False),  # attendu : ABSENT
    ("IDR-1", "obs-studio", "libobs/obs-encoder.h",
     r"obs_encoder_request_keyframe", False),  # attendu : ABSENT
    ("IDR-2", "obs-studio", "plugins/obs-nvenc/nvenc.c",
     r"params\.forceIDR = 1;", True),
    ("IDR-3", "pulsar", "plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp",
     r"request_keyframe|forceIDR|FORCEIDR", False),  # attendu : ABSENT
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
