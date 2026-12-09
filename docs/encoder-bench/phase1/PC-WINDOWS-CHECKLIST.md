# Check-list PC Windows — bench encodeur Pulsar, phase 1 (FINALE)
# PC : Desktop-6DJBJGG, RTX 3070, Windows.
# Contexte : test Vision le soir même, branche Anaïs-Recherche-vision-144fps,
# tête e35be22. Faire le test Vision D'ABORD, ce bench ENSUITE (ne pas
# perturber la mesure Vision avec les spawns Pulsar / encodes).
# Durée estimée : ~1 h 15 – 1 h 30 (prérequis 15 min, matrice ~20 min,
# qualité ~15 min, spawns + latence ~30 min).
# Tout se fait dans PowerShell, depuis UN dossier court sans espace :
#   C:\bench\pulsar
# Fichiers compagnons : measure_quality.ps1 (même dossier, mesures PSNR/SSIM/
# keyframes/VMAF + agrégation results_pc_windows.json, même méthode que
# bench_phase1.py : PSNR par frame via stats file, moyenne + 10 frames
# après chaque Take ; PSNR = moyenne par frame, PAS l'agrégat MSE).
# ZÉRO run CI Lumencast. RIEN dans main Pulsar. NE RIEN POUSSER : les
# résultats restent locaux, le coordinateur fera un seul push groupé.

## 0. NE PAS FAIRE ce soir (hors scope, rappelé à chaque section)
# - AUCUNE commande NVENC AV1 : RTX 3070 = Ampere, NVENC 7e génération,
#   H.264/HEVC seulement. NVENC AV1 exige Ada (RTX 40xx, 8e génération).
#   L'étape 2 le prouve par l'erreur, elle ne le contourne pas.
# - NE PAS appliquer take-idr-roi-hook-DRAFT.patch (brouillon non compilé,
#   l'API obs_encoder_request_keyframe n'existe pas encore — patch libobs
#   n° 62, décision Mathias requise). La ROI côté Pulsar est EN ATTENTE (§8).
# - Pas de QSV : le PC est un Ryzen 7 3800X, pas d'iGPU Intel ; la ROI QSV
#   est de toute façon inatteignable (cap ROI non déclaré, obs-qsv11.c:1299).
# - Pas de modification du code Pulsar, pas de changement d'env permanent :
#   les variables d'env du §6 ne vivent que dans la fenêtre PowerShell du
#   spawn (elles meurent avec elle).

## 1. Vérifications préalables (15 min, tout consigner dans logs\prerequis.txt)
# Ouvrir PowerShell, puis :
Set-Location C:\bench\pulsar
New-Item -ItemType Directory -Force -Name out, metrics, logs | Out-Null
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
nvidia-smi | Tee-Object -FilePath logs\prerequis.txt
ffmpeg -version 2>&1 | Select-Object -First 1 | Tee-Object -Append -FilePath logs\prerequis.txt
ffmpeg -hide_banner -encoders 2>&1 | Select-String -Pattern "nvenc|qsv|av1|libx264|libx265" | Tee-Object -Append -FilePath logs\prerequis.txt
ffmpeg -hide_banner -filters 2>&1 | Select-String -Pattern "libvmaf|addroi" | Tee-Object -Append -FilePath logs\prerequis.txt
Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors | Format-List | Tee-Object -Append -FilePath logs\prerequis.txt
# Pulsar : noter la version lue dans la ligne de démarrage / le log du spawn
# (§6) — attendu Pulsar 3.0.2, libobs épinglée bd73b922 (docs/LIBOBS-CHANGES.md).
# Attendu :
# - nvidia-smi : GeForce RTX 3070, pilote présent.
# - Encoders : h264_nvenc + hevc_nvenc PRÉSENTS, av1_nvenc ABSENT,
#   libx264 présent. QSV absent (normal sur ce PC, voir §0).
# - Filtres : addroi présent ; libvmaf PRÉSENT seulement si build full,
#   sinon ABSENT -> aller au §5.1 (installation VMAF) avant la matrice.
# Si ffmpeg est absent ou trop vieux : installer le build full (voir §5.1),
# puis recommencer ce §1.

