# Theseus — la publication qui survit au moteur

Proposition d’architecture du 11 août 2026 · [Pulsar Trinity](README.md)

Une cellule d’egress indépendante maintient une publication RTMPS pendant le remplacement du moteur de production. Le premier prototype vise des producteurs H.264/AAC compatibles.

## Architecture

```text
Pulsar génération N ───┐
Pulsar génération N+1 ─┼──► Theseus ─── une RTMPS persistante ───► plateforme
Filler H.264/AAC ──────┘
```

- Theseus possède la stream key et exécute une seule fois TCP/TLS, handshake RTMP, `connect`, `createStream` et `publish`.
- Chaque génération Pulsar publie localement un flux compatible avec des Data Messages AMF privés : `producer_epoch`, parent, `media_contract_hash`, `commit_id`, `prepare|commit|abort`.
- La jambe externe reste strictement standard ; les métadonnées privées ne sont pas transmises aveuglément à Twitch/YouTube.
- Theseus admet une génération candidate, vérifie SPS/PPS, AudioSpecificConfig, résolution, framerate, profile, cadence, DTS/PTS et structure GOP, attend un IDR, la met en buffer puis la commite.
- Les timestamps de la candidate sont transposés dans une timeline aval monotone. Un abort ne touche pas la publication publique.
- Après crash du producteur, un filler H.264/AAC pré-encodé maintient la cadence jusqu’au prochain IDR valide.

## Limites et invariants

- Theseus ne survit pas à sa propre panne ni à une coupure entre lui et la plateforme.
- Le premier MVP ne change pas codec, résolution, framerate, paramètres audio ou contrat média à chaud.
- Un IDR seul ne suffit pas ; l’ensemble du contrat AVC/AAC et l’alignement A/V doivent rester compatibles.
- RTMP ne synchronise pas plusieurs hôtes ; l’horloge monotone de coordination est externe.
- Les ACK RTMP ne prouvent ni décodage ni visibilité côté spectateur.
- Un paquet déjà envoyé ne peut pas être retiré ; une correction rétroactive demande un délai d’egress contrôlé.
- Les stream keys deviennent un actif critique de Theseus ; les producteurs ne doivent jamais les recevoir.
- La continuité de socket ne garantit pas à elle seule la continuité VOD/transcodage côté Twitch/YouTube : preuve réelle obligatoire.

## MVP et falsificateurs

1. Prototype Theseus, faux ingest instrumenté, deux producteurs H.264/AAC compatibles, filler et protocole `prepare/commit/abort`.
2. Réaliser 100 handoffs : un seul handshake/publish aval, handoff sur IDR, DTS monotones, dérive A/V bornée, décodage FFmpeg intégral, attribution de chaque paquet à une génération.
3. Tester ensuite sur Twitch et YouTube en diffusion de test, avec remplacement de `pulsar.exe`, puis kill brutal du producteur.

Falsificateurs durs : reconnexion aval nécessaire, timestamp régressif, erreur de décodage, dérive A/V non bornée, croissance mémoire, nouvelle session plateforme ou rejet systématique des transitions de génération.

## Décision de périmètre

Ne pas construire avant la preuve wire-level : dashboard, replay/timeline supplémentaire, relay générique, bonded RTMP, changement dynamique de codec, réparation rétroactive et redondance multi-machine de Theseus restent hors MVP.

## Intégration dans Trinity

La génération candidate rejoint les sources de [Concordia](concordia.md) et restaure le dernier état cohérent de [Continuum](continuum.md) avant de préparer son flux. Le commit de handoff identifie la génération qui alimente la publication.
