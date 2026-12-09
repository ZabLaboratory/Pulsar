#!/usr/bin/env python3
"""Vérification statique du cap ROI QSV — chantier 6/6, Pulsar objectif 2.

Usage :
  python3 check_roi_qsv.py --obs-qsv11 <obs-qsv11.c> --encoder-cpp <QSV_Encoder.cpp> \
      --internal-cpp <QSV_Encoder_Internal.cpp> --obs-encoder-c <obs-encoder.c> \
      --stub <pulsar-frontend-stub.cpp> --patch <obs-qsv11-roi-cap-v1.patch> \
      --expect pristine|patched

Vérifie, avec fichier + ligne exacte, sur le fork ZabLaboratory/obs-studio
(pin bd73b922, OBS 32.1.2) et sur le stub Pulsar (main 66bff3f3) :

  QSV-1  les 8 infos encodeur QSV existent (v1 tex/soft, v2 tex/soft,
         av1 tex/soft, hevc tex/soft)
  QSV-2  les 6 infos courantes (v2, av1, hevc, tex + soft) déclarent
         OBS_ENCODER_CAP_ROI
  QSV-3  les 2 infos v1 dépréciées : cap ROI ABSENT sur pristine (attendu),
         PRÉSENT sur patched (attendu) — le seul écart, 2 lignes
  QSV-4  plomberie partagée : obs_qsv_setup_rois appelée depuis les deux
         chemins d'encode (encode + encode_tex) ; v1 soft et v2 soft
         partagent obs_qsv_create_h264 ; tex v1/v2 partagent
         obs_qsv_create_tex (seul le fallback_id change)
  QSV-5  backend : qsv_encoder_add_roi -> AddROI -> MFX_EXTBUFF_ENCODER_ROI
         (MFX_ROI_MODE_QP_DELTA), m_ctrl passé à EncodeFrameAsync
         (les deux chemins), ClearROI remet m_ctrl à zéro
  QSV-6  gate libobs : obs_encoder_add_roi refuse sans le cap
         (obs-encoder.c), et refuse les régions < 16 px / priorité hors
         [-1, 1]
  QSV-7  le patch s'applique proprement (patch --dry-run -p1) sur le
         fichier pristine et produit un fichier octet-identique au
         fichier --expect patched (quand --patched-file est fourni)
  QSV-8  le stub Pulsar essaie obs_qsv11_v2 AVANT obs_qsv11
         (resolveEncoderId, kQsv) — le chemin principal déclare déjà
         le cap, le patch ne bouche que le repli v1

Sortie : une ligne PASS/FAIL par check, avec fichier:ligne.
Code de sortie 0 si tout est conforme à l'état attendu, 1 sinon.
Ne modifie rien (le test d'application du patch se fait sur une copie
en répertoire temporaire).
"""
import argparse, os, re, subprocess, sys, tempfile, shutil

def read(path):
    with open(path, errors="replace") as f:
        return f.read()