## 2. Preuve d'absence NVENC AV1 (2 min, à consigner telle quelle)
ffmpeg -y -f lavfi -i testsrc=size=1280x720:rate=30:duration=2 -c:v av1_nvenc -preset p7 -f null - 2>&1 | Tee-Object -FilePath logs\preuve_av1_absent.txt
# Attendu sur RTX 3070 : erreur ("Unknown encoder 'av1_nvenc'" ou "no AV1
# device" / équivalent). COPIER-COLLER l'erreur exacte dans les résultats,
# ne pas la paraphraser. Si, contre toute attente, l'encode réussit : STOP,
# noter la sortie complète et prévenir le coordinateur (la carte ne serait
# pas une 3070 Ampere) — ne pas en déduire un gain AV1.

## 3. Source de test (5 min)
# Copier depuis la VM : ~/workspace/pulsar-encoder/bench/source_lossless.mkv
# (10 s, 720p30, 300 frames, Takes aux frames 75/150/225, 2 233 295 octets).
# Transfert par le moyen habituel (Tailscale / partage) vers C:\bench\pulsar.
# À défaut : régénérer sur place avec bench.py (nécessite src_frames/).
$SRC = ".\source_lossless.mkv"
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate,nb_frames -show_entries format=duration,size -of default=noprint_wrappers=1 $SRC
# Attendu : width=1280, height=720, r_frame_rate=30/1, nb_frames=300,
# duration=10.000000, size=2233295. Si différent : STOP, mauvaise source.
# Bande texte du BANC SYNTHÉTIQUE (lignes d'overlay y=470..650, x=60..1220) :
# crop=1160:180:60:470. Ce n'est PAS la bande du vrai compteur Vision
# (x 248-808, y 256-376) : ne pas "corriger" le crop, la matrice utilise la
# source synthétique. Le clip réel 60 frames (real_lossless.mkv, 1 s, 720p60)
# n'a pas de Takes : optionnel, voir §4.13.

## 4. Matrice ffmpeg (même source, mêmes métriques que le banc Linux)
# Pour chaque variante : lancer l'encode, noter le "speed=" final affiché
# par ffmpeg (ips = 30 x speed), puis mesurer avec le §5 :
#   .\measure_quality.ps1 -Ref $SRC -Enc out\<fichier> -Tag <Tag> [-EncodeFps <ips>] [-VmafModel <chemin>]
# GOP Take-aware (variantes B/C/D/E/F/G) : keyframes attendues 0, 75, 150, 225.
# -force_key_frames entre guillemets simples, tel quel (les virgules font
# partie de l'expression). Ne pas ajouter -v error : la ligne speed= doit
# rester visible. Sorties dans out\.
# Débits : x264 et NVENC à 2500k CBR pour être COMPARABLES (même consigne).
# Le 6000k NVENC n'est qu'un diagnostic optionnel (§4.12).

