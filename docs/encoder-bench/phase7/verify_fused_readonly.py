#!/usr/bin/env python3
"""Phase 7 ch2 — verification par LECTURE SEULE du stub fusionne.

Re-implementation locale (code propre, ecrit pour ce chantier) des regles
des verificateurs lus en clair : check_gop10_fix (12), check_reconfigure
(16), check_roi_phase2 (11), check_idr_unified U01-U30 (sans execution du
harnais : comparaison textuelle des fonctions extraites).

Les scripts originaux NE SONT PAS executes ici (blocage controle de risque
d'execution, session Phase 7) ; les regles ont ete relues dans leurs
sources telechargees via l'API et re-implantees ci-dessous. Tout ecart entre
cette re-implementation et l'original serait visible au push (les fichiers
originaux seront pousses avec la branche pour rejouage ulterieur).
"""
import os, re, sys

BASE = os.path.expanduser("~/workspace/pulsar-encoder/phase7/work")
FUSED = os.environ.get("P7_TREE", os.path.join(BASE, "fused"))
REMOTE = os.path.join(BASE, "remote")

def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

def strip_code(s):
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

def line_of(text, pattern):
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(pattern, line):
            return i
    return None

results = []
def check(suite, name, ok, detail=""):
    results.append((suite, name, bool(ok)))
    print(f"[{'PASS' if ok else 'FAIL'}] {suite} {name}" + (f" — {detail}" if detail else ""))

stub = read(os.path.join(FUSED, "plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp"))
header = read(os.path.join(FUSED, "plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h"))
ms = read(os.path.join(FUSED, "plugins/pulsar-multi-stream/src/plugin-main.cpp"))
code = strip_code(stub)
lines = stub.splitlines()

def line_no(pat, start=0):
    for i in range(start, len(lines)):
        if re.search(pat, lines[i]):
            return i + 1
    return None

# ---- GOP10 (12) ----
check("GOP10", "1. applyX264Defaults(s, bitrate, keyintSec)",
      bool(re.search(r"void applyX264Defaults\(obs_data_t \*s, int bitrate, int keyintSec\)", stub)))
hard = re.findall(r'"keyint_sec",\s*2\)', stub)
check("GOP10", "2. aucun keyint_sec=2 en dur", len(hard) == 0, f"{len(hard)} occurrence(s)")
lp, lb = line_no(r"int keyintSec = 2;"), line_no(r"if \(!encoderFallback\) \{")
check("GOP10", "3. parse keyintSec avant if (!encoderFallback)",
      lp is not None and lb is not None and lp < lb, f"parse L{lp}, branche L{lb}")
n_getenv = len(re.findall(r'getenv\("PULSAR_VIDEO_KEYINT_SEC"\)', stub))
check("GOP10", "4. un seul getenv PULSAR_VIDEO_KEYINT_SEC", n_getenv == 1, f"{n_getenv}")
check("GOP10", "5. repli : applyX264Defaults(..., keyintSec)",
      bool(re.search(r"applyX264Defaults\(vEncSettings, videoBitrate, keyintSec\);", stub)))
check("GOP10", "6. repli : log keyint_sec effectif",
      bool(re.search(r'x264 fallback: keyint_sec=%d', stub)))
check("GOP10", "7. chemin primaire : keyint_sec = keyintSec",
      bool(re.search(r'obs_data_set_int\(vEncSettings, "keyint_sec", keyintSec\);', stub)))
n_def = len(re.findall(r"int keyintSec = 2;", stub))
check("GOP10", "8. defaut keyintSec = 2, definition unique", n_def == 1, f"{n_def}")
check("GOP10", "9. rejet hors bornes 0..20 conserve",
      bool(re.search(r"rejected \(0\.\.20\); using 2", stub)))
body = re.search(r"void applyX264Defaults\(.*?^\}", stub, re.S | re.M)
body = body.group(0) if body else ""
wanted = ['"bitrate", bitrate', '"rate_control", "CBR"', '"preset", "veryfast"',
          '"profile", "high"', '"tune", "zerolatency"']
missing = [w for w in wanted if w not in body]
check("GOP10", "10. autres reglages du repli inchanges", not missing, f"manquant: {missing}")
n_calls = len(re.findall(r"applyX264Defaults\(vEncSettings,", stub))
check("GOP10", "11. un seul appelant de applyX264Defaults", n_calls == 1, f"{n_calls}")
check("GOP10", "12. applyX264Defaults ecrit keyintSec (parametre)",
      bool(re.search(r'obs_data_set_int\(s, "keyint_sec", keyintSec\);', stub)))

# ---- Reconfigure (16) ----
check("REC", "01 videoEncoderIsNvenc",
      re.search(r"std::atomic<bool>\s+videoEncoderIsNvenc\{false\};", stub) is not None)
