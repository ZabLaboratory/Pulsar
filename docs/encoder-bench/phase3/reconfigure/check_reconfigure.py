#!/usr/bin/env python3
"""Vérificateur statique — voie 3 reconfigure NVENC (objectif 2, chantier 2/6).

Usage : python3 check_reconfigure.py --stub <pulsar-frontend-stub.cpp>
Vérifie que l'implémentation de la voie reconfigure est présente et conforme
au design (branche Anaïs-Recherche-pulsar-idr-reconfigure), et que les
erreurs connues du DRAFT phase 1 / chantier 3 sont absentes.

Contrôle négatif attendu : sur le stub main pristine (a80a4c5b), les checks
1-10 échouent (fonction absente) et les checks 11-14 passent (garde-fous).
"""
import argparse, re, sys

CHECKS = []

def check(n, desc, ok):
    CHECKS.append((n, desc, bool(ok)))

def strip_code(s):
    """Retire commentaires // et /* */, littéraux "..." et 'x' (approximatif
    mais suffisant pour un comptage d'accolades)."""
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if s.startswith("//", i):
            j = s.find("\n", i)
            i = n if j == -1 else j
        elif s.startswith("/*", i):
            j = s.find("*/", i + 2)
            i = n if j == -1 else j + 2
        elif c == '"':
            j = i + 1
            while j < n and s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            i = min(j + 1, n)
        elif c == "'":
            j = i + 1
            while j < n and s[j] != "'":
                j += 2 if s[j] == "\\" else 1
            i = min(j + 1, n)
        else:
            out.append(c)
            i += 1
    return "".join(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stub", required=True)
    args = ap.parse_args()
    src = open(args.stub, encoding="utf-8").read()
    code = strip_code(src)

    # --- Présence : membres snapshot (atomiques, à côté de videoEncoder) ---
    check(1, "membre videoEncoderIsNvenc (atomic<bool>)",
          re.search(r"std::atomic<bool>\s+videoEncoderIsNvenc\{false\};", src) is not None)
    check(2, "membre videoEncoderIsCqp (atomic<bool>)",
          re.search(r"std::atomic<bool>\s+videoEncoderIsCqp\{false\};", src) is not None)
    check(3, "membre takeIdrReconfigureEnabled (atomic<bool>)",
          re.search(r"std::atomic<bool>\s+takeIdrReconfigureEnabled\{false\};", src) is not None)
    check(4, "méthode requestTakeIdrOnTake déclarée dans la classe",
          "void requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId);" in src)
    check(5, "méthode requestTakeIdrOnTake définie",
          "void PulsarFrontendAPI::requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId)" in src)
    check(6, "obs_encoder_update(videoEncoder, settings) dans la méthode",
          "obs_encoder_update(videoEncoder, settings);" in src)
    check(7, "site d'appel après le bloc vendor dans OnDualLaneCutCommitted",
          "self->requestTakeIdrOnTake(sceneSwitchTakeId, frameId);" in src)
    check(8, "env PULSAR_TAKE_IDR_RECONFIGURE lu au setup (opt-in, défaut off)",
          'parse_env_bool(std::getenv("PULSAR_TAKE_IDR_RECONFIGURE")) == EnvBool::Enabled' in src)
    check(9, "rate control effectif : fallback x264 force CBR dans le snapshot",
          'const std::string effectiveRateControl = encoderFallback ? "CBR" : rateControl;' in src)
    rel = src.find("obs_encoder_release(videoEncoder);")
    check(10, "teardown efface les 3 flags avant le release de l'encodeur",
          rel != -1
          and src.find("videoEncoderIsNvenc.store(false") != -1
          and src.find("videoEncoderIsNvenc.store(false") < rel
          and src.find("takeIdrReconfigureEnabled.store(false") != -1
          and src.find("takeIdrReconfigureEnabled.store(false") < rel)

    # --- Garde-fous : erreurs connues du DRAFT, absentes ---
    check(11, "pas de membre videoEncoder_ dupliqué (une seule déclaration, télémétrie)",
          src.count("obs_encoder_t *videoEncoder_ = nullptr;") == 1)
    check(12, "un seul appel obs_encoder_update dans tout le fichier (le hook)",
          code.count("obs_encoder_update(") == 1)
    check(13, "aucun swap d'encodeur (obs_output_set_video_encoder2 absent)",
          "obs_output_set_video_encoder2" not in src)
    check(14, "accolades équilibrées sur tout le fichier (code nettoyé)",
          code.count("{") == code.count("}") and code.count("(") == code.count(")"))

    # --- Contexte : l'ancre réutilisée existe toujours ---
    check(15, "membre videoEncoder pré-existant réutilisé (pas de nouveau pointeur)",
          "obs_encoder_t *videoEncoder = nullptr;" in src)
    check(16, "log de boot [pulsar-take-idr] présent (ARMED/off vérifiable)",
          '"[pulsar-take-idr] reconfigure detour %s (family=%s rate_control=%s encoder=%s)"' in src)

    passed = sum(1 for _, _, ok in CHECKS if ok)
    for n, desc, ok in CHECKS:
        print(f"{'PASS' if ok else 'FAIL'} [{n:02d}] {desc}")
    print(f"\n{passed}/{len(CHECKS)} checks PASS")
    return 0 if passed == len(CHECKS) else 1

if __name__ == "__main__":
    sys.exit(main())
