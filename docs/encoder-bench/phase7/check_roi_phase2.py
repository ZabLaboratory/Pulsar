#!/usr/bin/env python3
"""Vérification statique du chantier ROI phase 2 (pulsar:SetSceneHints).

Usage :
  python3 check_roi_phase2.py --pulsar-dir <checkout Pulsar, branche
      Anaïs-Recherche-pulsar-encoder-gop-av1 avec le patch appliqué>

Vérifie, avec fichier + ligne exacte :
  P2-1  header pulsar-scene-hints.h présent, constantes (16 régions,
        contrat 0,3, absolu 0,5, côté min 16 px, TTL 500 ms)
  P2-2  stub : procs pulsar_scene_hints_set + snapshot enregistrés
        dans PulsarRuntimeTelemetry::install()
  P2-3  stub : obs_encoder_add_roi / clear_roi / get_width / get_height
        appelés depuis la télémétrie (pas de videoEncoder_ hors portée)
  P2-4  stub : refreshEncoderRoiOnTake appelé dans OnDualLaneCutCommitted
  P2-5  stub : videoEncoder_ retenu même quand le traçage est désactivé
        (initialize, chemin early-return)
  P2-6  multi-stream : pulsar:SetSceneHints enregistré (20 requests),
        handler + appel proc pulsar_scene_hints_set présents
  P2-7  carte par défaut : bande banc phase 1, priorités libobs
        texte +0,1 / fond -0,1 (signe opposé au qoffset), gate env
  P2-8  le stub n'enregistre AUCUN vendor "pulsar" (il vit dans
        multi-stream) ; seuls pulsar-scene-switch / pulsar-transitions
  P2-9  fail-open : rejets vendor (accepted=false) et rejets stub
        (roi rejected) présents ; pas de crash sur hint malformé
  P2-10 pas d'API obs_encoder_request_keyframe hors dispatcher unifié
        (v2, phase 8 ch. 2 — voir le bloc P2-10 ci-dessous)

Sortie : une ligne PASS/FAIL par check. Code 0 si tout est conforme.

Historique P2-10 :
  v1 (phase 2) : aucune occurrence de obs_encoder_request_keyframe.
     Valable quand l'IDR est en attente (branches ROI seules).
  v2 (phase 8, ch. 2) : le dispatcher unifié (phase 5, branche
     Anaïs-Recherche-pulsar-idr-unified, repris dans la branche finale)
     référence l'API légitimement, exactement une fois, dans
     requestTakeIdrViaPatch62() sous #ifdef OBS_ENCODER_REQUEST_KEYFRAME
     (U17/U20 de check_idr_unified). La v1 échouait donc par conception
     sur toute branche unifiée (final 10/11, unifié 1/11 — phases 6-7).
     La v2 accepte 0 appel (cas ROI seule) ou exactement 1 appel, dans
     le corps de requestTakeIdrViaPatch62, après la garde #ifdef.
     Tout autre appel (2e site, hook DRAFT hors dispatcher, appel nu)
     FAIL — c'est exactement ce que la v1 attrapait (E6 phase 6).
     Commentaires et littéraux exclus du comptage (strip_code, même
     helper que check_reconfigure / check_idr_unified) : le stub final
     mentionne l'API 2 fois en commentaire + 1 fois en littéral de log,
     sans que ce soient des appels.
"""
import argparse
import os
import re
import sys

STUB = "plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp"
HEADER = "plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h"
MS = "plugins/pulsar-multi-stream/src/plugin-main.cpp"

SIG_PATCH62 = ("bool PulsarFrontendAPI::requestTakeIdrViaPatch62("
               "const std::string &takeId, uint64_t frameId)")
GUARD_PATCH62 = "#ifdef OBS_ENCODER_REQUEST_KEYFRAME"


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


