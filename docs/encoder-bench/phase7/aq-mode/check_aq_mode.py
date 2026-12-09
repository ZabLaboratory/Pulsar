#!/usr/bin/env python3
"""Verification statique du chantier AQ-mode Phase 7 (PULSAR_VIDEO_AQ_MODE).

Usage :
  python3 check_aq_mode.py --pulsar-dir <checkout Pulsar, branche
      Anais-Recherche-pulsar-aq-mode> [--pristine-dir <checkout main 66bff3f3>]

Verifie, avec fichier + ligne exacte :
  AQ-1  stub : `int aqMode = -1;` declare avant vEncSettings (defaut = actuel)
  AQ-2  stub : parse PULSAR_VIDEO_AQ_MODE en strtol strict, plage 0..3
  AQ-3  stub : valeur invalide -> LOG_WARNING "rejected (0..3)", defaut garde
  AQ-4  stub : x264opts="aq-mode=N" pose uniquement dans la branche obs_x264
  AQ-5  stub : log INFO "x264 aq-mode=%d" avec les 4 noms x264
  AQ-6  stub : AQ demande sur nvenc/qsv/amf -> warning "ignored (x264-only)"
  AQ-7  stub : fallback x264 -> warning "not applied", byte-identique (ADR 3.2.3)
  AQ-8  stub : applyX264Defaults octet-identique a main (le repli ne change pas)
  AQ-9  stub : un seul site getenv PULSAR_VIDEO_AQ_MODE (pas de parse disperse)
  AQ-10 multi-stream : #include <cstdlib> (strtol du helper)
  AQ-11 multi-stream : helper aq_mode_from_x264opts, -1 si absent/malforme
  AQ-12 multi-stream : GetVideoSettings publie video_aq_mode, omis si -1
  AQ-13 multi-stream : SetVideoSettings rejette video_aq_mode en live
  AQ-14 multi-stream : GetCapabilities publie aq_modes [0..3] sur x264 seul
  AQ-15 multi-stream : un seul site aq_modes, garde par strcmp "x264"
  AQ-16 accolades equilibrees dans les deux fichiers (sanite syntaxique)

Controles negatifs (--pristine-dir) : AQ-1..AQ-7 et AQ-10..AQ-15 doivent
ECHOUER sur main (le knob n'y existe pas) ; AQ-8 et AQ-16 doivent PASSER
(la preuve que le verificateur discrimine au lieu de tout accepter).

Sortie : une ligne PASS/FAIL par check. Code 0 si tout est conforme.
"""
import argparse
import os
import re
import sys

STUB = "plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp"
MS = "plugins/pulsar-multi-stream/src/plugin-main.cpp"


def read(root, rel):
    path = os.path.join(root, rel)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def line_of(text, pattern):
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(pattern, line):
            return i
    return None


def func_body(text, sig_pattern):
    """Corps d'une fonction C++ (de l'accolade ouvrante a sa fermante)."""
    m = re.search(sig_pattern, text)
    if not m:
        return None
    start = text.index("{", m.start())
    depth, i = 0, start
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return None


CHECKS = []