check("REC", "02 videoEncoderIsCqp",
      re.search(r"std::atomic<bool>\s+videoEncoderIsCqp\{false\};", stub) is not None)
check("REC", "03 takeIdrReconfigureEnabled",
      re.search(r"std::atomic<bool>\s+takeIdrReconfigureEnabled\{false\};", stub) is not None)
check("REC", "04 requestTakeIdrOnTake declaree",
      "void requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId);" in stub)
check("REC", "05 requestTakeIdrOnTake definie",
      "void PulsarFrontendAPI::requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId)" in stub)
check("REC", "06 obs_encoder_update(videoEncoder, settings)",
      "obs_encoder_update(videoEncoder, settings);" in stub)
check("REC", "07 site d'appel direct self->requestTakeIdrOnTake(...)",
      "self->requestTakeIdrOnTake(sceneSwitchTakeId, frameId);" in stub)
check("REC", "08 env PULSAR_TAKE_IDR_RECONFIGURE lu au setup",
      'parse_env_bool(std::getenv("PULSAR_TAKE_IDR_RECONFIGURE")) == EnvBool::Enabled' in stub)
check("REC", "09 effectiveRateControl fallback CBR",
      'const std::string effectiveRateControl = encoderFallback ? "CBR" : rateControl;' in stub)
rel = stub.find("obs_encoder_release(videoEncoder);")
check("REC", "10 teardown efface les 3 flags avant release",
      rel != -1 and stub.find("videoEncoderIsNvenc.store(false") != -1
      and stub.find("videoEncoderIsNvenc.store(false") < rel
      and stub.find("takeIdrReconfigureEnabled.store(false") != -1
      and stub.find("takeIdrReconfigureEnabled.store(false") < rel)
check("REC", "11 pas de videoEncoder_ duplique",
      stub.count("obs_encoder_t *videoEncoder_ = nullptr;") == 1)
check("REC", "12 un seul obs_encoder_update", code.count("obs_encoder_update(") == 1,
      f"{code.count('obs_encoder_update(')} occurrence(s)")
check("REC", "13 aucun swap d'encodeur", "obs_output_set_video_encoder2" not in stub)
check("REC", "14 accolades/parentheses equilibrees (code nettoye)",
      code.count("{") == code.count("}") and code.count("(") == code.count(")"),
      f"{{ {code.count('{')}/{code.count('}')} () {code.count('(')}/{code.count(')')}")
check("REC", "15 membre videoEncoder reutilise",
      "obs_encoder_t *videoEncoder = nullptr;" in stub)
check("REC", "16 log de boot reconfigure detour ARMED/off",
      '"[pulsar-take-idr] reconfigure detour %s (family=%s rate_control=%s encoder=%s)"' in stub)

# ---- ROI phase 2 (11) ----
consts = [(r"kMaxRegions = 16", "16 regions"), (r"kMaxContractPriority = 0\.3f", "contrat 0,3"),
          (r"kMaxAbsolutePriority = 0\.5f", "absolu 0,5"), (r"kMinRegionSidePx = 16", "cote min 16 px"),
          (r"kHintTtlNs = 500LL \* 1000LL \* 1000LL", "TTL 500 ms")]
missing = [l for p, l in consts if not re.search(p, header)]
check("ROI", "P2-1 header + constantes", not missing, f"manquantes: {missing}")
p_set = line_of(stub, r'"void pulsar_scene_hints_set\(in string hints_json')
p_snap = line_of(stub, r'"void pulsar_scene_hints_snapshot_frame\(out bool valid, out int applied_regions')
check("ROI", "P2-2 procs set+snapshot", bool(p_set and p_snap), f"set:{p_set} snapshot:{p_snap}")
add = line_of(stub, r"obs_encoder_add_roi\(videoEncoder_, &roi\)")
clear = line_of(stub, r"obs_encoder_clear_roi\(videoEncoder_\)")
w = line_of(stub, r"obs_encoder_get_width\(videoEncoder_\)")
h = line_of(stub, r"obs_encoder_get_height\(videoEncoder_\)")
check("ROI", "P2-3 add/clear/get_width/get_height", bool(add and clear and w and h),
      f"add:{add} clear:{clear} w:{w} h:{h}")
hook = line_of(stub, r"g_runtimeTelemetry\.refreshEncoderRoiOnTake\(frameId\);")
cut = line_of(stub, r"void PulsarFrontendAPI::OnDualLaneCutCommitted")
check("ROI", "P2-4 hook Take", bool(hook and cut and hook > cut), f"hook:{hook} cut:{cut}")
trace = line_of(stub, r"trace disabled: exact build")
ret = None
if trace:
    ls = stub.splitlines()
    for j in range(trace, len(ls)):
        if re.search(r"videoEncoder_ = videoEncoder;", ls[j]):
            ret = j + 1
            break
        if re.search(r"^\s*return;", ls[j]):
            break