def strip_code(s):
    """Retire commentaires // et /* */, littéraux "..." et 'x' (approximatif
    mais suffisant pour un comptage d'appels). Repris tel quel de
    check_reconfigure.py / check_idr_unified.py (même famille)."""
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
    en ignorant commentaires et littéraux pour le comptage d'accolades.
    Retourne None si introuvable. Repris de check_idr_unified.py."""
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pulsar-dir", required=True)
    args = ap.parse_args()
    stub = read(args.pulsar_dir, STUB)
    header = read(args.pulsar_dir, HEADER)
    ms = read(args.pulsar_dir, MS)
    failures = 0

    def check(name, ok, detail):
        nonlocal failures
        print(f"{name}: {'PASS' if ok else 'FAIL'} — {detail}")
        if not ok:
            failures += 1

    # P2-1 : header + constantes
    if header is None:
        check("P2-1", False, f"header absent {HEADER}")
    else:
        consts = [
            (r"kMaxRegions = 16", "16 régions"),
            (r"kMaxContractPriority = 0\.3f", "contrat 0,3"),
            (r"kMaxAbsolutePriority = 0\.5f", "absolu 0,5"),
            (r"kMinRegionSidePx = 16", "côté min 16 px"),
            (r"kHintTtlNs = 500LL \* 1000LL \* 1000LL", "TTL 500 ms"),
        ]
        missing = [label for pat, label in consts if not re.search(pat, header)]
        check("P2-1", not missing,
              f"{HEADER} présent, constantes ok" if not missing else f"constantes manquantes : {missing}")

    if stub is None:
        check("P2-2", False, f"stub absent {STUB}")
        check("P2-3", False, f"stub absent {STUB}")
        check("P2-4", False, f"stub absent {STUB}")
        check("P2-5", False, f"stub absent {STUB}")
        check("P2-8", False, f"stub absent {STUB}")
    else:
        # P2-2 : procs enregistrés
        p_set = line_of(stub, r'"void pulsar_scene_hints_set\(in string hints_json')
        p_snap = line_of(stub, r'"void pulsar_scene_hints_snapshot_frame\(out bool valid, out int applied_regions')
        check("P2-2", bool(p_set and p_snap),
              f"procs set:{p_set} snapshot:{p_snap} ({STUB})" if p_set and p_snap
              else "proc pulsar_scene_hints_set / snapshot non enregistré dans install()")
        # P2-3 : appels encodeur dans la télémétrie
        add = line_of(stub, r"obs_encoder_add_roi\(videoEncoder_, &roi\)")
        clear = line_of(stub, r"obs_encoder_clear_roi\(videoEncoder_\)")
        w = line_of(stub, r"obs_encoder_get_width\(videoEncoder_\)")
        h = line_of(stub, r"obs_encoder_get_height\(videoEncoder_\)")
        check("P2-3", bool(add and clear and w and h),
              f"add_roi:{add} clear_roi:{clear} get_width:{w} get_height:{h}" if add and clear and w and h
              else "appel ROI manquant dans PulsarRuntimeTelemetry")
        # P2-4 : hook Take
        hook = line_of(stub, r"g_runtimeTelemetry\.refreshEncoderRoiOnTake\(frameId\);")
        cut = line_of(stub, r"void PulsarFrontendAPI::OnDualLaneCutCommitted")
        check("P2-4", bool(hook and cut and hook > cut),
              f"hook Take :{hook} dans OnDualLaneCutCommitted :{cut}" if hook and cut
              else "refreshEncoderRoiOnTake non appelé au Take")
        # P2-5 : videoEncoder_ retenu même quand le traçage est désactivé.
        # Exigeant : l'assignation doit se trouver ENTRE le log
        # "trace disabled" et le return qui suit (chemin early-return).
        # Sur le pristine, la seule assignation est APRÈS ce return
        # (chemin normal) : ce check doit FAIL sur le pristine.
        trace = line_of(stub, r"trace disabled: exact build")
        ret = None
        if trace:
            lines = stub.splitlines()
            for j in range(trace, len(lines)):
                if re.search(r"videoEncoder_ = videoEncoder;", lines[j]):
                    ret = j + 1
                    break
                if re.search(r"^\s*return;", lines[j]):
                    break
        check("P2-5", bool(ret),
              f"rétention encodeur avant return trace-disabled :{ret}" if ret
              else "videoEncoder_ non retenu sur le chemin early-return initialize()")
        # P2-8 : pas de vendor "pulsar" dans le stub
        bad_vendor = re.search(r'obs_websocket_register_vendor\("pulsar"\)', stub)
        check("P2-8", not bad_vendor,
              "aucun vendor \"pulsar\" dans le stub (il vit dans multi-stream)" if not bad_vendor
              else "le stub enregistre un vendor \"pulsar\" (doublon avec multi-stream)")
        # P2-9 (stub) : rejets comptés
        rej = line_of(stub, r'roi rejected: ')
        check("P2-9-stub", bool(rej),
              f"rejets stub tracés :{rej}" if rej else "aucun compteur de rejet ROI côté stub")
        # P2-10 (v2, phase 8 ch. 2) : pas d'API IDR hors dispatcher unifié.
        # Comptage sur le code nettoyé (commentaires + littéraux exclus) :
        # 0 appel = cas ROI seule (validation) ; exactement 1 appel, dans
        # requestTakeIdrViaPatch62() sous #ifdef OBS_ENCODER_REQUEST_KEYFRAME
        # = cas unifié (final, unified). Tout le reste FAIL.
        code = strip_code(stub)
        calls = list(re.finditer(r"obs_encoder_request_keyframe\s*\(", code))
        if not calls:
            check("P2-10", True,
                  "aucun appel à obs_encoder_request_keyframe (IDR en attente, cas ROI seule)")
        else:
            body = extract_fn(code, SIG_PATCH62)
            if body is None:
                check("P2-10", False,
                      f"{len(calls)} appel(s) à obs_encoder_request_keyframe mais "
                      "requestTakeIdrViaPatch62 introuvable (appel hors dispatcher)")
            else:
                m_start = code.find(SIG_PATCH62)
                m_end = m_start + len(body)
                inside = [m for m in calls if m_start <= m.start() < m_end]
                guard = code.find(GUARD_PATCH62, m_start, m_end)
                guarded = guard != -1 and (len(inside) == 1 and guard < inside[0].start())
                ok = len(calls) == 1 and len(inside) == 1 and guarded
                check("P2-10", ok,
                      f"{len(calls)} appel(s) au total, {len(inside)} dans "
                      "requestTakeIdrViaPatch62, garde #ifdef OBS_ENCODER_REQUEST_KEYFRAME "
                      f"{'avant l appel' if guarded else 'absente ou apres l appel'}"
                      if ok else
                      f"appel IDR hors dispatcher : {len(calls)} appel(s) au total, "
                      f"{len(inside)} dans requestTakeIdrViaPatch62, garde #ifdef "
                      f"{'ok' if guarded else 'absente ou mal placee'} — "
                      "le DRAFT / hook hors dispatcher ne doit pas être appliqué")

    if ms is None:
        check("P2-6", False, f"multi-stream absent {MS}")
        check("P2-7", False, "header absent, carte par défaut non vérifiable")
        check("P2-9-ms", False, f"multi-stream absent {MS}")
    else:
        # P2-6 : vendor + handler + proc
        reg = line_of(ms, r'obs_websocket_vendor_register_request\(g_vendor, "SetSceneHints"')
        handler = line_of(ms, r"static void on_set_scene_hints\(obs_data_t")
        proc = line_of(ms, r'proc_handler_call\(ph, "pulsar_scene_hints_set"')
        count20 = re.search(r"registered with 20 requests", ms)
        check("P2-6", bool(reg and handler and proc and count20),
              f"register:{reg} handler:{handler} proc:{proc} 20 requests:ok" if reg and handler and proc and count20
              else "SetSceneHints incomplet (register/handler/proc/compteur 20)")
        # P2-9 (ms) : rejets fail-open
        rej = line_of(ms, r'obs_data_set_bool\(res, "accepted", false\)')
        check("P2-9-ms", bool(rej),
              f"rejets vendor (accepted=false) :{rej}" if rej else "aucun rejet fail-open côté vendor")

    if header is not None:
        # P2-7 : carte par défaut (bande banc phase 1, signe libobs)
        text = re.search(r"text\.top = height \* 470 / 720", header)
        prio = re.search(r"text\.priority = 0\.1f", header)
        bg = re.search(r"bg\.priority = -0\.1f", header)
        gate = re.search(r'PULSAR_SCENE_HINTS_DEFAULT_MAP', header + (stub or ""))
        check("P2-7", bool(text and prio and bg and gate),
              "carte par défaut : bande 470..650/720 x 60..1220/1280, texte +0,1 / fond -0,1, gate env"
              if text and prio and bg and gate else "carte par défaut incorrecte ou gate env absent")
    else:
        check("P2-7", False, "header absent, carte par défaut non vérifiable")

    total = 11
    print(f"\n{total - failures}/{total} checks conformes à l'état documenté")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
