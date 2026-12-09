# Check-list PC Windows — bench encodeur Pulsar, phase 1
# PC : Desktop-6DJBJGG, RTX 3070, Windows. Test Vision le soir même :
# branche Anaïs-Recherche-vision-144fps, tête e35be22 (143,3 fps Linux).
# Fichier prêt à exécuter, étape par étape, dans PowerShell.
# Durée estimée : ~1 h (dont 20 min de vérifications préalables).

## 0. Point bloquant connu AVANT de commencer
# La RTX 3070 est une Ampere : NVENC 7e génération, H.264 + HEVC seulement.
# NVENC AV1 exige Ada Lovelace (RTX 40xx, 8e génération). QSV AV1 exige
# Intel Arc / Core Ultra. Sur CE PC, NVENC AV1 est donc INTESTABLE —
# l'étape 2 ci-dessous le prouve par l'erreur, elle ne le contourne pas.
# Les mesures NVENC AV1 devront se faire ailleurs (machine RTX 40 ou VM
# cloud GPU) ; ici on mesure NVENC H.264/HEVC, x264 Take-aware, ROI et
# zéro-copie. Ne pas annoncer de gain AV1 matériel depuis ce PC.

## 1. Vérifications préalables (10 min, tout noter)
nvidia-smi
ffmpeg -version
ffmpeg -encoders 2>&1 | Select-String -Pattern "nvenc|qsv|av1"
ffmpeg -h encoder=av1_nvenc 2>&1 | Select-String -Pattern "Encoder|not found|Unknown"
ffmpeg -h encoder=h264_nvenc 2>&1 | Select-String -Pattern "preset|tune"
ffmpeg -filters 2>&1 | Select-String -Pattern "libvmaf"
# Attendu : h264_nvenc + hevc_nvenc présents, av1_nvenc ABSENT ou
# "Unknown encoder", libvmaf ABSENT sauf si ffmpeg full build installé.
# Si libvmaf absent : télécharger le modèle vmaf_v0.6.1.json
# (https://github.com/Netflix/vmaf) et le passer en -model_path ;
# sinon, qualité = PSNR/SSIM uniquement, le dire dans les résultats.

## 2. Preuve d'absence NVENC AV1 (2 min, à consigner)
ffmpeg -y -f lavfi -i testsrc=size=1280x720:rate=30:duration=2 -c:v av1_nvenc -preset p7 -f null -
# Attendu sur RTX 3070 : erreur (encodeur indisponible / aucun device AV1).
# Copier-coller l'erreur exacte dans les résultats, ne pas la paraphraser.

## 3. Source de test (réutiliser le banc Linux, mêmes frames)
# Copier depuis la VM : ~/workspace/pulsar-encoder/bench/source_lossless.mkv
# (10 s, 720p30, 300 frames, Takes aux frames 75/150/225)
# ou régénérer sur place : python bench.py ne régénère que la source si
# source_lossless.mkv est absent (les encodes A-G sont lents, ne pas tout
# relancer : ne lancer que les variantes ci-dessous).
$SRC = ".\source_lossless.mkv"

## 4. Matrice ffmpeg (même source, mêmes métriques que le banc Linux)
# Pour chaque variante : noter débit (taille x 8 / 10 s), PSNR moyen,
# PSNR bande texte (crop 1160:180:60:470), keyframes (ffprobe),
# vitesse d'encodage (fps). Commande keyframes :
# ffprobe -v error -select_streams v:0 -show_entries frame=key_frame -of csv=p=0 <fichier>
# Attendu Take-aware : keyframes 0, 75, 150, 225.