# 4a. A stock — x264 CBR 2500k, GOP 2 s (référence = Pulsar actuel)
ffmpeg -y -i $SRC -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 2500k -bufsize 2500k -g 60 -sc_threshold 40 -profile:v high -pix_fmt yuv420p -an out\A_stock.mkv
# 4b. B Take-aware CBR 2500k — GOP 10 s, IDR aux Takes, sans réserve VBV
ffmpeg -y -i $SRC -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 2500k -bufsize 2500k -g 300 -sc_threshold 0 -force_key_frames 'expr:eq(n,75)+eq(n,150)+eq(n,225)' -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\B_take_cbr.mkv
# 4c. H Take-aware + réserve VBV 4000k — GOP 10 s, IDR aux Takes
ffmpeg -y -i $SRC -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 4000k -bufsize 4000k -g 300 -sc_threshold 0 -force_key_frames 'expr:eq(n,75)+eq(n,150)+eq(n,225)' -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\H_take_vbv4k.mkv
# 4d. I Take-aware + réserve VBV 5000k — OPTIONNEL (phase 1 Linux : I ~= H,
#     62,15 vs 62,10 dB, aucun gain ; à sauter si le temps manque)
ffmpeg -y -i $SRC -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 5000k -bufsize 5000k -g 300 -sc_threshold 0 -force_key_frames 'expr:eq(n,75)+eq(n,150)+eq(n,225)' -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\I_take_vbv5k.mkv
# 4e. J Take-aware + VBV 4000k + preset medium — record / qualité max
ffmpeg -y -i $SRC -c:v libx264 -preset medium -tune zerolatency -b:v 2500k -maxrate 4000k -bufsize 4000k -g 300 -sc_threshold 0 -force_key_frames 'expr:eq(n,75)+eq(n,150)+eq(n,225)' -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\J_take_vbv4k_medium.mkv
# 4f. L ROI texte seule — addroi, bande texte qoffset -0.1 (prêt, §8.1)
ffmpeg -y -i $SRC -vf 'addroi=x=60:y=470:w=1160:h=180:qoffset=-0.1' -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 2500k -bufsize 2500k -g 300 -sc_threshold 0 -force_key_frames 'expr:eq(n,75)+eq(n,150)+eq(n,225)' -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\L_roi_text.mkv
# 4g. K ROI combinée — texte -0.1 puis fond +0.1 (deux addroi chaînés)
ffmpeg -y -i $SRC -vf 'addroi=x=60:y=470:w=1160:h=180:qoffset=-0.1,addroi=x=0:y=0:w=1280:h=720:qoffset=0.1' -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -maxrate 2500k -bufsize 2500k -g 300 -sc_threshold 0 -force_key_frames 'expr:eq(n,75)+eq(n,150)+eq(n,225)' -forced-idr 1 -profile:v high -pix_fmt yuv420p -an out\K_roi_combined.mkv
# 4h. NVENC H.264 p5 tune ll — le DÉFAUT réel de Pulsar (preset p5 partout :
#     famille, encodeur 31.0+ et shims compat preset2, stub ~4974-4984)
ffmpeg -y -i $SRC -c:v h264_nvenc -preset p5 -tune ll -rc cbr -b:v 2500k -maxrate 2500k -bufsize 2500k -g 300 -bf 0 -profile:v high -pix_fmt yuv420p -an out\NVENC_h264_p5_ll.mkv
# 4i. NVENC H.264 p7 tune ll — live, qualité max en basse latence
ffmpeg -y -i $SRC -c:v h264_nvenc -preset p7 -tune ll -rc cbr -b:v 2500k -maxrate 2500k -bufsize 2500k -g 300 -bf 0 -profile:v high -pix_fmt yuv420p -an out\NVENC_h264_p7_ll.mkv
# 4j. NVENC H.264 p7 tune hq — qualité max, HORS live (bf 2)
ffmpeg -y -i $SRC -c:v h264_nvenc -preset p7 -tune hq -rc cbr -b:v 2500k -maxrate 2500k -bufsize 2500k -g 300 -bf 2 -profile:v high -pix_fmt yuv420p -an out\NVENC_h264_p7_hq.mkv
# 4k. NVENC HEVC p7 tune ll — référence qualité, PAS Twitch (H.264 exigé)
ffmpeg -y -i $SRC -c:v hevc_nvenc -preset p7 -tune ll -rc cbr -b:v 2500k -maxrate 2500k -bufsize 2500k -g 300 -bf 0 -profile:v main -pix_fmt yuv420p -an out\NVENC_hevc_p7_ll.mkv
# 4l. NVENC H.264 p7 tune ll à 6000k — OPTIONNEL, diagnostic débit seulement
#     (si NVENC à 2500k est nettement sous x264, vérifier si 6000k le sauve)
ffmpeg -y -i $SRC -c:v h264_nvenc -preset p7 -tune ll -rc cbr -b:v 6000k -maxrate 6000k -bufsize 6000k -g 300 -bf 0 -profile:v high -pix_fmt yuv420p -an out\NVENC_h264_p7_ll_6M.mkv
# 4m. OPTIONNEL, clip réel Vision 60 frames (real_lossless.mkv, 1 s, 720p60,
#     SANS Takes) : A et H seulement, sans -force_key_frames, GOP 60 / 600.
#     Sert à vérifier que les gains survivent hors du banc synthétique.
#     (Bande texte réelle x 248-808 / y 256-376 : ne pas utiliser le crop
#     du banc pour ce clip ; mesurer PSNR global + SSIM seulement.)