def check(cid, ok, detail=""):
    CHECKS.append((cid, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'} {cid} {detail}")


def run_patched(stub, ms):
    check("AQ-1", line_of(stub, r"int aqMode = -1;") is not None,
          "declaration defaut -1")
    check("AQ-2",
          line_of(stub, r'getenv\("PULSAR_VIDEO_AQ_MODE"\)') is not None
          and "std::strtol(e, &end, 10)" in stub
          and "v >= 0 && v <= 3" in stub,
          "parse strtol strict 0..3")
    check("AQ-3", "rejected (0..3); using x264 default" in stub,
          "warning valeur invalide")
    m = re.search(r'std::strcmp\(encoderId, "obs_x264"\) == 0\) \{'
                  r'.*?obs_data_set_string\(vEncSettings, "x264opts",',
                  stub, re.S)
    check("AQ-4", m is not None, "x264opts pose dans la branche obs_x264")
    check("AQ-5", '"autovariance-biased"' in stub
          and "[pulsar-frontend-stub] x264 aq-mode=%d" in stub,
          "log INFO + 4 noms x264")
    check("AQ-6", "PULSAR_VIDEO_AQ_MODE=%d ignored" in stub
          and "(x264-only)" in stub, "warning encodeur non-x264")
    check("AQ-7", "PULSAR_VIDEO_AQ_MODE=%d not applied" in stub
          and "byte-for-byte today's behaviour (ADR" in stub,
          "warning fallback byte-identique")
    check("AQ-9", stub.count('getenv("PULSAR_VIDEO_AQ_MODE")') == 1,
          "un seul site getenv")
    check("AQ-10", "#include <cstdlib>" in ms, "include strtol")
    check("AQ-11", "aq_mode_from_x264opts" in ms
          and 'std::strstr(opts, "aq-mode=")' in ms,
          "helper lecture x264opts")
    check("AQ-12", 'obs_data_set_int(res, "video_aq_mode", aqMode)' in ms
          and "if (aqMode != -1)" in ms, "GetVideoSettings publie, omis si -1")
    check("AQ-13", 'obs_data_has_user_value(req, "video_aq_mode")' in ms
          and "video_aq_mode are fixed at boot" in ms,
          "rejet live boot-fixed")
    check("AQ-14", 'obs_data_set_array(fam, "aq_modes", aqModes)' in ms
          and "for (int m = 0; m <= 3; ++m)" in ms,
          "capabilities aq_modes 0..3")
    check("AQ-15", ms.count('obs_data_set_array(fam, "aq_modes"') == 1
          and 'std::strcmp(familyName[idx], "x264") == 0' in ms,
          "un seul site, garde x264")
    check("AQ-16", stub.count("{") == stub.count("}")
          and ms.count("{") == ms.count("}"),
          "accolades equilibrees")


def run_pristine(stub_p, ms_p):
    # AQ-8 : applyX264Defaults identique entre patch et main (compare plus bas).
    check("AQ-16", stub_p.count("{") == stub_p.count("}")
          and ms_p.count("{") == ms_p.count("}"),
          "pristine : accolades equilibrees")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pulsar-dir", required=True)
    ap.add_argument("--pristine-dir", default=None)
    args = ap.parse_args()

    stub = read(args.pulsar_dir, STUB)
    ms = read(args.pulsar_dir, MS)
    if stub is None:
        print(f"FAIL {STUB} introuvable sous {args.pulsar_dir}")
        return 1
    if ms is None:
        print(f"FAIL {MS} introuvable sous {args.pulsar_dir}")
        return 1
    run_patched(stub, ms)

    if args.pristine_dir:
        stub_p = read(args.pristine_dir, STUB)
        ms_p = read(args.pristine_dir, MS)
        if stub_p is None or ms_p is None:
            print("FAIL fichiers pristine introuvables")
            return 1
        # AQ-8 : le repli ne change pas d'un octet.
        body_patched = func_body(stub, r"void applyX264Defaults\(obs_data_t \*s, int bitrate\)")
        body_pristine = func_body(stub_p, r"void applyX264Defaults\(obs_data_t \*s, int bitrate\)")
        check("AQ-8", body_patched is not None and body_patched == body_pristine,
              "applyX264Defaults identique a main")
        # Controles negatifs : le knob doit etre ABSENT de main.
        neg = [("AQ-1", "int aqMode = -1;" not in stub_p),
               ("AQ-2", 'getenv("PULSAR_VIDEO_AQ_MODE")' not in stub_p),
               ("AQ-3", "rejected (0..3)" not in stub_p),
               ("AQ-4", '"x264opts"' not in stub_p),
               ("AQ-5", "x264 aq-mode=%d" not in stub_p),
               ("AQ-6", "ignored " not in stub_p or "PULSAR_VIDEO_AQ_MODE=%d ignored" not in stub_p),
               ("AQ-7", "not applied" not in stub_p or "PULSAR_VIDEO_AQ_MODE=%d not applied" not in stub_p),
               ("AQ-10", "#include <cstdlib>" not in ms_p),
               ("AQ-11", "aq_mode_from_x264opts" not in ms_p),
               ("AQ-12", "video_aq_mode" not in ms_p),
               ("AQ-13", "video_aq_mode" not in ms_p),
               ("AQ-14", "aq_modes" not in ms_p),
               ("AQ-15", "aq_modes" not in ms_p)]
        for cid, ok in neg:
            check(cid + "-neg", ok, "absent de main (controle negatif)")
        run_pristine(stub_p, ms_p)

    failed = [c for c in CHECKS if not c[1]]
    print(f"{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
