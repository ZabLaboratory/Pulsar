# Theseus complet — hot standby, RTMPS, contrat ZabAuth

Branche d'origine `Anaïs-Recherche-trinite-theseus`. Module isolé `trinity/theseus/`
(Python stdlib uniquement, portable Windows/Linux), non câblé au build
Pulsar. **État 2026-12-12 : mergé dans main (`ef2f3a08`), rien activé
par défaut ; Theseus 16/20, 29/29. L'endpoint stream-key ZabAuth est
implémenté et prouvé contre le réel (29/29 E2E, RTMPS TLSv1.3 après
rotation) mais non déployé : KEK + Go séparé ; refresh token Theseus
(≤ 1 h) reste ouvert. Voir `max-integration.md`.** Suite du MVP (`theseus-mvp.md`, décision stream key ZabAuth de
Mathias, 2026-12-11). Preuves chiffrées : rapport
`TRINITE-THESEUS-COMPLET-2026-12-11.md` (workspace Anaïs).

## Ce qui est implémenté

- **Hot standby + bascule automatique.** Une génération active + une
  standby chaude qui streame en continu vers Theseus. Le GOP courant de la
  standby est pré-bufferé (depuis le dernier IDR, borné 10 s / 32 Mo,
  audio inclus). Bascule sans intervention sur :
  - déconnexion de l'active (crash, `kill -9`) : immédiate ;
  - silence média de l'active > `--watchdog-ms` (défaut 400 ms, moteur
    figé sans EOF) : watchdog.
  À la bascule, le GOP pré-bufferé est rejoué depuis l'IDR, timestamps
  transposés dans la timeline aval monotone. Gap mesuré : **34 ms vidéo /
  57–63 ms audio** (kill et figé), contre 500 ms freeze+silence au MVP.
  Une candidate ne vole jamais l'antenne à une active saine ; contrat
  média différent en `--strict-contract` : standby rejetée.
- **Filler froid réduit** : freeze dernière keyframe à
  `--filler-video-ms` (défaut 200 ms, mesuré 200 ms) + silence AAC à
  cadence normale, quand il n'y a pas de standby.
- **RTMPS** : `--platform-tls` (+ `--platform-ca`, `--platform-server-name`).
  Vérification de certificat **obligatoire et non désactivable**
  (`CERT_REQUIRED`, hostname vérifié, TLS ≥ 1.2). Certificat invalide
  (mauvaise CA, mauvais hostname) : refus avant publication, prouvé.
- **Ingest authentifié** : `THESEUS_INGEST_ID` (identifiant local que le
  moteur présente en playpath, comparaison temps constant, jamais loggé).
  Ingest non-loopback sans identifiant : démarrage refusé.
- **Durcissement** : messages RTMP bornés (16 Mo), parseur AMF0 borné
  (profondeur/longueurs), réponse ZabAuth bornée (64 Ko), corps d'erreur
  ZabAuth jamais loggé, core dumps désactivés (`RLIMIT_CORE=0`, POSIX
  gardé ; Windows : désactiver WER au déploiement).

## ZabAuth réel : état vérifié 2026-12-11

- Repo `ZabLaboratory/ZabAuth` : FastAPI + Postgres, port 4001, derrière
  ZabGate (4000). Routes réelles : `/api/v1/auth/*`,
  `/api/v1/service-tokens` (+ `/exchange`, `/refresh`),
  `/api/v1/show-tokens`, `/api/v1/workload/*`, `/api/v1/tokens/*`,
  `/health`, `/ready`. Service tokens à scope `paths`, identité injectée
  par ZabGate en `X-Authenticated-User/Role`, ZabAuth ne valide pas de JWT
  lui-même (contrat `routes/deps.py`).
- **Aucun endpoint stream-key n'existe** : 0 occurrence `stream_key` dans
  ZabAuth et ZabGate (recherche code org), README ZabAuth explicite :
  « Not a secret store for the platform ». La décision Mathias « stream
  key propriété de ZabAuth » exige donc un nouvel endpoint côté ZabAuth.
- Prod joignable en lecture seule via le VPS : gateway sur
  `127.0.0.1:4000`, `GET /api/v1/auth/me` sans auth → 401
  `{"error":"Missing or invalid Authorization header"}` ; ZabAuth n'écoute
  pas sur l'hôte (4001 fermé, réseau docker interne). Aucun compte de test
  créé en prod, aucune mutation.

