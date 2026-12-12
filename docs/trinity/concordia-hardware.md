# Concordia — interfaces matériel SDI / NDI / ST 2110 / PTP

Statut : **contrats définis et compilés, descripteurs matériel toujours
`implemented=False` pour SDI/NDI/ST 2110/PTP, aucune preuve matériel.**
Depuis (2026-12-11, mergé main `ef2f3a08`) : backend NDI logiciel prêt
(licence Vizrt bloquante, voir `concordia-ndi.md`) et PTP/ST 2110
prouvés en logiciel seulement (voir `concordia-ptp2110-soft.md`) —
aucun claim broadcast. Code : `trinity/concordia/concordia/interfaces.py`
(descripteurs + refus explicite `HardwareUnavailable`) et miroir C++17
`trinity/concordia/include/concordia/interfaces.hpp` (compilé g++ +
MinGW cross-Windows, `scripts/prove_interfaces.py`). Un backend matériel,
le jour où il existe, alimente les mêmes contrats que SRT/RTMP :
`register_source(logical_name, clock_domain, essence_set, transport)`
puis `MediaSample` mesurés (jamais synthétisés) + gaps explicites.

## SDI

- Carte : Blackmagic DeckLink (8K Pro, Quad 2…) ou AJA (Corvid/Kona),
  entrée SDI, slot PCIe, driver installé.
- SDK : DeckLink SDK (Blackmagic, gratuit, API C++ type COM) ou AJA
  NTV2 SDK ; headers + lib au build.
- Référence : entrée genlock/tri-level alimentée par la synchro maison
  pour l'alignement frame-accurate multi-caméras ; sans référence les
  sources free-run et dérivent. `clock_domain = "genlock:<référence>"`.
- Signal : format SDI connu (1080p59.94, 2160p50, 10-bit 4:2:2…) ;
  l'auto-détection doit être vérifiée, `essence_set` = format mesuré.
- Mapping : vidéo + audio embedded + timecode RP188 → essences
  `video`/`audio`, `media_time` depuis le timecode/genlock.

## NDI

- Backend sender+receiver écrit (`concordia/ndi.py`, dlopen du
  runtime opérateur, identité NDI → `source_id` testée), **jamais
  exercé** : gate licence. Détail complet : `concordia-ndi.md`.
- SDK : NDI SDK 6.4 (Vizrt) ; formulaire + lien e-mail + acceptation
  de la licence par Mathias, redistribution encadrée (seuil
  commercial 50 kUSD/12 mois). Aucune réimplémentation libre
  interopérable (GStreamer/DistroAV chargent le même SDK ;
  oximedia-ndi = format filaire inventé, rejeté sur source).
- Réseau : LAN gigabit+, découverte mDNS/multicast autorisée,
  ~100–250 Mb/s par flux 1080p budgétés ; échoue silencieusement sur
  Wi-Fi congestionné.
- Source : un vrai émetteur NDI sur le même subnet/VLAN.
- Horloge : timestamps émetteur ≠ PTP ; `clock_domain =
  "ndi:<sender-clock>"` doit le dire.

## ST 2110

- NIC : 25/100 GbE avec timestamping PTP matériel (classe Mellanox
  ConnectX / Intel E810), kernel-bypass ou stack type Rivermax pour
  le 2110-20 plein débit (~3 Gb/s par flux 1080p59 non compressé).
- PTP : grandmaster ST 2059-2 + boundary/transparent clocks, réseau
  média dédié A/B redondant (ST 2022-7 → `redundant_legs`).
- Contrôle : NMOS IS-04/IS-05 (registry + connexion), SDP par essence
  (2110-20 vidéo, -30 audio, -40 ancillary). Essences séparées, une
  seule identité Concordia. `clock_domain = "ptp:<domaine>"`.

## PTP / genlock (service d'horloge, pas une gateway média)

- Grandmaster PTP (GPS ou horloge maison), profil ST 2059-2/AES67,
  numéro de domaine convenu. Concordia consomme le temps, il ne
  fabrique pas de grandmaster.
- Horloge hôte : NIC + driver exposant un PHC (`ptp4l`/`phc2sys` sous
  Linux, driver vendeur sous Windows) pour mesurer offset/délai.
- Mesure : offset-from-master et path-delay journalisés en continu ;
  Concordia ne stampe `ptp:<domaine>` que tant que |offset| reste sous
  le seuil convenu (cible 1 µs, alarme > 10 µs). Un label PTP sans
  offset mesuré serait une fausse affirmation.
- Contrat de lecture : `PtpClockReading` (domaine, offset_ns,
  mean_path_delay_ns, grandmaster_id, locked) — Python et C++.

## Ce qui reste à faire le jour du matériel

1. Choisir une carte SDI + SDK, écrire le backend contre
   `ISampleSink` (C++) ou le gateway Python, prouver format/timecode.
2. Licence NDI acceptée par Mathias + `scripts/prove_ndi.py` sur
   runtime officiel (VPS/LAN, UDP libre), prouver découverte +
   frames comptées + latence + identité stable.
3. Réseau 2110/PTP complet (grandmaster, A/B, NMOS) : chantier infra,
   pas un incrément logiciel.
