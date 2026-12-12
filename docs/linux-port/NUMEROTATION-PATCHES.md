# Numérotation des patches — schéma d'allocation (2026-12-11, état 2026-12-12)

> **État 2026-12-12 : la file 0066–0071 est mergée dans main**
> (`ef2f3a08`, série Linux 34 patches appliqués, CTest 14/14). Les
> fichiers vivent encore dans `patches-linux/` ; leur déplacement dans
> `patches/` reste à faire à l'entrée formelle (voir Conséquences).

## Problème

`patches/` de main va jusqu'à `0065` (présentation D3D11). Hors main,
trois branches revendiquaient les mêmes numéros suivants :

- IDR `obs_encoder_request_keyframe()` : ex-0065, renommé 0066 dans
  `patches-linux/` (itération 4 du socle Linux) ;
- ROI QSV v1 : 0066 sur `Anaïs-Recherche-pulsar-roi-qsv`
  (tête `ece1fc2f`, fichier
  `docs/encoder-bench/phase5/qsv-v1/0066-fix-obs-qsv11-roi-cap-v1.patch`) ;
- présentation OpenGL Linux : 0067, shared-memory-queue POSIX : 0068
  (`patches-linux/`).

Sans règle, chaque entrée dans main renumérote en cascade les
branches restantes et invalide leurs docs/scripts.

## Règle tranchée

1. **Un numéro n'existe que dans la file d'allocation ci-dessous.**
   Une branche ne « revendique » plus un numéro en nommant un fichier :
   elle demande une place dans la file, en append-only.
2. **File append-only, ordre d'entrée dans `patches/` de main = ordre
   de la file.** Un patch nouveau prend le premier numéro libre après
   la file, jamais un numéro déjà alloué, même si un patch alloué est
   abandonné (le numéro reste brûlé, comme les doublons historiques
   0022/0046 montrent que la série tolère les irrégularités — pas les
   réutilisations).
3. **Le fichier de branche porte dès maintenant son numéro alloué**,
   pour que l'entrée dans main soit un déplacement
   `patches-linux/NNNN-… → patches/NNNN-…` sans renommage, sans
   retouche d'en-tête, sans cascade.
4. Ordre de la file : d'abord l'API générique libobs (IDR, consommée
   par tous les encodeurs), puis les caps encodeur (QSV, VAAPI),
   puis la plateforme Linux (présentation, transport). Les patches
   d'une même famille restent groupés ; les dépendances d'application
   (ordre lexical dans `patches/`) sont respectées : aucun patch de la
   file ne dépend textuellement d'un patch placé après lui
   (vérifié par application en séquence, chantier 2).

## File d'allocation

| Numéro | Patch | État | Emplacement actuel |
|---|---|---|---|
| 0066 | IDR `obs_encoder_request_keyframe()` | appliqué série Linux, compilé | `patches-linux/0066-feat-libobs-encoder-request-keyframe.patch` |
| 0067 | ROI QSV v1 (cap sur infos dépréciées) | appliqué série Linux 2026-12-11 (rebase encodeur), hunks octet-identiques branche roi-qsv | `patches-linux/0067-fix-obs-qsv11-roi-cap-v1.patch` (renommé 0066 → 0067 à l'entrée) |
| 0068 | Présentation Program OpenGL/EGL Linux | appliqué série Linux, compilé, probe PASS | `patches-linux/0068-linux-opengl-program-present-diagnostics.patch` (ex-0067) |
| 0069 | shared-memory-queue POSIX + nettoyage orphelins | appliqué série Linux, CTest PASS | `patches-linux/0069-linux-shared-memory-queue-posix.patch` (ex-0068) |
| 0070 | ROI VAAPI (cap + side-data FFmpeg) | appliqué série Linux, mergé (encode réel VAAPI non prouvé, pas de GPU en VM) | `patches-linux/0070-linux-ffmpeg-vaapi-roi.patch` |
| 0071 | Découplage audio/render (snapshot sous lock, rendu hors lock) | appliqué série Linux, prouvé RTMP 35 s | `patches-linux/0071-linux-audio-render-lock-decoupling.patch` |
| 0072+ | libre — prochain patch, quelle que soit la branche | — | demander la place ici d'abord |

## Conséquences appliquées sur cette branche

- Renommages : 0067 → 0068 (présentation), 0068 → 0069 (smq POSIX) ;
  en-têtes de patch, commentaires internes, `scripts/build-linux-fork.sh`,
  `patches-linux/README.md`, `docs/linux-port/INSTALL.md`, tests et
  `CMakeLists.txt` alignés.
- Les rapports d'itération datés (`docs/linux-port/ETAPE4.md`,
  `ETAPE5.md`, `ETAPE7-8.md`) gardent les numéros de leur époque :
  ce sont des archives, pas des références vivantes. Ce fichier est
  la référence vivante.
- Série revérifiée par application complète en séquence depuis le pin
  (compteur du script, **34 avec 0067 et 0071**, build fork 34/34 le
  2026-12-11).
- À l'entrée dans main : déplacer les fichiers dans `patches/` dans
  l'ordre de la file, mettre à jour `docs/LIBOBS-CHANGES.md` et le
  compteur de `patches/README.md` à chaque entrée. Le patch QSV 0067
  entre entre 0066 et 0068 ; s'il entre après 0068/0069, l'ordre
  lexical reste 0066 < 0067 < 0068 < 0069 < 0070, aucune retouche.
