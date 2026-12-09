#!/usr/bin/env python3
"""Verificateur statique du patch 62 (fichier 0065).

Usage :
  python3 check_patch62.py --obs-dir <checkout fork, patche ou pristine>
                           --pulsar-dir <checkout Pulsar, patche ou pristine>
                           [--patch-dir <dir des .patch>]
                           [--harness <patch62-harness.c>]

Chaque check est PASS/FAIL avec fichier:ligne. Sur un arbre PATCHE, tous
les checks doivent passer ; sur un arbre PRISTINE, tous les checks de
presence doivent echouer (controle negatif) et seuls les checks
d'absence (QSV, cap) passent. Code de sortie 0 si le resultat correspond
a l'etat attendu (--expect patched|pristine, defaut patched).

Ancres verifiees au pin bd73b922 (fork) et main 66bff3f3 (Pulsar).
"""
import argparse
import os
import re
import subprocess
import sys


def load(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def find(text, pattern):
    return [(i + 1, line) for i, line in enumerate(text.splitlines())
            if re.search(pattern, line)]


class Ctx:
    def __init__(self, obs_dir, pulsar_dir, patch_dir, harness):
        self.obs = obs_dir
        self.pulsar = pulsar_dir
        self.patch_dir = patch_dir
        self.harness = harness
        self.failures = []
        self.passes = 0

    def check(self, name, ok, detail):
        status = "PASS" if ok else "FAIL"
        if ok:
            self.passes += 1
        else:
            self.failures.append(name)
        print(f"{name}: {status} - {detail}")

    def f(self, root, rel):
        return os.path.join(root, rel)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--obs-dir", required=True)
    ap.add_argument("--pulsar-dir", required=True)
    ap.add_argument("--patch-dir", default=None)
    ap.add_argument("--harness", default=None)
    ap.add_argument("--expect", choices=["patched", "pristine"], default="patched")
    args = ap.parse_args()
    cx = Ctx(args.obs_dir, args.pulsar_dir, args.patch_dir, args.harness)
    patched = args.expect == "patched"

    def want(name, ok, detail):
        # Sur pristine, un check de presence doit ECHOUER pour prouver que
        # le verificateur detecte l'absence ; on inverse l'attente.
        cx.check(name, ok if patched else not ok, detail)

    h = load(cx.f(cx.obs, "libobs/obs-encoder.h"))
    hits = find(h, r"bool \(\*request_keyframe\)\(void \*data\);")
    want("P01-callback-declared", bool(hits),
         f"libobs/obs-encoder.h:{hits[0][0]}" if hits else "callback absent")
    # append-only : apres get_priming_samples, avant le }; final
    gp = find(h, r"get_priming_samples")
    cb = hits[0][0] if hits else -1
    end = [ln for ln, _ in find(h, r"^\};")] or [-1]
    want("P01b-append-only", bool(gp) and cb > gp[0][0] and cb < end[-1],
         f"get_priming_samples:{gp[0][0] if gp else '?'} < callback:{cb} < struct-end:{end[-1]}")

    oh = load(cx.f(cx.obs, "libobs/obs.h"))
    hits = find(oh, r"EXPORT bool obs_encoder_request_keyframe\(obs_encoder_t \*encoder\);")
    want("P02-api-exported", bool(hits),
         f"libobs/obs.h:{hits[0][0]}" if hits else "API absente")
    roi = find(oh, r"EXPORT uint32_t obs_encoder_get_roi_increment")
    want("P02b-after-roi-api", bool(hits) and bool(roi) and hits[0][0] > roi[0][0],
         "declaree apres get_roi_increment" if hits and roi else "ordre non verifiable")

    c = load(cx.f(cx.obs, "libobs/obs-encoder.c"))
    hits = find(c, r"bool obs_encoder_request_keyframe\(obs_encoder_t \*encoder\)")
    want("P03-dispatch-defined", bool(hits),
         f"libobs/obs-encoder.c:{hits[0][0]}" if hits else "dispatch absent")
    want("P03b-validates-pointer",
         bool(find(c, r'obs_encoder_valid\(encoder, "obs_encoder_request_keyframe"\)')),
         "obs_encoder_valid present" if find(c, r"obs_encoder_valid\(encoder, \"obs_encoder_request_keyframe\"\)") else "validation absente")
    want("P03c-null-callback-refused",
         bool(find(c, r"if \(!encoder->info\.request_keyframe\)")),
         "NULL callback -> false" if find(c, r"if \(!encoder->info\.request_keyframe\)") else "test NULL absent")

    x = load(cx.f(cx.obs, "plugins/obs-x264/obs-x264.c"))
    hits = find(x, r"volatile bool request_keyframe;")
    want("P04-x264-field", bool(hits),
         f"obs-x264.c:{hits[0][0]}" if hits else "champ absent")
    want("P05-x264-setter",
         bool(find(x, r"static bool obs_x264_request_keyframe\(void \*data\)")) and
         bool(find(x, r"os_atomic_set_bool\(&obsx264->request_keyframe, true\)")),
         "setter + os_atomic_set_bool" if find(x, r"obs_x264_request_keyframe") else "setter absent")
    want("P06-x264-consume-once",
         bool(find(x, r"os_atomic_load_bool\(&obsx264->request_keyframe\)")) and
         bool(find(x, r"os_atomic_set_bool\(&obsx264->request_keyframe, false\)")) and
         bool(find(x, r"pic\.b_keyframe = 1;")),
         "load + clear + b_keyframe=1" if find(x, r"pic\.b_keyframe = 1;") else "consommation absente")
    want("P07-x264-info",
         bool(find(x, r"\.request_keyframe = obs_x264_request_keyframe,")),
         ".request_keyframe dans obs_x264_encoder" if find(x, r"request_keyframe = obs_x264_request_keyframe") else "absent de l'info")
    want("P08-x264-threading-include",
         bool(find(x, r"#include <util/threading\.h>")),
         "threading.h inclus" if find(x, r"util/threading\.h") else "include absent")

    ni = load(cx.f(cx.obs, "plugins/obs-nvenc/nvenc-internal.h"))
    hits = find(ni, r"volatile bool request_keyframe;")
    want("P09-nvenc-field", bool(hits),
         f"nvenc-internal.h:{hits[0][0]}" if hits else "champ absent")
    roi_n = find(ni, r"uint32_t roi_increment;")
    want("P09b-field-after-roi", bool(hits) and bool(roi_n) and hits[0][0] > roi_n[0][0],
         "champ apres roi_increment" if hits and roi_n else "ordre non verifiable")
    want("P10-nvenc-threading-include",
         bool(find(ni, r"#include <util/threading\.h>")),
         "threading.h inclus" if find(ni, r"util/threading\.h") else "include absent")

    n = load(cx.f(cx.obs, "plugins/obs-nvenc/nvenc.c"))
    want("P11-nvenc-setter",
         bool(find(n, r"static bool nvenc_request_keyframe\(void \*data\)")) and
         bool(find(n, r"os_atomic_set_bool\(&enc->request_keyframe, true\)")),
         "setter + os_atomic_set_bool" if find(n, r"nvenc_request_keyframe") else "setter absent")
    want("P12-nvenc-consume-once",
         bool(find(n, r"os_atomic_load_bool\(&enc->request_keyframe\)")) and
         bool(find(n, r"os_atomic_set_bool\(&enc->request_keyframe, false\)")) and
         bool(find(n, r"params\.encodePicFlags \|= NV_ENC_PIC_FLAG_FORCEIDR;")),
         "load + clear + FORCEIDR" if find(n, r"NV_ENC_PIC_FLAG_FORCEIDR") else "consommation absente")
    infos = find(n, r"\.request_keyframe = nvenc_request_keyframe,")
    want("P13-six-infos", len(infos) == 6,
         f"{len(infos)}/6 infos branchees" + ("" if len(infos) == 6 else " (attendu 6)"))
    # Invariant : vrai sur pristine comme sur patche (pas de reconfigure
    # dans l'encode, pas de nouveau bit, ROI intacte, pas de membre ajoute).
    cx.check("P13b-no-resetEncoder-in-encode",
             not find(n, r"resetEncoder = 1;") or len(find(n, r"resetEncoder = 1;")) == 1,
             "resetEncoder reste uniquement dans nvenc_update" if len(find(n, r"resetEncoder = 1;")) <= 1 else "resetEncoder ajoute dans l'encode")

    # Pas de nouveau bit de cap : le define OBS_ENCODER_CAP_* ne doit pas bouger.
    cx.check("P14-no-new-cap-bit",
             len(find(h, r"#define OBS_ENCODER_CAP_")) == 6,
             f"{len(find(h, r'#define OBS_ENCODER_CAP_'))} bits de cap (attendu 6, inchanges)")

    q = load(cx.f(cx.obs, "plugins/obs-qsv11/obs-qsv11.c"))
    cx.check("P15-qsv-untouched", not find(q, r"request_keyframe"),
             "QSV sans request_keyframe (refus gracieux attendu)" if not find(q, r"request_keyframe") else "QSV touche (inattendu en v1)")

    # La ROI n'est pas touchee par ce patch (separation IDR/ROI, [C5]) - invariant.
    cx.check("P16-roi-untouched",
             bool(find(c, r"obs_encoder_add_roi")) and len(find(x, r"add_roi\(obsx264, &pic\)")) == 1,
             "API ROI intacte, add_roi x264 unique" if find(c, r"obs_encoder_add_roi") else "ROI alteree")

    # ABI : la registration copie au plus size octets (obs-module.c, pin).
    try:
        m = load(cx.f(cx.obs, "libobs/obs-module.c"))
        cx.check("P17-abi-size-bounded-copy",
                 bool(find(m, r"memcpy\(&data, info, size_var\);")) and
                 bool(find(m, r"if \(size_var > sizeof\(data\)\)")),
                 "REGISTER_OBS_DEF copie size octets, refuse si > sizeof (obs-module.c)")
    except FileNotFoundError:
        cx.check("P17-abi-size-bounded-copy", False, "libobs/obs-module.c absent de l'arbre fourni")

    s = load(cx.f(cx.pulsar, "plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp"))
    hits = find(s, r"obs_encoder_request_keyframe\(self->videoEncoder\)")
    want("P18-stub-hook", bool(hits),
         f"stub:{hits[0][0]}" if hits else "hook absent")
    want("P18b-hook-after-takeCommitted",
         bool(hits) and bool(find(s, r"vendor->takeCommitted\(sceneSwitchTakeId, frameId, ptsNs\);")) and
         hits[0][0] > find(s, r"vendor->takeCommitted\(sceneSwitchTakeId, frameId, ptsNs\);")[0][0],
         "hook apres vendor->takeCommitted" if hits else "ordre non verifiable")
    members = find(s, r"obs_encoder_t \*videoEncoder_ = nullptr;")
    cx.check("P18c-no-new-member",
             len(members) == 1,
             f"{len(members)} membre videoEncoder_ (attendu 1 : la telemetrie seule)")
    cx.check("P18d-uses-existing-member",
             bool(find(s, r"obs_encoder_t \*videoEncoder = nullptr;")),
             "membre PulsarFrontendAPI::videoEncoder present" if find(s, r"obs_encoder_t \*videoEncoder = nullptr;") else "membre videoEncoder absent")
    want("P18e-refusal-logged-not-fatal",
         bool(find(s, r"IDR request refused")),
         "refus logge, Take non bloque" if find(s, r"IDR request refused") else "log de refus absent")

    # Fichiers .patch : git apply --check sur copies pristine (si patch-dir fourni).
    if cx.patch_dir:
        for patch, sub in [("0065-feat-libobs-encoder-request-keyframe.patch", "obs"),
                           ("stub-take-hook.patch", "pulsar")]:
            p = os.path.abspath(os.path.join(cx.patch_dir, patch))
            if not os.path.exists(p):
                cx.check(f"P19-{sub}-patch-file", False, f"{patch} absent")
                continue
            r = subprocess.run(["git", "apply", "--check", p],
                               cwd=cx.obs if sub == "obs" else cx.pulsar,
                               capture_output=True, text=True)
            # Sur un arbre deja patche, git apply --check echoue normalement :
            # ce check n'a de sens que sur pristine.
            if patched:
                print(f"P19-{sub}-patch-applies: SKIP - arbre patche (voir test-apply, git am OK)")
            else:
                cx.check(f"P19-{sub}-patch-applies", r.returncode == 0,
                         "git apply --check OK" if r.returncode == 0 else f"refuse rc={r.returncode}: {r.stderr.strip()[:200]}")

    # Harnais : les fonctions testees sont octet-identiques aux fragments du patch.
    if cx.harness and os.path.exists(cx.harness):
        hh = load(cx.harness)
        for frag, label in [
            ("static bool obs_x264_request_keyframe(void *data)\n{\n\tstruct obs_x264 *obsx264 = data;\n\tos_atomic_set_bool(&obsx264->request_keyframe, true);\n\treturn true;\n}",
             "P20-harness-x264-setter"),
            ("static bool nvenc_request_keyframe(void *data)\n{\n\tstruct nvenc_data *enc = data;\n\tos_atomic_set_bool(&enc->request_keyframe, true);\n\treturn true;\n}",
             "P20-harness-nvenc-setter"),
        ]:
            in_patch = frag in x if "x264" in label else frag in n
            in_harness = frag in hh
            want(label, in_patch and in_harness,
                 "fragment identique patch <-> harnais" if (in_patch and in_harness) else "divergence harnais/patch")

    total = cx.passes + len(cx.failures)
    print(f"\n{cx.passes}/{total} checks PASS (attente: {args.expect})")
    if cx.failures:
        print("echecs :", ", ".join(cx.failures))
    return 0 if not cx.failures else 1


if __name__ == "__main__":
    sys.exit(main())
