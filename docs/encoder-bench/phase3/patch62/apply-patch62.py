#!/usr/bin/env python3
"""Applique le patch 62 (fichier 0065) aux sources du fork OBS et de Pulsar.

Usage :
  python3 apply-patch62.py --obs-dir <checkout ZabLaboratory/obs-studio @ bd73b922>
                           --pulsar-dir <checkout ZabLaboratory/Pulsar @ main>
                           [--check-only]

Ne fait que des remplacements de chaines exactes, chacun verifie
(occurrence unique, sinon arret). Ne pousse rien, ne touche pas a main.
Avec --check-only, verifie seulement que chaque ancre existe une fois.

Apres application, generer les fichiers .patch (format-patch, git am) avec :
  git -C <obs-dir> diff -- libobs/obs-encoder.h libobs/obs.h libobs/obs-encoder.c \
      plugins/obs-x264/obs-x264.c plugins/obs-nvenc/nvenc-internal.h plugins/obs-nvenc/nvenc.c
  git -C <pulsar-dir> diff -- plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp

Ancres verifiees au pin bd73b922 (fork) et sur main 66bff3f3 (Pulsar),
2026-12-09. Voir PATCH62-AVANCEMENT-2026-12-09.md pour les corrections
apportees au DRAFT raffine de phase 2 (chantier 3) :
  [C6] 0062 deja pris -> fichier 0065 (62e fichier du stack).
  [C7] struct nvenc_data vit dans nvenc-internal.h, pas nvenc.h (inexistant).
  [C8] Pas de nouveau membre stub : PulsarFrontendAPI possede deja
      videoEncoder (:3856), pose au setup, efface au teardown.
  [C9] Numeros de ligne du DRAFT raffine corriges (branche par defaut ->
      pin) : obs-encoder.h fin de struct :350, obs.h ROI :2313-2322,
      nvenc encode_base :1272, EOS :1024.
  [C10] os_atomic_* n'est visible ni dans obs-x264.c ni dans nvenc.c :
       ajout explicite de #include <util/threading.h> (les helpers vivent
       dans util/threading-windows.h / threading-posix.h, inclus via
       util/threading.h).
"""
import argparse
import sys

OBS_EDITS = []   # (path, name, old, new)
PULSAR_EDITS = []


def edit(lst, path, name, old, new):
    lst.append((path, name, old, new))


# ------------------------------------------------------------------ libobs
edit(OBS_EDITS, "libobs/obs-encoder.h", "H1-callback",
     "\t/** Audio encoder only: Returns padding, in samples, that must be skipped at the start of the stream. */\n"
     "\tuint32_t (*get_priming_samples)(void *data);\n"
     "};",
     "\t/** Audio encoder only: Returns padding, in samples, that must be skipped at the start of the stream. */\n"
     "\tuint32_t (*get_priming_samples)(void *data);\n"
     "\n"
     "\t/**\n"
     "\t * Pulsar patch 0065 - optional, append-only (never insert above).\n"
     "\t * Request an IDR on the next encoded frame.\n"
     "\t * NULL = unsupported; obs_encoder_request_keyframe() returns false.\n"
     "\t * Thread-safety: called from the scene-switch thread, consumed on\n"
     "\t * the encoder thread. Implementations set a flag here and clear it\n"
     "\t * when the forced keyframe is emitted (x264: pic.b_keyframe ;\n"
     "\t * NVENC: NV_ENC_PIC_FLAG_FORCEIDR). Must not block, must not\n"
     "\t * reconfigure the encoder.\n"
     "\t * @return true if the request was accepted, false otherwise.\n"
     "\t */\n"
     "\tbool (*request_keyframe)(void *data);\n"
     "};")

