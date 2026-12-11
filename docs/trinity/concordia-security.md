# Concordia — revue sécurité ingest (2026-12-11)

Surface : deux listeners d'ingest (SRT/UDP, RTMP/TCP via ffmpeg), un
egress TCP MPEG-TS (relay), un registre/frame-store SQLite, un parser
MPEG-TS/PES maison. Aucun service exposé par défaut hors loopback.

## Findings corrigés

| # | Finding | Correction |
|---|---|---|
| 1 | Bind implicite | Bind `127.0.0.1` par défaut ; non-loopback refusé sans `--allow-remote` explicite ; host = IP littérale uniquement (pas de DNS) |
| 2 | SRT sans auth | Passphrase libsrt (AES) via variable d'environnement `CONCORDIA_SRT_PASSPHRASE` uniquement (≥10 car.), jamais en argument CLI de Concordia, jamais loggée/stockée (redaction dans stderr ffmpeg) ; bind distant SRT refusé sans passphrase. Prouvé sur VPS : mauvaise passphrase → sender exit 251, 0 sample stocké |
| 3 | Injection via nom logique (URL RTMP, clé registre) | Alphabet strict `^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$`, appliqué gateway + store + relay ; app RTMP validée pareil |
| 4 | Ports non validés | 1–65535, type int |
| 5 | Essence déclarée absurde (codec/résolution/fps) | Admission : codec vidéo ∈ {h264, hevc}, audio ∈ {aac}, largeur 16–7680, hauteur 16–4320, fps 1–240 ; refus = `admission_state=rejected` |
| 6 | AU géante → mémoire non bornée | Cap AU 4 Mio dans le parser (drop compté + gap `oversize_drop`), cap payload store 8 Mio, buffer parser 1 Mio avec resync comptée |
| 7 | PES malformé (adaptation field, header length, pas de PTS) | Bornes vérifiées, AU sans PTS droppée et comptée (`dropped_no_pts`) |
| 8 | Flood de frames | Rate-limit par essence (fenêtre 5 s, tolère les rafales de transport bufferisé, plafonne le flood soutenu), file backpressure bornée 4096, drops comptés + gaps agrégés (`rate_limit_drop`, `backpressure_drop`) — jamais silencieux, jamais mémoire non bornée |
| 9 | PTS dupliqué → crash ingest | Drop compté `dropped_duplicate`, l'ingest continue |
| 10 | Tempête d'epochs sur perte | Saut avant ≤30 s = gap `sequence_skip` explicite (missing count connu) ; epoch seulement régression / discontinuité TS / saut >30 s / reconnexion / format |
| 11 | Registre lisible par tous | DB SQLite en `0600` sur POSIX (garde `os.name`, no-op Windows) |
| 12 | Shell injection via ffmpeg | `subprocess` sans shell, argv construit, binaire vérifié (`shutil.which`/fichier) |
| 13 | Egress relay ouvert | Même règle de bind que l'ingest (loopback par défaut) ; un seul client à la fois |

## Risques résiduels documentés (non corrigés, assumés)

- **RTMP sans authentification** : le listener ffmpeg RTMP n'a ni auth
  ni chiffrement. Loopback ou réseau de confiance/tunnel uniquement ;
  `--allow-remote` RTMP = décision opérateur explicite. Pour un ingest
  distant authentifié : SRT + passphrase.
- **Passphrase SRT dans l'argv de ffmpeg** : Concordia la reçoit par
  l'environnement, mais ffmpeg la prend dans son URL, donc visible
  dans `ps` local pendant la session. Mitigation : machine mono-
  opérateur, passphrase par show, rotation. Un backend libsrt natif
  supprimerait ce résidu.
- **Essence déclarée vs mesurée** : l'admission valide l'essence
  déclarée par l'opérateur ; le codec/résolution réels du flux ne sont
  pas re-mesurés (pas de parsing SPS). Un émetteur authentifié peut
  envoyer un autre format sous le même nom : l'identité tient, le
  `format_hash` déclaratif peut mentir. À fermer par mesure SPS/PMT
  dans un backend natif.
- **Un seul émetteur par listener** : ffmpeg `-listen` accepte une
  connexion ; pas de multiplexage multi-source sur un port (un gateway
  par source logique, par design).
- **DoS local** : un processus local peut saturer CPU/disque via un
  ingest loopback valide ; les caps bornent mémoire et débit, pas le
  disque (éviction bornée disponible `--max-frames`).
- **SQLite** : pas de chiffrement au repos ; `0600` + disque de la
  machine de régie. Les payloads sont le média du show, pas des secrets.
