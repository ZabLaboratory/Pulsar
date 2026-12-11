# Continuum

Journal causal du show : Orion décide, Continuum journalise et rejoue.
- Frontière + schéma MVP : [docs/trinity/continuum-mvp.md](../../docs/trinity/continuum-mvp.md)
- Contrat Orion ↔ Continuum : [docs/trinity/continuum-orion-contract.md](../../docs/trinity/continuum-orion-contract.md)
- Complet (émetteur moteur, ISO, replay piloté, rétention, sécurité, Windows) :
  [docs/trinity/continuum-complet.md](../../docs/trinity/continuum-complet.md)

Module C++17 standalone, zéro dépendance (SHA-256 inclus), non câblé au
build racine Pulsar. Émetteur moteur : `plugins/pulsar-continuum`
(module libobs, inerte sans `PULSAR_CONTINUUM_SOCKET`).

```bash
cmake -S trinity/continuum -B build-continuum
cmake --build build-continuum
ctest --test-dir build-continuum --output-on-failure
python3 trinity/continuum/tools/prove.py build-continuum/continuum_tool
python3 trinity/continuum/tools/prove_complete.py build-continuum
CONTINUUM_BUILD=$PWD/build-continuum CONTINUUM_PLUGIN_SO=/path/pulsar-continuum.so \
  python3 trinity/continuum/tools/show_e2e.py
```

- `include/continuum/continuum.h` — API (Journal v2, ancres, rétention, EDL)
- `src/continuum.cpp` — implémentation (POSIX + Windows)
- `tools/continuum_writer.cpp` — writer unique, ingestion socket Unix
- `tools/continuum_tool.cpp` — CLI (verify, replay, EDL, compact, prune…)
- `tools/prove.py` / `prove_complete.py` / `show_e2e.py` — preuves chiffrées
- `tests/continuum_tests.cpp` — tests unitaires