edit(OBS_EDITS, "libobs/obs.h", "H2-api",
     "/** Get ROI increment, encoders must rebuild their ROI map if it has changed */\n"
     "EXPORT uint32_t obs_encoder_get_roi_increment(const obs_encoder_t *encoder);\n",
     "/** Get ROI increment, encoders must rebuild their ROI map if it has changed */\n"
     "EXPORT uint32_t obs_encoder_get_roi_increment(const obs_encoder_t *encoder);\n"
     "\n"
     "/* Pulsar patch 0065: request an IDR on the next encoded frame.\n"
     " * Returns false if the encoder does not declare the request_keyframe\n"
     " * callback (QSV/AMF in v1) or if the request is refused. Thread-safe\n"
     " * from any thread (the Take): the dispatch only sets a flag, consumed\n"
     " * by the encoder on the next encode. No bitrate side effect, no\n"
     " * reconfigure, no stream cut. The IDR lands on the frame encoded just\n"
     " * after the call (0 to 1 frame after the Take). */\n"
     "EXPORT bool obs_encoder_request_keyframe(obs_encoder_t *encoder);\n")

edit(OBS_EDITS, "libobs/obs-encoder.c", "H3-dispatch",
     "uint32_t obs_encoder_get_roi_increment(const obs_encoder_t *encoder)\n"
     "{\n"
     "\treturn encoder->roi_increment;\n"
     "}\n",
     "uint32_t obs_encoder_get_roi_increment(const obs_encoder_t *encoder)\n"
     "{\n"
     "\treturn encoder->roi_increment;\n"
     "}\n"
     "\n"
     "/* Pulsar patch 0065. */\n"
     "bool obs_encoder_request_keyframe(obs_encoder_t *encoder)\n"
     "{\n"
     "\tif (!obs_encoder_valid(encoder, \"obs_encoder_request_keyframe\"))\n"
     "\t\treturn false;\n"
     "\t/* No callback = no support (QSV/AMF v1). No capability bit. */\n"
     "\tif (!encoder->info.request_keyframe)\n"
     "\t\treturn false;\n"
     "\treturn encoder->info.request_keyframe(encoder->context.data);\n"
     "}\n")

# ------------------------------------------------------------------ x264
edit(OBS_EDITS, "plugins/obs-x264/obs-x264.c", "X1-include",
     "#include <util/platform.h>\n#include <obs-module.h>",
     "#include <util/platform.h>\n#include <util/threading.h>\n#include <obs-module.h>")

edit(OBS_EDITS, "plugins/obs-x264/obs-x264.c", "X2-field",
     "\tuint32_t roi_increment;\n\tfloat *quant_offsets;",
     "\tuint32_t roi_increment;\n"
     "\t/* Pulsar patch 0065: set by obs_x264_request_keyframe() on the\n"
     "\t * Take thread, consumed in obs_x264_encode(). os_atomic_* (idiom\n"
     "\t * obs-encoder.c:22): a torn bool would only shift the IDR by one\n"
     "\t * frame, never crash. */\n"
     "\tvolatile bool request_keyframe;\n"
     "\tfloat *quant_offsets;")

edit(OBS_EDITS, "plugins/obs-x264/obs-x264.c", "X3-function",
     "\tobsx264->roi_increment = increment;\n}\n\nstatic bool obs_x264_encode(void *data, struct encoder_frame *frame, struct encoder_packet *packet,",
     "\tobsx264->roi_increment = increment;\n}\n\n/* Pulsar patch 0065. */\n"
     "static bool obs_x264_request_keyframe(void *data)\n"
     "{\n"
     "\tstruct obs_x264 *obsx264 = data;\n"
     "\tos_atomic_set_bool(&obsx264->request_keyframe, true);\n"
     "\treturn true;\n"
     "}\n\n"
     "static bool obs_x264_encode(void *data, struct encoder_frame *frame, struct encoder_packet *packet,")

edit(OBS_EDITS, "plugins/obs-x264/obs-x264.c", "X4-consume",
     "\tif (frame)\n\t\tinit_pic_data(obsx264, &pic, frame);\n\n\tif (obs_encoder_has_roi(obsx264->encoder))",
     "\tif (frame)\n\t\tinit_pic_data(obsx264, &pic, frame);\n\n"
     "\t/* Pulsar patch 0065: forced IDR at the Take. pic.b_keyframe = 1 is\n"
     "\t * the documented x264 API to force an IDR on this frame; the flag\n"
     "\t * is consumed here, exactly once. */\n"
     "\tif (frame && os_atomic_load_bool(&obsx264->request_keyframe)) {\n"
     "\t\tos_atomic_set_bool(&obsx264->request_keyframe, false);\n"
     "\t\tpic.b_keyframe = 1;\n"
     "\t}\n\n"
     "\tif (obs_encoder_has_roi(obsx264->encoder))")

