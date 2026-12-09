#!/usr/bin/env python3
"""Harnais de test du parse PULSAR_VIDEO_KEYINT_SEC (phase 3, 2026-12-09).

Extrait le bloc de parse VERBATIM du fichier stub passe en argument
(de `int keyintSec = 2;` jusqu'a l'accolade fermante du `if (getenv...)`),
le compile avec g++ dans un main() qui pose la variable d'environnement
et affiche keyintSec, puis verifie les cas :

  unset -> 2 | "10" -> 10 | "0" -> 0 | "20" -> 20
  "21" -> 2 (rejete) | "-1" -> 2 (rejete) | "" -> 2 (ignore, *e faux)
  "abc" -> 0 (atoi, comportement pre-existant, documente, non change)

Le code teste est le texte exact du stub, pas une recopie : toute
modification du bloc dans le stub est testee telle quelle. Seul blog()
est simule (il ecrit sur stderr). Le harnais ne teste pas
applyX264Defaults (depend d'obs_data_t/libobs, pas compilable ici) :
celle-ci est couverte par check_gop10_fix.py (checks 1, 2, 5, 12).

Usage : python3 test_keyint_parse.py <stub.cpp>
"""
import re
import subprocess
import sys
import tempfile
import os

CASES = [
    (None, 2, "unset"),
    ("10", 10, "GOP 10 s"),
    ("0", 0, "GOP 0 (defaut x264 250 frames)"),
    ("20", 20, "borne haute acceptee"),
    ("21", 2, "hors bornes rejete -> 2"),
    ("-1", 2, "negatif rejete -> 2"),
    ("", 2, "vide ignore -> 2"),
    ("abc", 0, "atoi('abc')=0, pre-existant, non change"),
]


def main():
    stub = open(sys.argv[1], encoding="utf-8").read()
    m = re.search(
        r"(    int keyintSec = 2;\n    if \(const char \*e = std::getenv\(\"PULSAR_VIDEO_KEYINT_SEC\"\); e && \*e\) \{.*?\n    \}\n)",
        stub, re.S)
    if not m:
        print("FAIL: bloc de parse introuvable dans le stub")
        return 1
    block = m.group(1)
    print(f"bloc extrait verbatim ({len(block.splitlines())} lignes) :")
    print(block)

    harness = f"""#include <cstdlib>
#include <cstdio>
#include <cstring>
static int blog_calls = 0;
#define LOG_WARNING 1
#define LOG_INFO 2
static void blog(int level, const char *fmt, ...) {{
    (void)level; (void)fmt; blog_calls++;
}}
int main(int argc, char **argv) {{
    const char *v = argc > 1 ? argv[1] : nullptr;
    if (v) setenv("PULSAR_VIDEO_KEYINT_SEC", v, 1);
    else unsetenv("PULSAR_VIDEO_KEYINT_SEC");
{block}    printf("%d\\n", keyintSec);
    return 0;
}}
"""
    with tempfile.TemporaryDirectory() as d:
        cpp = os.path.join(d, "h.cpp")
        exe = os.path.join(d, "h")
        open(cpp, "w").write(harness)
        r = subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-o", exe, cpp],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("FAIL: compilation g++ :\n", r.stderr)
            return 1
        print("compilation g++ OK (warnings :", (r.stderr.count("warning") or "0") , ")")
        if r.stderr.strip():
            print(r.stderr.strip()[:600])
        n_pass = 0
        for val, want, label in CASES:
            args = [exe] + ([val] if val is not None else [])
            out = subprocess.run(args, capture_output=True, text=True)
            got = int(out.stdout.strip())
            ok = got == want
            n_pass += ok
            print(f"[{'PASS' if ok else 'FAIL'}] env={val!r:8} -> {got} (attendu {want}) — {label}")
        print(f"\n{n_pass}/{len(CASES)} cas PASS")
        return 0 if n_pass == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