## 5. Qualité par variante — PSNR global + bande texte + SSIM + VMAF
# Méthode (identique à bench_phase1.py) : PSNR PAR FRAME via stats file,
# moyenne arithmétique + moyenne des 10 frames après chaque Take (75/150/225),
# PSNR bande texte avec le même crop 1160:180:60:470, SSIM (All) depuis stderr.
# Le script fait tout et agrège dans results_pc_windows.json (même schéma
# que results_phase1.json : bitrate_kbps, psnr_avg, ssim_all, psnr_text_band,
# psnr_after_take, psnr_text_after_take, keyframes, encode_fps, vmaf_*).
# Exemple (répéter pour chaque variante, Tag = A, B, H, I, J, L, K,
# NVENC_h264_p5_ll, NVENC_h264_p7_ll, NVENC_h264_p7_hq, NVENC_hevc_p7_ll,
# NVENC_h264_p7_ll_6M) :
.\measure_quality.ps1 -Ref $SRC -Enc out\H_take_vbv4k.mkv -Tag H -EncodeFps 39.1
# -EncodeFps : ips lues sur le "speed=" final de l'encode (ips = 30 x speed).
#   Si oublié, passer 0 : le champ sera 0 et le signaler dans le rapport.
# Les logs bruts restent dans metrics\ : psnr_<Tag>_full.log,
# psnr_<Tag>_text.log, ssim_<Tag>.log, keyframes_<Tag>.txt, vmaf_<Tag>.json.

## 5.1 VMAF — installation si libvmaf absent au §1 (sinon sauter au §5.2)
# 1) Installer le build full (libvmaf inclus) :
winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
#    Si winget échoue : télécharger le build full sur https://www.gyan.dev/ffmpeg/builds/
#    (ffmpeg-release-full), extraire, mettre le dossier bin dans le PATH, puis
#    rouvrir PowerShell et refaire le §1. Si aucune des deux voies ne marche :
#    VMAF = ABSENT, le dire dans les résultats, qualité = PSNR/SSIM seulement.
# 2) Télécharger les 3 fichiers modèle dans C:\bench\pulsar\models\
#    (le .json suffit à libvmaf >= 2.0 ; .pkl + .pkl.model en sécurité pour
#    les builds plus anciens — les 3 dans le même dossier) :
New-Item -ItemType Directory -Force -Name models | Out-Null
Invoke-WebRequest -Uri https://raw.githubusercontent.com/Netflix/vmaf/master/model/vmaf_v0.6.1.json -OutFile models\vmaf_v0.6.1.json
Invoke-WebRequest -Uri https://raw.githubusercontent.com/Netflix/vmaf/master/model/vmaf_v0.6.1.pkl -OutFile models\vmaf_v0.6.1.pkl
Invoke-WebRequest -Uri https://raw.githubusercontent.com/Netflix/vmaf/master/model/vmaf_v0.6.1.pkl.model -OutFile models\vmaf_v0.6.1.pkl.model
Get-ChildItem models\ | Select-Object Name, Length
# 3) Vérifier que le filtre existe maintenant, puis mesurer avec le modèle :
ffmpeg -hide_banner -filters 2>&1 | Select-String "libvmaf"
.\measure_quality.ps1 -Ref $SRC -Enc out\H_take_vbv4k.mkv -Tag H -VmafModel "C:\bench\pulsar\models\vmaf_v0.6.1.json"
#    (répéter -VmafModel pour chaque variante ; le modèle par défaut vmaf_v0.6.1
#    est calibré 1080p HDTV 3H — sur du 720p c'est une indication comparative,
#    pas une note absolue : comparer les variantes ENTRE elles, pas à un seuil
#    universel. Ne jamais inventer un score VMAF si la commande a échoué.)