edit(OBS_EDITS, "plugins/obs-x264/obs-x264.c", "X5-info",
     "\t.encode = obs_x264_encode,\n\t.update = obs_x264_update,\n\t.get_properties = obs_x264_props,",
     "\t.encode = obs_x264_encode,\n\t.update = obs_x264_update,\n"
     "\t.request_keyframe = obs_x264_request_keyframe, /* Pulsar patch 0065 */\n"
     "\t.get_properties = obs_x264_props,")

# ------------------------------------------------------------------ nvenc
edit(OBS_EDITS, "plugins/obs-nvenc/nvenc-internal.h", "N1-include",
     "#include <util/deque.h>\n#include <opts-parser.h>",
     "#include <util/deque.h>\n#include <opts-parser.h>\n#include <util/threading.h>")

edit(OBS_EDITS, "plugins/obs-nvenc/nvenc-internal.h", "N2-field",
     "\tint8_t *roi_map;\n\tsize_t roi_map_size;\n\tuint32_t roi_increment;\n",
     "\tint8_t *roi_map;\n\tsize_t roi_map_size;\n\tuint32_t roi_increment;\n"
     "\n"
     "\t/* Pulsar patch 0065: set by nvenc_request_keyframe() on the Take\n"
     "\t * thread, consumed in nvenc_encode_base(). os_atomic_* (idiom\n"
     "\t * obs-encoder.c:22). */\n"
     "\tvolatile bool request_keyframe;\n")

edit(OBS_EDITS, "plugins/obs-nvenc/nvenc.c", "N3-function",
     "\tparams->qpDeltaMapSize = (uint32_t)map_size;\n}\n\nbool nvenc_encode_base(struct nvenc_data *enc, struct nv_bitstream *bs, void *pic, int64_t pts,",
     "\tparams->qpDeltaMapSize = (uint32_t)map_size;\n}\n\n/* Pulsar patch 0065. */\n"
     "static bool nvenc_request_keyframe(void *data)\n"
     "{\n"
     "\tstruct nvenc_data *enc = data;\n"
     "\tos_atomic_set_bool(&enc->request_keyframe, true);\n"
     "\treturn true;\n"
     "}\n\n"
     "bool nvenc_encode_base(struct nvenc_data *enc, struct nv_bitstream *bs, void *pic, int64_t pts,")

edit(OBS_EDITS, "plugins/obs-nvenc/nvenc.c", "N4-consume",
     "\tparams.outputBitstream = bs->ptr;\n\tparams.frameIdx = (uint32_t)pts;\n\n\tif (enc->non_texture) {",
     "\tparams.outputBitstream = bs->ptr;\n\tparams.frameIdx = (uint32_t)pts;\n\n"
     "\t/* Pulsar patch 0065: forced IDR at the Take. NV_ENC_PIC_FLAG_FORCEIDR\n"
     "\t * is the documented per-frame NVIDIA flag (the forceIDR = 1 in\n"
     "\t * nvenc_update :110 lives only in the reconfigure path); the flag\n"
     "\t * is consumed here, exactly once. No resetEncoder, no reconfigure,\n"
     "\t * rate-control state preserved. */\n"
     "\tif (os_atomic_load_bool(&enc->request_keyframe)) {\n"
     "\t\tos_atomic_set_bool(&enc->request_keyframe, false);\n"
     "\t\tparams.encodePicFlags |= NV_ENC_PIC_FLAG_FORCEIDR;\n"
     "\t}\n\n"
     "\tif (enc->non_texture) {")

# Les six infos NVENC (h264/hevc/av1 x tex/soft) partagent la meme ligne
# .update : traitees par N5-counted ci-dessous.

