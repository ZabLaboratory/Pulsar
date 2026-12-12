#!/usr/bin/env python3
"""Verificateur statique - unification IDR (objectif 2, phase 5, chantier 1).

Usage : python3 check_idr_unified.py --stub <pulsar-frontend-stub.cpp>
            [--harness <idr-unified-harness.cpp>] [--expect patched|pristine]

Verifie que le stub unifie les deux mecanismes IDR (patch62 + reconfigure)
sous PULSAR_TAKE_IDR_MODE, avec un seul site d'appel et une seule IDR par
Take, et que les erreurs connues (conflit d'ancre phase 4, redondance IDR,
hook incompilable contre libobs stock) sont absentes.

Controle negatif attendu : sur le stub main pristine (a80a4c5b), les checks
de presence 01-25 echouent et les checks d'absence 26-28 passent.
"""
import argparse
import re
import sys


def strip_code(s):
    """Retire commentaires // et /* */, litteraux "..." et 'x' (approximatif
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


def extract_fn(src, signature):
    """Extrait le corps d'une fonction (signature -> accolade fermante),
    en ignorant commentaires et litteraux pour le comptage d'accolades.
    Retourne None si introuvable."""
    start = src.find(signature)
    if start == -1:
        return None
    brace = src.find("{", start)
    if brace == -1:
        return None
    depth, i, n = 0, brace, len(src)
    while i < n:
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j == -1 else j
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        c = src[i]
        if c == '"':
            j = i + 1
            while j < n and src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            i = min(j + 1, n)
            continue
        if c == "'":
            j = i + 1
            while j < n and src[j] != "'":
                j += 2 if src[j] == "\\" else 1
            i = min(j + 1, n)
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return src[start:i + 1]
        i += 1
    return None


CHECKS = []


def check(n, desc, ok):
    CHECKS.append((n, desc, bool(ok)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stub", required=True)
    ap.add_argument("--harness", default=None)
    ap.add_argument("--expect", choices=["patched", "pristine"], default="patched")
    args = ap.parse_args()
    src = open(args.stub, encoding="utf-8").read()
    code = strip_code(src)
    patched = args.expect == "patched"

    def want(n, desc, ok):
        # Sur pristine, un check de presence doit ECHOUER pour prouver que
        # le verificateur detecte l'absence ; on inverse l'attente.
        check(n, desc, ok if patched else not ok)

    parse_fn = extract_fn(src, "TakeIdrMode parse_take_idr_mode(")
    disp_fn = extract_fn(src, "void PulsarFrontendAPI::requestTakeIdr(")
    p62_fn = extract_fn(src, "bool PulsarFrontendAPI::requestTakeIdrViaPatch62(")
    rec_fn = extract_fn(src, "void PulsarFrontendAPI::requestTakeIdrOnTake(")

    # --- Mode : enum + parseur ------------------------------------------------
    want("U01", "enum TakeIdrMode (Off/Reconfigure/Patch62)",
         re.search(r"enum class TakeIdrMode : uint8_t \{ Off = 0, Reconfigure = 1, Patch62 = 2 \};", src) is not None)
    want("U02", "parse_take_idr_mode definie", parse_fn is not None)
    want("U03", "parse: \"patch62\" -> Patch62",
         parse_fn is not None and 'lower == "patch62"' in parse_fn
         and "return TakeIdrMode::Patch62;" in parse_fn)
    want("U04", "parse: \"reconfigure\" -> Reconfigure",
         parse_fn is not None and 'lower == "reconfigure"' in parse_fn
         and "return TakeIdrMode::Reconfigure;" in parse_fn)
    want("U05", "parse: valeur inconnue -> warning + Off",
         parse_fn is not None and "PULSAR_TAKE_IDR_MODE='%s' inconnue" in parse_fn
         and parse_fn.count("return TakeIdrMode::Off;") >= 2)
    want("U06", "parse: MODE absente + alias PULSAR_TAKE_IDR_RECONFIGURE=1 -> Reconfigure",
         parse_fn is not None and "if (!value)" in parse_fn
         and "legacyReconfigure" in parse_fn
         and "PULSAR_TAKE_IDR_MODE absente, alias" in parse_fn)
    want("U07", "take_idr_mode_name definie",
         extract_fn(src, "const char *take_idr_mode_name(") is not None)
    want("U08", "membre takeIdrMode atomic<TakeIdrMode> defaut Off",
         re.search(r"std::atomic<TakeIdrMode>\s+takeIdrMode\{TakeIdrMode::Off\};", src) is not None)
    want("U09", "membre takeIdrServedFrameId atomic<uint64_t> sentinelle max()",
         "std::atomic<uint64_t> takeIdrServedFrameId{(std::numeric_limits<uint64_t>::max)()};" in src)
    want("U10", "snapshot voie 3 reutilise (3 atomiques bool)",
         re.search(r"std::atomic<bool>\s+videoEncoderIsNvenc\{false\};", src) is not None
         and re.search(r"std::atomic<bool>\s+videoEncoderIsCqp\{false\};", src) is not None
         and re.search(r"std::atomic<bool>\s+takeIdrReconfigureEnabled\{false\};", src) is not None)

    # --- Les trois methodes ----------------------------------------------------
    want("U11", "requestTakeIdrOnTake declaree + definie + obs_encoder_update dedans",
         "void requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId);" in src
         and rec_fn is not None and "obs_encoder_update(videoEncoder, settings);" in rec_fn)
    want("U12", "requestTakeIdr declaree + definie",
         "void requestTakeIdr(const std::string &takeId, uint64_t frameId);" in src
         and disp_fn is not None)
    want("U13", "requestTakeIdrViaPatch62 declaree + definie",
         "bool requestTakeIdrViaPatch62(const std::string &takeId, uint64_t frameId);" in src
         and p62_fn is not None)

    # --- Dispatcher : unicite --------------------------------------------------
    want("U14", "dispatcher: mode Off -> retour immediat",
         disp_fn is not None and "if (mode == TakeIdrMode::Off)" in disp_fn
         and disp_fn.index("if (mode == TakeIdrMode::Off)") < disp_fn.index("takeIdrServedFrameId"))
    want("U15", "dispatcher: garde takeIdrServedFrameId.exchange (une seule IDR par Take)",
         disp_fn is not None
         and "takeIdrServedFrameId.exchange(frameId, std::memory_order_acq_rel) == frameId" in disp_fn)
    want("U16", "dispatcher: patch62 -> ViaPatch62, sinon -> OnTake (un seul mecanisme)",
         disp_fn is not None and "if (mode == TakeIdrMode::Patch62)" in disp_fn
         and "requestTakeIdrViaPatch62(takeId, frameId);" in disp_fn
         and "requestTakeIdrOnTake(takeId, frameId);" in disp_fn)
    want("U17", "voie patch62: #ifdef OBS_ENCODER_REQUEST_KEYFRAME + appel + refus logge",
         p62_fn is not None and "#ifdef OBS_ENCODER_REQUEST_KEYFRAME" in p62_fn
         and "obs_encoder_request_keyframe(videoEncoder)" in p62_fn
         and "IDR request refused" in p62_fn)
    want("U18", "UN SEUL site d'appel : self->requestTakeIdr(sceneSwitchTakeId, frameId)",
         src.count("self->requestTakeIdr(sceneSwitchTakeId, frameId);") == 1)
    check("U19", "pas d'ancien site direct reconfigure (self->requestTakeIdrOnTake(...TakeId...))",
          "self->requestTakeIdrOnTake(sceneSwitchTakeId, frameId);" not in src)
    want("U20", "obs_encoder_request_keyframe appele une seule fois, dans ViaPatch62",
         code.count("obs_encoder_request_keyframe(") == 1
         and p62_fn is not None and "obs_encoder_request_keyframe(videoEncoder)" in p62_fn)

    # --- Setup / boot -----------------------------------------------------------
    want("U21", "setup: parse_take_idr_mode(getenv PULSAR_TAKE_IDR_MODE, alias legacy)",
         'parse_take_idr_mode(std::getenv("PULSAR_TAKE_IDR_MODE")' in src
         and 'parse_env_bool(std::getenv("PULSAR_TAKE_IDR_RECONFIGURE")) == EnvBool::Enabled' in src)
    want("U22", "log de boot [pulsar-take-idr] mode=%s (family/rate_control/encoder)",
         '"[pulsar-take-idr] mode=%s (family=%s rate_control=%s encoder=%s)"' in src)
    want("U23", "warning boot patch62-sans-fork (OBS_ENCODER_REQUEST_KEYFRAME indefini)",
         "mode=patch62 demande mais ce build lie" in src
         and "#ifndef OBS_ENCODER_REQUEST_KEYFRAME" in src)
    want("U24", "rate control effectif : fallback x264 force CBR dans le snapshot",
         'const std::string effectiveRateControl = encoderFallback ? "CBR" : rateControl;' in src)
    rel = src.find("obs_encoder_release(videoEncoder);")
    want("U25", "teardown efface mode + servedFrameId avant le release de l'encodeur",
         rel != -1
         and src.find("takeIdrMode.store(TakeIdrMode::Off") != -1
         and src.find("takeIdrMode.store(TakeIdrMode::Off") < rel
         and src.find("takeIdrServedFrameId.store((std::numeric_limits<uint64_t>::max)()") != -1
         and src.find("takeIdrServedFrameId.store((std::numeric_limits<uint64_t>::max)()") < rel)

    # --- Garde-fous : erreurs connues, absentes ---------------------------------
    check("U26", "au plus un appel obs_encoder_update dans tout le fichier (la voie 3 ; 0 sur main)",
          code.count("obs_encoder_update(") <= 1)
    check("U27", "aucun swap d'encodeur (obs_output_set_video_encoder2 absent)",
          "obs_output_set_video_encoder2" not in src)
    check("U28", "accolades / parentheses equilibrees sur tout le fichier (code nettoye)",
          code.count("{") == code.count("}") and code.count("(") == code.count(")"))

    # --- Harnais : fragments octet-identiques ------------------------------------
    if args.harness:
        try:
            hh = open(args.harness, encoding="utf-8").read()
        except FileNotFoundError:
            hh = ""
        h_parse = extract_fn(hh, "TakeIdrMode parse_take_idr_mode(")
        h_disp = extract_fn(hh, "void PulsarFrontendAPI::requestTakeIdr(")
        want("U29", "harnais: parse_take_idr_mode octet-identique au stub",
             parse_fn is not None and h_parse is not None and h_parse == parse_fn)
        want("U30", "harnais: requestTakeIdr octet-identique au stub",
             disp_fn is not None and h_disp is not None and h_disp == disp_fn)

    passed = sum(1 for _, _, ok in CHECKS if ok)
    for n, desc, ok in CHECKS:
        print(f"{'PASS' if ok else 'FAIL'} [{n}] {desc}")
    print(f"\n{passed}/{len(CHECKS)} checks PASS (attente: {args.expect})")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
