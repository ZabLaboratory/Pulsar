# Concordia — NDI logiciel : backend prêt, gate licence (2026-12-11)

Statut : **backend sender+receiver écrit et testé (29/29), jamais
exercé contre un vrai runtime NDI.** Le seul blocage est la licence :
le SDK officiel s'obtient après formulaire (e-mail d'entreprise,
lien de téléchargement envoyé par e-mail) et acceptation de la
licence Vizrt NDI SDK par le licencié — acceptation qui revient à
Mathias. Aucun SDK téléchargé, aucune licence acceptée à sa place,
aucun binaire/header SDK committé, aucun contournement (lien direct,
wheel bundlant libndi, etc.).

## Ce qui existe

- `trinity/concordia/concordia/ndi.py` — chargement du runtime
  opérateur par dlopen/ctypes (`CONCORDIA_NDI_LIB`,
  `NDI_RUNTIME_DIR_V6/V5`, chemins standard), vérification des
  symboles `NDIlib_*`, découverte (`find_create_v2`), sender
  (`send_create`, pattern UYVY animé + compteur de frame, audio
  48 kHz stéréo), receiver (`recv_create_v3`, BGRX, highest
  bandwidth), comptage des deux côtés, latence depuis le timecode
  émetteur. Runtime absent → `HardwareUnavailable` avec la procédure
  d'obtention, zéro frame fabriquée.
- Identité durable : nom NDI annoncé `HOST (Camera 1)` →
  `logical_name = ndi-host-camera-1-<hash8>` (slug + hash du nom
  complet). IP/port (`p_url_address`) = transport, jamais identité :
  même nom après changement d'adresse → même `source_id` Concordia
  (testé). Nom opérateur explicite prioritaire (`cam-07`).
  `clock_domain = "ndi:sender-clock"` (timestamps émetteur ≠ PTP).
  `essence_set` construit depuis le format **mesuré** au receiver.
- `scripts/prove_ndi.py` — preuve complète en une commande (voir
  plus bas), enregistrement Concordia optionnel (`--db`, 30 frames
  brutes d'évidence max ; le plein débit raw n'a pas sa place dans
  le store SQLite).
- Plomberie validée contre un stub ABI local (hors repo, `/tmp`,
  explicitement **pas** NDI) : 90/90 vidéo, 90/90 audio, compteurs
  90/90, identité enregistrée, 30 samples. Ça prouve notre code de
  comptage/enregistrement, pas l'interopérabilité NDI.

## Licence — faits vérifiés 2026-12-11

- Page officielle développeurs : SDK **6.4**, usages permis
  (intégration logicielle commerciale et personnelle, matériel
  commercial) ; licence commerciale séparée pour l'Advanced SDK
  (tous formats en émission, certification, support).
- Obtention : formulaire avec e-mail d'entreprise → lien envoyé par
  e-mail → installeur Linux (`Install_NDI_SDK_v6_Linux.tar.gz`) avec
  acceptation de la licence dans l'installeur. C'est l'étape qui
  exige Mathias.
- Accord SDK (texte public) : licence non exclusive, royalty-free
  pour développer des Products ; au-delà de **50 000 USD de revenu
  brut / 12 mois** sur les produits bundlés, accord commercial et
  redevance ; exclusions (appliances, embarqué) = accord commercial ;
  aucun fichier du SDK redistribuable sauf ceux identifiés comme
  tels ; lien https://ndi.video/ près des usages NDI dans le produit
  et la doc ; marque NDI® de Vizrt NDI AB ; outils NDI non
  redistribuables (lier vers ndi.video/tools). NDI 6 : modèle
  SKU/License ID par produit pour les licenciés commerciaux —
  à clarifier avec Vizrt avant toute distribution commerciale.
- Conséquence repo : runtime chargé dynamiquement depuis
  l'installation de l'opérateur (modèle DistroAV/GStreamer), rien de
  bundlé. Avant de livrer Pulsar avec NDI : relecture licence +
  décision Mathias (seuil commercial, attribution, License ID).

## Voies libres évaluées, rejetées sur preuve

- **GStreamer `gst-plugin-ndi`** (MPL-2.0, gst-plugins-rs) : charge le
  SDK NDI au runtime (`NDI_RUNTIME_DIR_V6/V5`). Même gate licence,
  pas une alternative libre au protocole.
- **DistroAV, ndi-python, cyndilib** : wrappers/dlopen du runtime
  officiel. Même gate.
- **`oximedia-ndi`** (Apache-2.0, se dit clean-room) : rejeté après
  lecture du source — format filaire inventé (magic `0x4E444920`
  « NDI », version 1, métadonnées JSON), aucun rapport avec le
  protocole NDI réel (métadonnées XML, pas de tel magic). Sender↔
  receiver de cette crate ne prouverait que son propre protocole.
- Aucune réimplémentation libre interopérable connue ; le codec
  SpeedHQ a un décodeur FFmpeg, mais découverte/session/transport
  NDI n'ont pas de spécification publique. Écrire un clone
  interopérable = reverse-engineering hors périmètre et sans émetteur
  de référence pour prouver.

## Réseau — mesuré

- VM : TCP loopback OK ; UDP `sendto` → `PermissionError: [Errno 1]
  Operation not permitted` (127.0.0.1:5353 et 224.0.0.251:5353,
  re-mesuré 2026-12-11). Découverte mDNS impossible en VM ; même avec
  SDK, la preuve VM exigerait Discovery Server / `extra_ips`, ou le
  VPS/LAN (UDP libre, comme la preuve SRT).
- VPS : aucun runtime NDI installé (vérifié par SSH, lecture seule),
  aucun ffmpeg/gstreamer. Installer le SDK sur le VPS = même gate
  licence (acceptation par Mathias), puis preuve loopback là-bas.

## Comment tester (dès SDK fourni par Mathias)

```bash
# 1. Mathias : formulaire https://ndi.video/for-developers/
#    -> lien e-mail -> installeur Linux -> accepter la licence
# 2. Pointer Concordia sur le runtime installé :
export CONCORDIA_NDI_LIB="/path/to/NDI SDK for Linux/lib/x86_64-linux-gnu/libndi.so"
cd trinity/concordia
python3 -m unittest discover -s tests -v
python3 scripts/prove_ndi.py --seconds 10 --db /tmp/concordia-ndi.db
# attendu : ndi_proof ok, received_video >= 95% sent, audio > 0,
# measured_format 640x360@30, latency p50/p95, source_id Concordia
# 1080p : --width 1920 --height 1080 --fps 30 (LAN gigabit)
```

Critère de preuve NDI (pas encore atteint) : sender+receiver sur
runtime officiel, frames comptées des deux côtés, format mesuré,
audio reçu, latence chiffrée, identité Concordia stable après
redémarrage du sender sur un autre port/IP. Tant que ce run n'a pas
eu lieu, `implemented=False` reste dans le descripteur NDI.