## Contrat d'interface ZabAuth (implémenté et prouvé, non déployé)

Aligné sur les conventions réelles (préfixe `/api/v1`, service token à
scope `paths`, rôles `X-Authenticated-*`). Theseus est branché dessus
(`ZabAuthKeyProvider` ; `zabauth_mock.py` ne sert plus qu'aux tests
locaux). **Depuis : endpoint implémenté côté ZabAuth (AES-256-GCM au
repos, capability exacte, audit append-only, fail-closed sans KEK) et
validé contre l'implémentation réelle derrière ZabGate : 29/29 E2E,
publication RTMP puis RTMPS TLSv1.3 après rotation, 0 clé/secret dans
les logs. Non déployé : Go + KEK + provision restent dus.**

```
GET /api/v1/stream-key?destination=<destination_id>
Authorization: Bearer <service token Theseus, scope path /api/v1/stream-key>
→ 200 {"destination": "<destination_id>",
       "stream_key": "<clé plateforme>",
       "key_version": <int monotone>,
       "rotated_at": "<ISO-8601>"}
  Cache-Control: no-store        (obligatoire)
→ 401 token absent/invalide · 403 scope insuffisant
→ 404 destination inconnue · 429 rate-limit · 503 DB/ZabAuth down

POST /api/v1/stream-key/rotate?destination=<destination_id>
Authorization: Bearer <token opérateur (admin/operator), jamais Theseus>
→ 200 {"rotated": "<destination_id>", "key_version": <n+1>}
```

Exigences côté ZabAuth :
- clé stockée chiffrée au repos (pas en clair en DB), jamais loggée,
  jamais renvoyée ailleurs que sur cet endpoint ;
- scope dédié : seul le service token de Theseus (path exact) peut lire ;
  la rotation exige un rôle opérateur, Theseus ne peut pas tourner ;
- audit de chaque lecture/rotation (destination, key_version, identité,
  horodatage — sans la clé) ;
- rate-limit sur la lecture (Theseus ne demande qu'à la publication) ;
- `key_version` monotone : Theseus le logge (jamais la clé) pour tracer
  quelle génération de clé a publié.

Côté Theseus (déjà fait) : HTTPS obligatoire hors loopback, demande au
moment de publier uniquement, mémoire seule, oubliée après le publish,
re-demande à chaque (re)publication donc rotation transparente, erreurs
401/403/404/5xx distinguées sans logguer le corps.

## Lancement (exemple RTMPS)

```bash
export THESEUS_ZABAUTH_TOKEN=<service token Theseus>
export THESEUS_INGEST_ID=<identifiant ingest local>
python3 theseus.py \
  --ingest-host 127.0.0.1 --ingest-port 1935 \
  --platform-host <ingest plateforme> --platform-port 443 \
  --platform-app live --platform-tls \
  --zabauth-url https://<zabgate> --destination <destination_id> \
  --strict-contract
# Moteur Pulsar : rtmp://127.0.0.1:1935/ingest/<THESEUS_INGEST_ID>
# Standby : second moteur, même URL, même contrat média.
```

Windows : Python 3 stdlib uniquement, aucune API POSIX non gardée
(`resource` importé sous garde `sys.platform != "win32"`). Variables
d'environnement via PowerShell (`$env:THESEUS_ZABAUTH_TOKEN=...`).
MSVC sans objet (pas de code natif) ; non testé sur Windows réel (VM Linux).

## Limites assumées

- Theseus ne survit pas à sa propre panne (une seule publication, un seul
  processus) ; pas de redondance multi-machine.
- H.264/AAC uniquement, pas de changement de codec/résolution à chaud.
- La continuité de socket ne garantit pas la continuité VOD/transcodage
  côté Twitch/YouTube : à prouver sur plateforme réelle avec clé réelle
  via ZabAuth une fois l'endpoint déployé (KEK + Go). Refresh du token
  service Theseus (≤ 1 h) : principal reste logiciel.
- Clé en `str` Python : effacement mémoire non garanti (immuable),
  mitigé par core dumps off + durée de vie minimale.