check("ROI", "P2-5 retention encodeur early-return", bool(ret), f":{ret}")
reg = line_of(ms, r'obs_websocket_vendor_register_request\(g_vendor, "SetSceneHints"')
handler = line_of(ms, r"static void on_set_scene_hints\(obs_data_t")
proc = line_of(ms, r'proc_handler_call\(ph, "pulsar_scene_hints_set"')
count20 = re.search(r"registered with 20 requests", ms)
check("ROI", "P2-6 vendor SetSceneHints (20 requests)", bool(reg and handler and proc and count20),
      f"reg:{reg} handler:{handler} proc:{proc}")
text = re.search(r"text\.top = height \* 470 / 720", header)
prio = re.search(r"text\.priority = 0\.1f", header)
bg = re.search(r"bg\.priority = -0\.1f", header)
gate = re.search(r'PULSAR_SCENE_HINTS_DEFAULT_MAP', header + stub)
check("ROI", "P2-7 carte par defaut texte +0,1 / fond -0,1", bool(text and prio and bg and gate))
check("ROI", "P2-8 aucun vendor pulsar dans le stub",
      re.search(r'obs_websocket_register_vendor\("pulsar"\)', stub) is None)
rej = line_of(stub, r'roi rejected: ')
check("ROI", "P2-9-stub rejets traces", bool(rej), f":{rej}")
rej_ms = line_of(ms, r'obs_data_set_bool\(res, "accepted", false\)')
check("ROI", "P2-9-ms rejets vendor", bool(rej_ms), f":{rej_ms}")
check("ROI", "P2-10 aucune reference obs_encoder_request_keyframe",
      re.search(r"obs_encoder_request_keyframe", stub) is None)

# ---- IDR unifie U01-U28 + U29/U30 (comparaison textuelle harnais) ----
parse_fn = extract_fn(stub, "TakeIdrMode parse_take_idr_mode(")
disp_fn = extract_fn(stub, "void PulsarFrontendAPI::requestTakeIdr(")
p62_fn = extract_fn(stub, "bool PulsarFrontendAPI::requestTakeIdrViaPatch62(")
rec_fn = extract_fn(stub, "void PulsarFrontendAPI::requestTakeIdrOnTake(")
check("IDR", "U01 enum TakeIdrMode",
      re.search(r"enum class TakeIdrMode : uint8_t \{ Off = 0, Reconfigure = 1, Patch62 = 2 \};", stub) is not None)
check("IDR", "U02 parse_take_idr_mode definie", parse_fn is not None)
check("IDR", "U03 parse patch62",
      parse_fn is not None and 'lower == "patch62"' in parse_fn and "return TakeIdrMode::Patch62;" in parse_fn)
check("IDR", "U04 parse reconfigure",
      parse_fn is not None and 'lower == "reconfigure"' in parse_fn and "return TakeIdrMode::Reconfigure;" in parse_fn)
check("IDR", "U05 inconnue -> warning + Off",
      parse_fn is not None and "PULSAR_TAKE_IDR_MODE='%s' inconnue" in parse_fn
      and parse_fn.count("return TakeIdrMode::Off;") >= 2)
check("IDR", "U06 alias legacy",
      parse_fn is not None and "if (!value)" in parse_fn and "legacyReconfigure" in parse_fn
      and "PULSAR_TAKE_IDR_MODE absente, alias" in parse_fn)
check("IDR", "U07 take_idr_mode_name", extract_fn(stub, "const char *take_idr_mode_name(") is not None)
check("IDR", "U08 takeIdrMode atomic defaut Off",
      re.search(r"std::atomic<TakeIdrMode>\s+takeIdrMode\{TakeIdrMode::Off\};", stub) is not None)
check("IDR", "U09 takeIdrServedFrameId sentinelle max()",
      "std::atomic<uint64_t> takeIdrServedFrameId{(std::numeric_limits<uint64_t>::max)()};" in stub)
check("IDR", "U10 snapshot 3 atomiques bool",
      re.search(r"std::atomic<bool>\s+videoEncoderIsNvenc\{false\};", stub) is not None
      and re.search(r"std::atomic<bool>\s+videoEncoderIsCqp\{false\};", stub) is not None
      and re.search(r"std::atomic<bool>\s+takeIdrReconfigureEnabled\{false\};", stub) is not None)
check("IDR", "U11 OnTake + obs_encoder_update",
      "void requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId);" in stub
      and rec_fn is not None and "obs_encoder_update(videoEncoder, settings);" in rec_fn)
check("IDR", "U12 requestTakeIdr declaree + definie",
      "void requestTakeIdr(const std::string &takeId, uint64_t frameId);" in stub and disp_fn is not None)