## 5.2 Référence Linux (phase 1, VM 4 CPU sans GPU) — pour comparer le SENS,
#      pas les chiffres absolus (les PSNR sont des moyennes par frame)
# Var | Débit    | PSNR moy | PSNR texte | Après-Take (75/150/225)      | Keyframes      | ips
# A   | 1 273 kbps | 61,08    | 56,12      | 60,0 / 63,6 / 64,4           | 0,60,120,180,240 | 52,9
# B   | 1 192 kbps | 61,26    | 56,27      | 58,2 / 61,5 / 62,7           | 0,75,150,225     | 50,5
# H   | 1 275,4    | 62,10    | 57,29      | 61,2 / 63,6 / 63,6           | 0,75,150,225     | 39,1
# I   | 1 273,4    | 62,15    | 57,24      | 61,7 / 64,0 / 63,8           | 0,75,150,225     | 39,4
# J   | 1 068,3    | 63,49    | 58,53      | 62,7 / 65,4 / 65,6           | 0,75,150,225     | 23,6
# K   | 1 379,9    | 60,07    | 61,04      | 56,3 / 58,5 / 61,6           | 0,75,150,225     | 41,1
# L   | 1 380,1    | 62,86    | 60,14      | 58,8 / 62,2 / 64,6           | 0,75,150,225     | 31,3
# Enseignements à confirmer/infirmer sur PC : H referme le creux IDR (+2-3 dB
# après-Take vs B) mais annule le gain débit de B ; J meilleur qualité/débit
# (-16 % vs A) mais 23,6 ips sur VM ; K et L coûtent +15,7 % de bits vs B
# (redistribution, pas économie) ; K texte +0,90 dB vs L, global -2,79 dB
# (les deux addroi sont honorés dans ce build ffmpeg/libx264 — l'ancienne
# conclusion "seule la première ROI honorée" ne s'est PAS reproduite).

## 6. Pulsar lui-même (live, pas ffmpeg) — un spawn par ligne, 1080p60
# Chaque spawn = UNE fenêtre PowerShell neuve (les env ne vivent que là),
# depuis le dossier d'installation de Pulsar ; noter la ligne de commande
# exacte utilisée pour lancer pulsar.exe (chemin à compléter sur place —
# ne pas deviner un chemin ici) et le log de démarrage complet dans logs\.
# Après chaque spawn : récupérer GetCapabilities (via Prism / obs-websocket)
# et noter encoders[], active_encoder, fenêtres de bitrate ; vérifier dans
# le log le preset RÉELLEMENT appliqué (piège preset/preset2 : un preset
# inconnu retombe silencieusement sur le défaut, loggé) et la ligne
# NVENC "tune=ull with quality tools preserved" (LOW_LATENCY=1) ou
# "quality profile preserved" (LOW_LATENCY=0).
# Bitrate live : 6000k pour tous les spawns (1080p60, conditions de l'étude
# #253 — différent du 2500k/720p30 de la matrice ffmpeg, c'est voulu).
# 6a. Stock : x264, GOP 2 s (défaut)
$env:PULSAR_VIDEO_ENCODER = "x264"; $env:PULSAR_VIDEO_PRESET = "veryfast"; $env:PULSAR_VIDEO_RATE_CONTROL = "CBR"; $env:PULSAR_VIDEO_KEYINT_SEC = "2"; $env:PULSAR_VIDEO_BITRATE = "6000"
# 6b. Take-aware x264 : GOP 10 s (scenecut défaut x264 ; IDR forcée au Take
#     INDISPONIBLE — pas d'API, voir §8.2 : vérifier si le scenecut seul
#     met les IDR sur les Takes, en enregistrant un extrait et en
#     ffprobant ses keyframes, voir §6.5)
$env:PULSAR_VIDEO_ENCODER = "x264"; $env:PULSAR_VIDEO_PRESET = "veryfast"; $env:PULSAR_VIDEO_RATE_CONTROL = "CBR"; $env:PULSAR_VIDEO_KEYINT_SEC = "10"; $env:PULSAR_VIDEO_BITRATE = "6000"
# 6c. NVENC live : p7 + latence basse (LOW_LATENCY=1 force tune "ull" —
#     ULTRA-low-latency, pas "ll" ; c'est le seul tune basse latence
#     exposé par env côté Pulsar. Le tune "ll" du §4i n'existe qu'en ffmpeg.)
$env:PULSAR_VIDEO_ENCODER = "nvenc"; $env:PULSAR_VIDEO_PRESET = "p7"; $env:PULSAR_VIDEO_RATE_CONTROL = "CBR"; $env:PULSAR_VIDEO_KEYINT_SEC = "10"; $env:PULSAR_VIDEO_BITRATE = "6000"; $env:PULSAR_NVENC_LOW_LATENCY = "1"
# 6d. NVENC qualité : p7, profil qualité (LOW_LATENCY=0 : aucun tune forcé,
#     les réglages qualité de l'encodeur sont préservés)
$env:PULSAR_VIDEO_ENCODER = "nvenc"; $env:PULSAR_VIDEO_PRESET = "p7"; $env:PULSAR_VIDEO_RATE_CONTROL = "CBR"; $env:PULSAR_VIDEO_KEYINT_SEC = "10"; $env:PULSAR_VIDEO_BITRATE = "6000"; $env:PULSAR_NVENC_LOW_LATENCY = "0"
# 6e. NVENC défaut : sans PRESET (doit retomber sur p5) + latence basse —
#     vérifie le défaut réel et le piège preset2 des shims compat
$env:PULSAR_VIDEO_ENCODER = "nvenc"; $env:PULSAR_VIDEO_RATE_CONTROL = "CBR"; $env:PULSAR_VIDEO_KEYINT_SEC = "10"; $env:PULSAR_VIDEO_BITRATE = "6000"; $env:PULSAR_NVENC_LOW_LATENCY = "1"
# Note : PULSAR_NVENC_LOW_LATENCY non défini = ACTIVÉ (tune ull) par défaut
# (stub ~6335-6352, main) : un spawn NVENC sans cette variable est un spawn
# ull, pas un spawn qualité. Pour chaque spawn, noter explicitement la valeur
# (1 / 0 / non définie). x264 : tune zerolatency forcé par le stub.
# 6.5 Preuve keyframes live (spawns 6b/6c/6d/6e) : enregistrer un extrait
#     (sortie record vod_local) contenant au moins 2 Takes, puis :
$frames = ffprobe -v error -select_streams v:0 -show_entries frame=key_frame -of csv=p=0 <extrait_6b.mp4>
0..($frames.Count - 1) | Where-Object { $frames[$_] -eq "1" } | Tee-Object -FilePath logs\keyframes_6b.txt
#     (répéter pour chaque extrait : logs\keyframes_6c.txt, _6d, _6e.)
#     Noter les numéros de frames clés et les numéros de frames des Takes,
#     et dire si elles coïncident (scenecut seul) ou non. Si les IDR ne
#     tombent PAS sur les Takes : c'est un RÉSULTAT (le forçage manque),
#     pas un échec de mesure.