# 4a. Référence stock (A) — x264 CBR 2500k, GOP 2 s
ffmpeg -y -i $SRC -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 2500k -bufsize 2500k -g 60 -sc_threshold 40 -profile:v high -pix_fmt yuv420p -an out\A_stock.mkv
# 4b. Take-aware + réserve VBV (H) — GOP 10 s, IDR aux Takes, maxrate 4000k
ffmpeg -y -i $SRC -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 4000k -bufsize 4000k -g 300 -sc_threshold 0 -force_key_frames "expr:eq(n,75)+eq(n,150)+eq(n,225)" -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\H_take_vbv4k.mkv
# 4c. Take-aware + réserve VBV + preset medium (J) — record / qualité max
ffmpeg -y -i $SRC -c:v libx264 -preset medium -tune zerolatency -b:v 2500k -maxrate 4000k -bufsize 4000k -g 300 -sc_threshold 0 -force_key_frames "expr:eq(n,75)+eq(n,150)+eq(n,225)" -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\J_take_vbv4k_medium.mkv
# 4d. ROI texte seule (L) — addroi, bande texte qoffset -0.1
ffmpeg -y -i $SRC -vf "addroi=x=60:y=470:w=1160:h=180:qoffset=-0.1" -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 2500k -bufsize 2500k -g 300 -sc_threshold 0 -force_key_frames "expr:eq(n,75)+eq(n,150)+eq(n,225)" -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\L_roi_text.mkv
# 4e. ROI combinée (K) — texte -0.1 puis fond +0.1 (deux addroi chaînés)
ffmpeg -y -i $SRC -vf "addroi=x=60:y=470:w=1160:h=180:qoffset=-0.1,addroi=x=0:y=0:w=1280:h=720:qoffset=0.1" -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 2500k -bufsize 2500k -g 300 -sc_threshold 0 -force_key_frames "expr:eq(n,75)+eq(n,150)+eq(n,225)" -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\K_roi_combined.mkv
# 4f. NVENC H.264 p7 tune ll (live) — CBR 6000k, GOP 10 s, 0 B-frame
ffmpeg -y -i $SRC -c:v h264_nvenc -preset p7 -tune ll -rc cbr -b:v 6000k -maxrate 6000k -bufsize 6000k -g 300 -bf 0 -profile:v high -pix_fmt yuv420p -an out\NVENC_h264_p7_ll.mkv
# 4g. NVENC H.264 p7 tune hq (qualité max, hors live)
ffmpeg -y -i $SRC -c:v h264_nvenc -preset p7 -tune hq -rc cbr -b:v 6000k -maxrate 6000k -bufsize 6000k -g 300 -bf 2 -profile:v high -pix_fmt yuv420p -an out\NVENC_h264_p7_hq.mkv
# 4h. NVENC HEVC p7 tune ll (référence qualité, pas Twitch)
ffmpeg -y -i $SRC -c:v hevc_nvenc -preset p7 -tune ll -rc cbr -b:v 6000k -maxrate 6000k -bufsize 6000k -g 300 -bf 0 -profile:v main -pix_fmt yuv420p -an out\NVENC_hevc_p7_ll.mkv

## 5. Qualité par variante (PSNR global + bande texte + VMAF si dispo)
# PSNR global : ffmpeg -i $SRC -i <enc> -filter_complex "[0:v][1:v]psnr" -f null -
# PSNR bande texte : ajouter crop=1160:180:60:470 des deux côtés avant psnr.
# VMAF (si libvmaf + modèle) :
# ffmpeg -i $SRC -i <enc> -lavfi "[0:v][1:v]libvmaf=model_path=vmaf_v0.6.1.json:log_path=vmaf_<variante>.json" -f null -
# SSIM : même pattern avec le filtre ssim.

## 6. Pulsar lui-même (live, pas ffmpeg) — env à tester, un spawn par ligne
# Chaque spawn : noter GetCapabilities (encoders[], active_encoder) et
# GetVideoSettings en retour, puis 100 Takes de chauffe + 100 mesurés.
# 6a. Stock : PULSAR_VIDEO_ENCODER=x264 (défaut, GOP 2 s)
# 6b. Take-aware : PULSAR_VIDEO_ENCODER=x264 ; PULSAR_VIDEO_KEYINT_SEC=10
#     (scenecut défaut x264 ; IDR forcée au Take INDISPONIBLE — voir §7)
# 6c. NVENC live : PULSAR_VIDEO_ENCODER=nvenc ; PULSAR_VIDEO_PRESET=p7 ;
#     PULSAR_VIDEO_RATE_CONTROL=CBR ; PULSAR_VIDEO_KEYINT_SEC=10 ;
#     PULSAR_VIDEO_BITRATE=6000 ; PULSAR_NVENC_LOW_LATENCY=1
# 6d. NVENC qualité : idem 6c avec PULSAR_NVENC_LOW_LATENCY=0
# (PULSAR_VIDEO_PRESET=p7 est le défaut NVENC ; p5 est le défaut affiché
#  dans nvenc-compat.c:111 pour les shims jim_nvenc — vérifier dans les
#  logs quel preset a réellement été appliqué.)

## 7. Latence Take p95 (sonde #253) — protocole docs/issue-253-latency-study.md
# 100 Takes de chauffe + 100 Takes mesurés, 1080p60, RTMP loopback.
# Mesure : p95 du premier repère décodé. Référence logicielle 73–78 ms.
# Noter p50/p95 par variante (6a/6b/6c/6d). Un gain < 10 ms n'est pas un gain.

## 8. Zéro-copie D3D11 — pas de bascule par env, mesure seulement
# Aucun knob ne l'active/désactive aujourd'hui. Mesurer via la télémétrie
# existante (patch 0016, étapes vidéo) : latence encode + CPU pendant les
# spawns 6a–6d. Ne pas annoncer de gain zéro-copie sans mesure A/B.
# Le travail surfaces possédées / fences reste à faire (piste P3).

## 9. À rapporter (fichier résultats, chiffres bruts, pas de résumé seul)
# - §1/§2 : sorties exactes (nvidia-smi, encoders, erreur AV1)
# - §4 : débit / PSNR / PSNR texte / keyframes / fps par variante
# - §5 : VMAF si dispo, sinon "VMAF absent"
# - §6 : capabilities + settings par spawn, keyframes mesurées aux Takes ?
# - §7 : latence Take p50/p95 par variante
# - §8 : latence encode + CPU (zéro-copie : mesure seulement)