# Les six `.update = nvenc_update,` sont identiques : un seul remplacement
# compte (exactement 6 occurrences, toutes dans les six infos - verifie
# au pin : nvenc.c:1399, 1420, 1441, 1460, 1478, 1496).
COUNTED_EDITS = [
    ("plugins/obs-nvenc/nvenc.c", "N5-infos-x6",
     "\t.update = nvenc_update,\n", 6,
     "\t.update = nvenc_update,\n\t.request_keyframe = nvenc_request_keyframe, /* Pulsar patch 0065 */\n"),
]

# ------------------------------------------------------------------ stub
edit(PULSAR_EDITS, "plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp", "S1-hook",
     "        if (rollbackNow)\n"
     "            vendor->freezeAfterFrontendRollback();\n"
     "    }\n"
     "\n"
     "    blog(LOG_INFO, \"[pulsar-dual-lane] TakeCommitted count=%llu frame_id=%llu pts_ns=%llu \"",
     "        if (rollbackNow)\n"
     "            vendor->freezeAfterFrontendRollback();\n"
     "    }\n"
     "\n"
     "    /* Pulsar patch 0065 (chantier \"patch libobs no 62\"): forced IDR at\n"
     "     * the Take. The Take was just committed at the frame boundary,\n"
     "     * frameId/ptsNs known. The IDR lands on the next encoded frame\n"
     "     * (0 to 1 frame after the cut). A refusal (QSV/AMF, callback\n"
     "     * absent) is NOT an error: the Take continues, GOP long + scenecut\n"
     "     * takes over (default path, chantier 1). Never block the Take on\n"
     "     * the encoder. videoEncoder is the PulsarFrontendAPI member\n"
     "     * (setup assigns it, teardown nulls it before release) - no new\n"
     "     * member, no telemetry relay (telemetry only retains the encoder\n"
     "     * when tracing is enabled). */\n"
     "    if (self->videoEncoder) {\n"
     "        if (!obs_encoder_request_keyframe(self->videoEncoder))\n"
     "            blog(LOG_INFO, \"[pulsar-scene-switch] Take %s frame %llu: \"\n"
     "                   \"IDR request refused (encoder without keyframe support) - \"\n"
     "                   \"GOP long + scenecut applies\",\n"
     "                   sceneSwitchTakeId.c_str(), (unsigned long long)frameId);\n"
     "    }\n"
     "\n"
     "    blog(LOG_INFO, \"[pulsar-dual-lane] TakeCommitted count=%llu frame_id=%llu pts_ns=%llu \"")


def apply_edits(root, edits, check_only):
    import os
    by_file = {}
    for path, name, old, new in edits:
        by_file.setdefault(path, []).append((name, old, new))
    for path, file_edits in by_file.items():
        full = os.path.join(root, path)
        with open(full, encoding="utf-8") as f:
            text = f.read()
        for name, old, new in file_edits:
            count = text.count(old)
            if count != 1:
                print(f"FAIL {name}: ancre trouvee {count} fois (attendu 1) dans {path}")
                sys.exit(1)
            if not check_only:
                text = text.replace(old, new)
            print(f"ok {name} ({path})")
        if not check_only:
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)


def apply_counted(root, edits, check_only):
    import os
    for path, name, old, expected, new in edits:
        full = os.path.join(root, path)
        with open(full, encoding="utf-8") as f:
            text = f.read()
        count = text.count(old)
        if count != expected:
            print(f"FAIL {name}: ancre trouvee {count} fois (attendu {expected}) dans {path}")
            sys.exit(1)
        if not check_only:
            text = text.replace(old, new)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
        print(f"ok {name} ({path}, {count} occurrences)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--obs-dir", required=True)
    ap.add_argument("--pulsar-dir", required=True)
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args()
    apply_edits(args.obs_dir, OBS_EDITS, args.check_only)
    apply_counted(args.obs_dir, COUNTED_EDITS, args.check_only)
    apply_edits(args.pulsar_dir, PULSAR_EDITS, args.check_only)
    print("toutes les ancres appliquees" if not args.check_only else "toutes les ancres presentes (check-only)")


if __name__ == "__main__":
    main()
