# Qualification du programme sur écran

Module interne de qualification chargé seulement dans le runtime isolé. Il crée
une fenêtre Win32 physique 1280×720 à (320,180), puis un vrai `obs_display` qui
dessine `obs_render_main_texture`. Son `post_load` vérifie la vraie vidéo du boot
OBS à 1280×720,144/1 et refuse l'affichage sinon. Aucun reset vidéo par ce module,
aucun flux réseau ou enregistrement automatique.

`PULSAR_QUAL_DISPLAY_ENABLE=1` active le module. `PULSAR_QUAL_DRAW_MARKER=0` désactive
le marqueur d'observation. Sinon seize cellules 4×8 à (8+4i,8), i=0..15, portent
les bits LSB-first du compteur de draw modulo65536 (blanc=1, noir=0). Ce marqueur
appartient exclusivement au harnais, après le dessin du vrai programme.

`PULSAR_QUAL_DRAW_TRACE` désigne le CSV de QPC début/fin et PTS vidéo. Les lignes
sont stockées dans un tableau fixe en mémoire et écrites après retrait du callback.
`PULSAR_QUAL_DISPLAY_STOP` est un fichier de contrôle optionnel pour fermer la
fenêtre et vider les mesures sans toucher les autres processus.

`PULSAR_QUAL_FRAME_LATENCY` vaut 0 (défaut : aucune propriété) ou 1/2/3. Ces trois
valeurs marquent le HWND par `Pulsar.ProgramFrameLatency` avant création du display,
pour le backend expérimental isolé. Le programme et le marqueur restent identiques.

La propriété `Pulsar.ProgramPresentTrace=1` demande une trace mémoire bornée du
backend (désactivable par `PULSAR_QUAL_PRESENT_TRACE=0`). Après désactivation du
display et retrait du callback, la sonde appelle les exports diagnostiques de la
vraie swapchain sous verrou graphique. Les JSON/CSV désignés par
`PULSAR_QUAL_PRESENT_SNAPSHOT` / `PULSAR_QUAL_PRESENT_TRACE_PATH` sont écrits après
libération du verrou. Les HRESULT et compteurs restent bruts ; un échec DXGI
n'est pas transformé en observation de présentation.

Le contrôleur se lance avec `run-display.py --output <dossier-remise> --run <id>
--mode batch --seconds 12 --queue on --marker on --frame-latency 0`.
Il utilise un profil privé temporaire, attend le vrai boot 144 et le `ready` de
la fixture, puis laisse l'observateur déclencher le HTTP start. Le dossier de
remise reçoit controller-state.json. Un controller-command.json portant un
command_id unique accepte action=load (run,mode,seconds,queue) ou action=stop.
La trace de dessin d'un processus qui parcourt plusieurs URL reste sous l'ID
initial. Une comparaison sans marqueur exige un nouveau processus avec marker=off.

## Compilation isolée

La configuration CMake produit la DLL dans son dossier binaire. Les headers OBS
doivent correspondre au runtime ; l'import library doit provenir de son obs.dll.
Le helper `build.cmd <runtime-absolu>` génère les imports et compile avec MSVC
détecté par vswhere, dans `build/display144` du dépôt.

```powershell
cmake -S tests/program-display-144 -B build/program-display-144 -A x64 `
  -DPULSAR_OBS_IMPORT_LIB=<obs.lib-absolu> -DPULSAR_LIBOBS_ROOT=<source-obs-absolue>
cmake --build build/program-display-144 --config RelWithDebInfo --parallel 1
ctest --test-dir build/program-display-144 -C RelWithDebInfo --output-on-failure
```

Les chemins absolus, identifiants de run et répertoires de sortie sont des arguments
de l'opérateur. Les profils et mots de passe éphémères restent dans le temporaire
privé. Le contrôleur ne commence pas la fixture : l'observateur possède le départ
HTTP et la mesure écran. Le build et les tests CPU ne chargent aucun runtime.

Propriétaire : contribution native `/root/pulsar`, Q-task `pulsar-affichage-144`.
Ce module est un instrument de test, pas une API hôte ou un composant livré.
