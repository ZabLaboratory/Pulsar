#!/usr/bin/env python3
"""Verificateur statique du correctif GOP 10 s / repli x264 (phase 3, 2026-12-09).

Usage : python3 check_gop10_fix.py <stub.cpp> [--expect-fixed|--expect-pristine]

Controle que le piege applyX264Defaults (keyint_sec=2 en dur, stub main
:5049-5058 et :6370) est corrige : le parse de PULSAR_VIDEO_KEYINT_SEC est
remonte hors du `if (!encoderFallback)`, applyX264Defaults prend keyintSec
en parametre, et le chemin de repli l'honore avec un log. Sur le fichier
pristine (main, sha a80a4c5b), les checks 1,2,3,5,6 ECHOUENT : c'est le
controle negatif qui prouve que le piege existe bien avant le correctif.

Ne compile rien (le stub exige OBS/Qt/MSVC) : verification textuelle
stricte sur le source. La compilation reste a prouver sur Windows.
"""
import re
import sys

CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def main():
    path = sys.argv[1]
    expect = sys.argv[2] if len(sys.argv) > 2 else "--expect-fixed"
    src = open(path, encoding="utf-8").read()
    lines = src.splitlines()

    def line_no(pat, start=0):
        for i in range(start, len(lines)):
            if re.search(pat, lines[i]):
                return i + 1
        return None

    # 1. Signature applyX264Defaults : 3 parametres, dont keyintSec
    m = re.search(r"void applyX264Defaults\(obs_data_t \*s, int bitrate, int keyintSec\)", src)
    check("1. applyX264Defaults(s, bitrate, keyintSec)", bool(m))

    # 2. Plus aucun keyint_sec=2 en dur
    hard = re.findall(r'"keyint_sec",\s*2\)', src)
    check("2. aucun keyint_sec=2 en dur", len(hard) == 0, f"{len(hard)} occurrence(s)")

    # 3. Le parse precede le `if (!encoderFallback)`
    lp = line_no(r"int keyintSec = 2;")
    lb = line_no(r"if \(!encoderFallback\) \{")
    check("3. parse keyintSec avant if (!encoderFallback)", lp is not None and lb is not None and lp < lb,
          f"parse L{lp}, branche L{lb}")

    # 4. Un seul getenv PULSAR_VIDEO_KEYINT_SEC (pas de doublon apres remontée)
    n_getenv = len(re.findall(r'getenv\("PULSAR_VIDEO_KEYINT_SEC"\)', src))
    check("4. un seul getenv PULSAR_VIDEO_KEYINT_SEC", n_getenv == 1, f"{n_getenv} occurrence(s)")

    # 5. Le site d'appel du repli passe keyintSec
    m = re.search(r"applyX264Defaults\(vEncSettings, videoBitrate, keyintSec\);", src)
    check("5. repli : applyX264Defaults(..., keyintSec)", bool(m))

    # 6. Le repli loggue le keyint effectif
    m = re.search(r'x264 fallback: keyint_sec=%d', src)
    check("6. repli : log keyint_sec effectif", bool(m))

    # 7. Le chemin primaire utilise toujours la valeur parsee
    m = re.search(r'obs_data_set_int\(vEncSettings, "keyint_sec", keyintSec\);', src)
    check("7. chemin primaire : keyint_sec = keyintSec", bool(m))

    # 8. Defaut toujours 2, une seule definition
    n_def = len(re.findall(r"int keyintSec = 2;", src))
    check("8. defaut keyintSec = 2, definition unique", n_def == 1, f"{n_def} definition(s)")

    # 9. Rejet hors bornes conserve (warning + repli sur 2)
    m = re.search(r"rejected \(0\.\.20\); using 2", src)
    check("9. rejet hors bornes 0..20 conserve", bool(m))

    # 10. Les autres reglages du repli sont inchanges (byte-identique hors keyint)
    body = re.search(r"void applyX264Defaults\(.*?^\}", src, re.S | re.M)
    body = body.group(0) if body else ""
    wanted = ['"bitrate", bitrate', '"rate_control", "CBR"', '"preset", "veryfast"',
              '"profile", "high"', '"tune", "zerolatency"']
    missing = [w for w in wanted if w not in body]
    check("10. autres reglages du repli inchanges", not missing,
          f"manquant : {missing}" if missing else "bitrate/CBR/veryfast/high/zerolatency")

    # 11. Un seul appelant de applyX264Defaults
    n_calls = len(re.findall(r"applyX264Defaults\(vEncSettings,", src))
    check("11. un seul appelant de applyX264Defaults", n_calls == 1, f"{n_calls} appel(s)")

    # 12. Le corps de applyX264Defaults utilise le parametre, pas un litteral
    m = re.search(r'obs_data_set_int\(s, "keyint_sec", keyintSec\);', src)
    check("12. applyX264Defaults ecrit keyintSec (parametre)", bool(m))

    n_pass = sum(1 for _, ok, _ in CHECKS if ok)
    print(f"\n{n_pass}/{len(CHECKS)} checks PASS")
    if expect == "--expect-fixed":
        ok = n_pass == len(CHECKS)
    else:  # --expect-pristine : le piege doit etre visible (1,2,3,5,6 en FAIL)
        failed = {name for name, ok_, _ in CHECKS if not ok_}
        want_fail = {"1. applyX264Defaults(s, bitrate, keyintSec)",
                     "2. aucun keyint_sec=2 en dur",
                     "3. parse keyintSec avant if (!encoderFallback)",
                     "5. repli : applyX264Defaults(..., keyintSec)",
                     "6. repli : log keyint_sec effectif"}
        ok = want_fail <= failed
        print(f"controle negatif pristine : piege visible sur {sorted(failed)}")
    print("RESULT:", "OK" if ok else "ECHEC")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
