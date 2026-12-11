# Continuum (MVP)

Journal causal du show : Orion décide, Continuum journalise et rejoue.
Voir [docs/trinity/continuum-mvp.md](../../docs/trinity/continuum-mvp.md)
pour la frontière, le schéma d'événement et les garanties.

Module C++17 standalone, zéro dépendance (SHA-256 inclus), POSIX uniquement,
non câblé au build Pulsar.

```bash
cmake -S trinity/continuum -B build-continuum
cmake --build build-continuum
ctest --test-dir build-continuum --output-on-failure
python3 trinity/continuum/tools/prove.py build-continuum/continuum_tool
```

- `include/continuum/continuum.h` — API (Journal, replay, EDL)
- `src/continuum.cpp` — implémentation
- `tools/continuum_tool.cpp` — CLI (append-many, verify, replay, export-edl, parse-edl)
- `tools/prove.py` — preuve scriptée chiffrée
- `tests/continuum_tests.cpp` — tests unitaires