## 7. Latence Take p95 (sonde #253) — protocole exact
# Doc de référence : docs/issue-253-nvenc-chain-study.md dans le checkout
# Pulsar (l'ancienne check-list citait un nom de fichier erroné).
# Conditions : 1080p60, RTMP loopback, DÉCODAGE LOGICIEL (le NVDEC mesuré
# à 153-163 ms est PLUS LENT que le logiciel ici — ne pas l'utiliser).
# Protocole, par spawn (6a/6b/6c/6d/6e) : 100 Takes de CHAUFFE (non comptés)
# puis 100 Takes MESURÉS. Métrique : temps jusqu'au PREMIER REPÈRE DÉCODÉ
# après le Take. Noter p50 et p95, n=100, dans logs\latency_<spawn>.txt
# (une ligne par Take + p50/p95, chiffres bruts, pas de résumé seul).
# La commande exacte de la sonde est celle du doc #253 dans le checkout :
# la reprendre telle quelle, ne pas en inventer une ; vérifier qu'elle
# tourne sur le MÊME binaire Pulsar que le spawn testé.
# Référence logicielle (étude #253) : p95 73-78 ms. Règles de lecture :
# - p95 <= 78 ms : pas de régression (GO latence).
# - p95 <= 68 ms : gain réel (>= 10 ms sous la référence).
# - Un gain < 10 ms n'est PAS un gain (bruit de mesure).
# - Un spawn NVENC dont le p95 dépasse le p95 x264 de > 10 ms = régression
#   à investiguer, pas une validation.