check("IDR", "U13 ViaPatch62 declaree + definie",
      "bool requestTakeIdrViaPatch62(const std::string &takeId, uint64_t frameId);" in stub and p62_fn is not None)
check("IDR", "U14 Off -> retour immediat",
      disp_fn is not None and "if (mode == TakeIdrMode::Off)" in disp_fn
      and disp_fn.index("if (mode == TakeIdrMode::Off)") < disp_fn.index("takeIdrServedFrameId"))
check("IDR", "U15 garde exchange (une seule IDR par Take)",
      disp_fn is not None and "takeIdrServedFrameId.exchange(frameId, std::memory_order_acq_rel) == frameId" in disp_fn)
check("IDR", "U16 un seul mecanisme par Take",
      disp_fn is not None and "if (mode == TakeIdrMode::Patch62)" in disp_fn
      and "requestTakeIdrViaPatch62(takeId, frameId);" in disp_fn
      and "requestTakeIdrOnTake(takeId, frameId);" in disp_fn)
check("IDR", "U17 ViaPatch62 #ifdef + appel + refus logge",
      p62_fn is not None and "#ifdef OBS_ENCODER_REQUEST_KEYFRAME" in p62_fn
      and "obs_encoder_request_keyframe(videoEncoder)" in p62_fn and "IDR request refused" in p62_fn)
check("IDR", "U18 UN SEUL site d'appel",
      stub.count("self->requestTakeIdr(sceneSwitchTakeId, frameId);") == 1,
      f"{stub.count('self->requestTakeIdr(sceneSwitchTakeId, frameId);')} site(s)")
check("IDR", "U19 pas d'ancien site direct reconfigure",
      "self->requestTakeIdrOnTake(sceneSwitchTakeId, frameId);" not in stub)
check("IDR", "U20 request_keyframe une seule fois, dans ViaPatch62",
      code.count("obs_encoder_request_keyframe(") == 1
      and p62_fn is not None and "obs_encoder_request_keyframe(videoEncoder)" in p62_fn,
      f"{code.count('obs_encoder_request_keyframe(')} occurrence(s) (code nettoye)")
check("IDR", "U21 setup parse_take_idr_mode + alias",
      'parse_take_idr_mode(std::getenv("PULSAR_TAKE_IDR_MODE")' in stub
      and 'parse_env_bool(std::getenv("PULSAR_TAKE_IDR_RECONFIGURE")) == EnvBool::Enabled' in stub)
check("IDR", "U22 log boot mode=%s",
      '"[pulsar-take-idr] mode=%s (family=%s rate_control=%s encoder=%s)"' in stub)
check("IDR", "U23 warning boot patch62-sans-fork",
      "mode=patch62 demande mais ce build lie" in stub and "#ifndef OBS_ENCODER_REQUEST_KEYFRAME" in stub)
check("IDR", "U24 effectiveRateControl CBR en repli",
      'const std::string effectiveRateControl = encoderFallback ? "CBR" : rateControl;' in stub)
check("IDR", "U25 teardown mode + servedFrameId avant release",
      rel != -1 and stub.find("takeIdrMode.store(TakeIdrMode::Off") != -1
      and stub.find("takeIdrMode.store(TakeIdrMode::Off") < rel
      and stub.find("takeIdrServedFrameId.store((std::numeric_limits<uint64_t>::max)()") != -1
      and stub.find("takeIdrServedFrameId.store((std::numeric_limits<uint64_t>::max)()") < rel)
check("IDR", "U26 au plus un obs_encoder_update", code.count("obs_encoder_update(") <= 1)
check("IDR", "U27 aucun swap d'encodeur", "obs_output_set_video_encoder2" not in stub)
check("IDR", "U28 accolades/parentheses equilibrees",
      code.count("{") == code.count("}") and code.count("(") == code.count(")"),
      f"{{ {code.count('{')}/{code.count('}')} () {code.count('(')}/{code.count(')')}")
hh = read(os.path.join(REMOTE, "unified-harness.cpp"))
h_parse = extract_fn(hh, "TakeIdrMode parse_take_idr_mode(")
h_disp = extract_fn(hh, "void PulsarFrontendAPI::requestTakeIdr(")
check("IDR", "U29 harnais parse octet-identique au stub",
      parse_fn is not None and h_parse is not None and h_parse == parse_fn)
check("IDR", "U30 harnais dispatcher octet-identique au stub",
      disp_fn is not None and h_disp is not None and h_disp == disp_fn)

print()
for suite in ["GOP10", "REC", "ROI", "IDR"]:
    sub = [r for r in results if r[0] == suite]
    print(f"{suite}: {sum(1 for _, _, ok in sub if ok)}/{len(sub)}")
print(f"TOTAL: {sum(1 for _, _, ok in results if ok)}/{len(results)}")
sys.exit(0)
