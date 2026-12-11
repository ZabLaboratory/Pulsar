# pulsar-continuum

Émetteur moteur Continuum : module libobs qui transmet les faits du moteur
(takes, mutations, output start/stop) au `continuum_writer`.
**Inerte sans `PULSAR_CONTINUUM_SOCKET`** — le livrer ne change aucun show.
Voir [docs/trinity/continuum-complet.md](../../docs/trinity/continuum-complet.md).

Build standalone contre un upstream construit (mêmes règles que
pulsar-scene-source, `PULSAR_UPSTREAM_DIR`/`PULSAR_UPSTREAM_BUILD_DIR`
surchargeables) ; non câblé au build racine. Windows : inerte pour
l'instant (transport Unix-socket, named pipe à porter).