## 8. Zéro-copie D3D11 — MESURE SEULEMENT, aucun knob, aucune bascule
# Aucune variable d'env ne l'active/désactive aujourd'hui. Ne rien tenter
# d'activer : le travail surfaces possédées / fences (piste P3) n'est pas
# fait, et supprimer la copie sans protocole de durée de vie serait
# incorrect (étude #253). Mesurer PENDANT les spawns du §6, par spawn :
# 8.1 Latence d'encodage + CPU : télémétrie existante, patch 0016 (étapes
#     vidéo) et signaux pulsar-runtime-telemetry-* — relever la latence de
#     l'étape encode par spawn et la joindre au logs\latency_<spawn>.txt.
# 8.2 CPU processus Pulsar (boucle à lancer dans une 2e fenêtre PowerShell
#     pendant chaque spawn, 60 s ; % CPU = delta CPU cumulé / durée / cœurs) :
$cores = (Get-CimInstance Win32_Processor).NumberOfLogicalProcessors; $prev = Get-Process -Name pulsar; Start-Sleep -Seconds 10; $cur = Get-Process -Id $prev.Id; "CPU% pulsar (10 s) : $([math]::Round((($cur.CPU - $prev.CPU) / 10 / $cores) * 100, 1)) ; WS Mo : $([math]::Round($cur.WorkingSet64 / 1MB, 1))"
#     (répéter la mesure 3x par spawn et noter les 3 valeurs ; consigner
#     dans logs\cpu_<spawn>.csv : horodatage, CPU%, WorkingSet Mo.)
# 8.3 GPU pendant chaque spawn (dans une 3e fenêtre, arrêter avec Ctrl+C
#     à la fin du spawn ; si un champ est rejeté, le retirer et relancer) :
nvidia-smi --query-gpu=timestamp,utilization.gpu,utilization.memory,memory.used,temperature.gpu,power.draw,encoder.stats.sessionCount,encoder.stats.averageFps,encoder.stats.averageLatency --format=csv -l 5 -f logs\gpu_6c.csv
# 8.4 Gate FUTUR (pas de décision ce soir) : zéro-copie validé seulement si
#     -10 ms p95 latence Take minimum, sinon abandon (innovation §4.3).
#     Ce soir : rapporter les chiffres, ne conclure sur aucun gain.

## 9. ROI — ce qui est prêt, ce qui attend
# 9.1 PRÊT ce soir (ffmpeg, §4f/4g) : variantes L (texte seule) et K
#     (combinée) — aucune dépendance au chantier 2, le filtre addroi
#     suffit. Critères §10.
# 9.2 EN ATTENTE (Pulsar, chantier 2 / décision Mathias) : la ROI via
#     obs_encoder_add_roi() depuis le stub. Le cap EXISTE (libobs
#     OBS_ENCODER_CAP_ROI, obs-x264 et NVENC le déclarent, stub 0 occurrence
#     de "roi" aujourd'hui), mais le hook n'existe pas : le patch DRAFT
#     (take-idr-roi-hook-DRAFT.patch) n'est PAS appliqué et ne doit pas
#     l'être tel quel (il appelle une API à créer). NE PAS tester la ROI
#     côté Pulsar ce soir. Quand le chantier 2 livrera, valider ainsi :
#     spawn 6b + hook actif, carte par défaut fond -0.3 / texte +0.3
#     (priorités du DRAFT ; bornes |priorité| <= 0,3 recommandées, 0,5 absolu),
#     enregistrer un extrait avec 2 Takes, mesurer PSNR bande texte vs 6b
#     sans hook avec le §5 (même crop, même source live), et vérifier dans
#     le log que add_roi n'a pas été refusé (sur QSV ce sera refusé : cap
#     absent — normal, ne pas le compter comme échec Pulsar).
# 9.3 IDR au Take : AUCUNE API dans le fork (grep 0 occurrence de
#     obs_encoder_request_keyframe). Voies en attente de décision Mathias :
#     patch libobs n° 62, recréation d'encodeur au Take, détour reconfigure
#     NVENC (obs_encoder_update bitrate -> IDR, NVENC seul, effet de bord),
#     ou GOP long + scenecut sans forçage. Le §6.5 mesure ce que le
#     scenecut seul fait déjà : c'est la donnée d'entrée de cette décision.