def hits(text, pattern):
    return [(i + 1, line) for i, line in enumerate(text.splitlines())
            if re.search(pattern, line)]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--obs-qsv11", required=True)
    ap.add_argument("--encoder-cpp", required=True)
    ap.add_argument("--internal-cpp", required=True)
    ap.add_argument("--obs-encoder-c", required=True)
    ap.add_argument("--stub", required=True)
    ap.add_argument("--patch", required=True)
    ap.add_argument("--expect", required=True, choices=["pristine", "patched"])
    ap.add_argument("--patched-file", default=None,
                    help="fichier obs-qsv11.c patché de référence (QSV-7b)")
    args = ap.parse_args()

    expect_patched = args.expect == "patched"
    failures = 0

    def check(name, ok, detail):
        nonlocal failures
        print(f"{name}: {'PASS' if ok else 'FAIL'} — {detail}")
        if not ok:
            failures += 1

    qsv11 = read(args.obs_qsv11)
    enc_cpp = read(args.encoder_cpp)
    internal = read(args.internal_cpp)
    enc_c = read(args.obs_encoder_c)
    stub = read(args.stub)

    # QSV-1 : les 8 infos existent
    ids = ['"obs_qsv11"', '"obs_qsv11_soft"', '"obs_qsv11_v2"',
           '"obs_qsv11_soft_v2"', '"obs_qsv11_av1"', '"obs_qsv11_av1_soft"',
           '"obs_qsv11_hevc"', '"obs_qsv11_hevc_soft"']
    missing = [i for i in ids if not re.search(r'\.id = ' + re.escape(i), qsv11)]
    check("QSV-1", not missing,
          "8 infos QSV présentes" if not missing else f"infos manquantes : {missing}")

    # QSV-2 : les 6 infos courantes déclarent ROI
    roi_caps = hits(qsv11, r"\.caps = .*OBS_ENCODER_CAP_ROI,")
    check("QSV-2", len(roi_caps) == (8 if expect_patched else 6),
          f"{len(roi_caps)} infos déclarent OBS_ENCODER_CAP_ROI "
          f"(attendu {8 if expect_patched else 6}) : "
          + ", ".join(f":{l}" for l, _ in roi_caps))

    # QSV-3 : les 2 infos v1 — cap absent sur pristine, présent sur patched
    v1_tex = re.search(
        r'struct obs_encoder_info obs_qsv_encoder_tex = \{.*?\.caps = ([^\n]+)',
        qsv11, re.S)
    v1_soft = re.search(
        r'struct obs_encoder_info obs_qsv_encoder = \{.*?\.caps = ([^\n]+)',
        qsv11, re.S)
    v1_has_roi = []
    for m in (v1_tex, v1_soft):
        if m:
            v1_has_roi.append("OBS_ENCODER_CAP_ROI" in m.group(1))
    ok3 = len(v1_has_roi) == 2 and all(v1_has_roi) == expect_patched
    check("QSV-3", ok3,
          f"v1 tex/soft : cap ROI {'présent (2/2)' if all(v1_has_roi) else 'absent (0/2)'} "
          f"— attendu {'présent' if expect_patched else 'absent'} ; "
          f"v1 tex caps: {v1_tex.group(1).strip() if v1_tex else '?'}")

    # QSV-4 : plomberie partagée
    setup_calls = hits(qsv11, r"obs_qsv_setup_rois\(obsqsv\);")
    share_soft = ('.create = obs_qsv_create_h264,' in qsv11 and
                  qsv11.count(".create = obs_qsv_create_h264,") == 2)
    tex_v1 = re.search(r"obs_qsv_create_tex_h264\(.*?fallback|"
                       r"return obs_qsv_create_tex\(QSV_CODEC_AVC, settings, encoder, "
                       r'"obs_qsv11_soft"\);', qsv11, re.S)
    tex_v2 = re.search(r'return obs_qsv_create_tex\(QSV_CODEC_AVC, settings, encoder, '
                       r'"obs_qsv11_soft_v2"\);', qsv11)
    ok4 = len(setup_calls) == 2 and share_soft and bool(tex_v1) and bool(tex_v2)
    check("QSV-4", ok4,
          f"setup_rois appelée {len(setup_calls)}x (encode + encode_tex, attendu 2) ; "
          f"create_h264 partagé v1/v2 soft : {share_soft} ; "
          f"tex v1 fallback obs_qsv11_soft : {bool(tex_v1)} ; "
          f"tex v2 fallback obs_qsv11_soft_v2 : {bool(tex_v2)}")

    # QSV-5 : backend
    add_roi = hits(enc_cpp, r"void qsv_encoder_add_roi\(qsv_t")
    delta = hits(enc_cpp, r"delta = \(mfxI16\)\(-51\.0f \* roi->priority\);")
    extbuf = hits(internal, r"m_roi\.Header\.BufferId = MFX_EXTBUFF_ENCODER_ROI;")
    mode = hits(internal, r"m_roi\.ROIMode = MFX_ROI_MODE_QP_DELTA;")
    ctrl = hits(internal, r"EncodeFrameAsync\(&m_ctrl,")
    clear = hits(internal, r"m_ctrl\.ExtParam = nullptr;")
    ok5 = all([add_roi, delta, extbuf, mode, len(ctrl) == 2, clear])
    check("QSV-5", ok5,
          f"qsv_encoder_add_roi :{add_roi[0][0] if add_roi else '?'} ; "
          f"delta -51*priority :{delta[0][0] if delta else '?'} ; "
          f"MFX_EXTBUFF_ENCODER_ROI :{extbuf[0][0] if extbuf else '?'} ; "
          f"QP_DELTA :{mode[0][0] if mode else '?'} ; "
          f"EncodeFrameAsync(&m_ctrl) x{len(ctrl)} (attendu 2) ; "
          f"ClearROI remet m_ctrl à zéro : {bool(clear)}")

    # QSV-6 : gate libobs
    gate = hits(enc_c, r"if \(!\(encoder->info\.caps & OBS_ENCODER_CAP_ROI\)\)")
    small = hits(enc_c, r"roi->bottom - roi->top < 16 \|\| roi->right - roi->left < 16")
    prio = hits(enc_c, r"roi->priority < -1\.0f \|\| roi->priority > 1\.0f")
    ok6 = bool(gate) and bool(small) and bool(prio)
    check("QSV-6", ok6,
          f"refus sans cap :{gate[0][0] if gate else '?'} ; "
          f"refus région < 16 px :{small[0][0] if small else '?'} ; "
          f"refus priorité hors [-1,1] :{prio[0][0] if prio else '?'}")

    # QSV-7 : le patch s'applique proprement sur le fichier donné
    patch_text = open(args.patch, errors="replace").read()
    hunk_count = len(re.findall(r"^@@ ", patch_text, re.M))
    ok7 = False
    detail7 = ""
    if expect_patched:
        detail7 = "patch déjà appliqué sur ce fichier (contrôle QSV-7 non applicable)"
        ok7 = True  # le patch est vérifié en mode pristine, voir ci-dessous
    else:
        with tempfile.TemporaryDirectory() as td:
            d = os.path.join(td, "plugins", "obs-qsv11")
            os.makedirs(d)
            shutil.copy(args.obs_qsv11, os.path.join(d, "obs-qsv11.c"))
            r = subprocess.run(["patch", "--dry-run", "-p1", "--batch"],
                               input=patch_text.encode(), cwd=td,
                               capture_output=True, timeout=60)
            r2 = subprocess.run(["patch", "-p1", "--batch"],
                                input=patch_text.encode(), cwd=td,
                                capture_output=True, timeout=60)
            applied = open(os.path.join(d, "obs-qsv11.c"),
                           errors="replace").read()
            if args.patched_file:
                ref = read(args.patched_file)
                ok7 = (r.returncode == 0 and r2.returncode == 0 and
                       applied == ref)
                detail7 = (f"dry-run rc={r.returncode}, apply rc={r2.returncode}, "
                           f"{hunk_count} hunks, résultat octet-identique "
                           f"à --patched-file : {applied == ref}")
            else:
                ok7 = r.returncode == 0 and r2.returncode == 0
                detail7 = (f"dry-run rc={r.returncode}, apply rc={r2.returncode}, "
                           f"{hunk_count} hunks")
    check("QSV-7", ok7, detail7)

    # QSV-8 : le stub essaie v2 avant v1
    m = re.search(r'kQsv\[\] *= *\{"obs_qsv11_v2", "obs_qsv11", nullptr\}', stub)
    check("QSV-8", bool(m),
          "kQsv = {obs_qsv11_v2, obs_qsv11} (v2 d'abord)"
          if m else "ordre kQsv introuvable ou différent")

    total = 8
    print(f"\n{total - failures}/{total} checks conformes à l'état "
          f"{'patché' if expect_patched else 'pristine'} attendu")
    return 0 if failures == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