## 10. Critères go / no-go par mesure (décider sur les chiffres, pas au jugé)
# B (Take-aware) : keyframes EXACTEMENT 0, 75, 150, 225, sinon NO-GO
#   (le forçage/scenecut n'a pas fonctionné — investiguer, ne pas moyenner).
# H vs B : PSNR après-Take +>= 1 dB sur >= 2 Takes ET débit <= +10 % vs B
#   -> GO réserve VBV (coût débit documenté). Phase 1 Linux : +2-3 dB
#   après-Take, débit de retour au niveau de A (+7 % vs B) : GO avec coût.
# I vs H : si I ~= H (+-0,2 dB) -> 4000k suffit, I abandonné (confirmé Linux).
# J : ips >= 60 à 720p30 ET PSNR texte >= B +1 dB ET débit <= B -> GO live.
#   Si ips < 60 : NO-GO live, GO record/VOD seulement (Linux : 23,6 ips).
#   Si ips >= 60 seulement à 720p30 : GO live 720p, 1080p60 à re-mesurer.
# K vs L : si K texte >= L texte +0,5 dB avec global >= L global -3 dB ->
#   les deux ROI sont honorées (confirmé Linux : +0,90 dB / -2,79 dB).
#   Si K ~= L : 2e addroi ignoré (ancienne conclusion §5.4, non reproduite
#   en phase 1 — à trancher sur PC). K et L coûtent ~+15,7 % de bits vs B :
#   GO seulement si le gain texte le justifie (redistribution, pas économie).
# NVENC p7 vs p5 (ll, même débit) : p7 doit gagner >= +0,5 dB PSNR texte,
#   sinon garder p5 (défaut Pulsar, moins de risque).
# NVENC vs x264 H (même débit 2500k) : NVENC à moins de 1 dB texte sous H
#   -> GO NVENC live (décharge GPU justifiée) ; > 2 dB sous H -> rester
#   x264 pour la qualité, NVENC seulement si le CPU est le goulot.
# VMAF (si dispo) : confirmation seulement (scores saturés sur ce contenu
#   quasi statique) — GO si aucun candidat ne perd > 1 point VMAF vs A à
#   débit égal ; ne pas décider sur VMAF seul.
# Latence Take (§7) : p95 <= 78 ms GO ; <= 68 ms gain réel ; > 78 ms NO-GO
#   (régression) ; écart NVENC vs x264 > 10 ms = investiguer.
# Zéro-copie (§8) : aucune décision ce soir (mesure seulement).

## 11. À rapporter (fichiers de sortie, noms exacts — chiffres bruts,
#      pas de résumé seul ; tout sous C:\bench\pulsar\)
# - logs\prerequis.txt : nvidia-smi, ffmpeg -version, encoders, filtres, CPU.
# - logs\preuve_av1_absent.txt : erreur exacte de l'étape 2.
# - out\*.mkv : A_stock, B_take_cbr, H_take_vbv4k, I_take_vbv5k (si fait),
#   J_take_vbv4k_medium, L_roi_text, K_roi_combined, NVENC_h264_p5_ll,
#   NVENC_h264_p7_ll, NVENC_h264_p7_hq, NVENC_hevc_p7_ll,
#   NVENC_h264_p7_ll_6M (si fait).
# - metrics\psnr_<Tag>_full.log, metrics\psnr_<Tag>_text.log,
#   metrics\ssim_<Tag>.log, metrics\keyframes_<Tag>.txt,
#   metrics\vmaf_<Tag>.json (si VMAF dispo).
# - results_pc_windows.json : agrégat du script (même schéma que
#   results_phase1.json) + mention explicite "VMAF présent/absent".
# - logs\capabilities_<spawn>.json : GetCapabilities par spawn (6a-6e).
# - logs\latency_<spawn>.txt : 100 valeurs + p50/p95 par spawn (§7).
# - logs\cpu_<spawn>.csv, logs\gpu_<spawn>.csv : mesures §8 par spawn.
# - Extraits record des spawns 6b/6c/6d/6e + numéros de keyframes vs Takes.
# - Une ligne par variante : débit / PSNR / PSNR texte / PSNR après-Take /
#   keyframes / ips / VMAF (si dispo) / verdict GO-NO-GO (§10).
# - Les écarts vs la référence Linux (§5.2) : sens confirmé ou infirmé,
#   avec une phrase par variante, pas de moyenne sans les chiffres.
