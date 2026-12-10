# Backend D3D11 : file de présentation Program opt-in

Contribution `/root/composition` à `pulsar-affichage-144`, expertise
informatique → graphiques → GPU. Le parent possède les campagnes physiques ;
`/root/pulsar` possède la sonde `obs_display`. Aucun benchmark GPU n'a été lancé
par cette contribution.

## Résultat effectué

Patch [0065](../../../patches/0065-perf-d3d11-opt-in-program-present-queue.patch)
exporté et documenté dans `docs/LIBOBS-CHANGES.md` et `patches/README.md`.
Le propriétaire de la fenêtre Program peut définir, avant `obs_display_create`,
la propriété HWND `Pulsar.ProgramFrameLatency` avec une valeur HANDLE entière
1, 2 ou 3. Cela configure respectivement une limite de 1, 2 ou 3 frames et
2, 3 ou 4 buffers, donc un tampon additionnel pour l'affichage pendant le
travail de préparation. Le candidat testé avec budget 2 utilise trois buffers.
Les valeurs effectives sont lues par `GetMaximumFrameLatency` et `GetDesc`.

Le chemin existant de `obs_display` refuse le draw si `gs_is_present_ready`
retourne faux. La swapchain waitable utilisait sa limite par défaut de 1 ; la
limite globale de 16 déjà demandée au device ne remplace pas cette politique
par swapchain. Microsoft documente le défaut de 1 et l'usage de 2 pour
augmenter le chevauchement CPU/GPU dans son
[guide des swapchains DXGI 1.3](https://learn.microsoft.com/en-us/windows/uwp/gaming/reduce-latency-with-dxgi-1-3-swap-chains).
Le contrat de [SetMaximumFrameLatency](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_3/nf-dxgi1_3-idxgiswapchain2-setmaximumframelatency)
est limité aux swapchains créées avec le drapeau waitable.

Le correctif conserve le `WaitForSingleObject(...,0)` non bloquant, y compris
le premier test, et `Present(1,0)`. Un refus demeure un vrai refus mesurable.
Il n'ajoute pas d'attente sur le thread vidéo OBS, de refresh artificiel,
de priorité GPU globale, ni de réglage sur les swapchains non marquées.
L'opt-in et son handle waitable sont rétablis après recréation du device pour
les fenêtres marquées. Les dimensions, formats et flags restent gérés par
le backend existant, avec conservation du nombre de buffers au resize.

## Observation indépendante ajoutée

La propriété `Pulsar.ProgramPresentTrace` active une trace de métadonnées
bornée à 16 384 entrées. Chaque test readiness est conservé, y compris ses
refus. Les lignes présentées contiennent les QPC d'entrée/sortie `Present`,
son HRESULT, `GetLastPresentCount` et les vrais compteurs/timestamps/HRESULT
de `GetFrameStatistics`. Le débordement est compté explicitement.

Deux exports runtime internes, sans modification de l'ABI des exports GS
existants, permettent de copier un snapshot et cette trace :
`pulsar_d3d11_program_present_snapshot` et
`pulsar_d3d11_program_present_trace`. Le header de contrat exact est
`upstream/libobs-d3d11/pulsar-program-present.hpp`. Appels uniquement sous
`obs_enter_graphics`, avant destruction de l'`obs_display`. La sérialisation
du résultat se fait ensuite hors verrou. Il ne s'agit pas d'une API FFI hôte.

`GetFrameStatistics` peut décrire une présentation antérieure à la soumission
de la ligne. Le `PresentCount` terminé doit être relié au compteur de
soumission observé séparément ; aucun HRESULT d'indisponibilité/discontinuité
n'est converti en succès. Les pixels capturés sur le bureau sont une preuve
complémentaire et ont leurs propres coalescences possibles.

## Build, ABI et déploiement local vérifiés

Sources OBS patchées de départ :
`e0296c46f1812516be0511444b984c2f69359a7e`.
Le patch vient du commit-objet signé
`8e628f94637156c5226f3d71c195181291e3e1c8`, créé avec un index alternatif.
Signature, application contre le parent propre et application inverse
contrôlées. Ni le HEAD upstream ni son index normal n'ont été déplacés ;
aucun gitlink modifié n'a été stagé dans Pulsar.

La compilation isolée de tous les `.cpp` du backend a réussi, avec MSVC x64
19.44.35228.0, SDK Windows 10.0.26100.0, C++17 et CRT `/MD`, contre l'importlib
de l'`obs.dll` exact de la campagne. Les premiers échecs du mini-projet de
build (flags Windows/UNICODE) restent conservés ; la configuration finale
et le log de succès sont `20261210T132800Z-backend-configure.log` et
`20261210T132800Z-backend-build.log`. Des avertissements préexistants OBS,
notamment structures anonymes et masquage de membres, sont présents sous
`/W4`. La recette est conservée dans `20261210T132725Z-backend-isolated-build-CMakeLists.txt`.

Exports vérifiés : les 172 noms du backend précédent restent présents ;
seuls les deux exports de diagnostic sont ajoutés, total 174. Les dépendances
sont conservées dans `20261210T132800Z-backend-dependents.txt`.

DLL candidat SHA-256 :
`aecd287a5f703cfba72ec396632dd9f19b6101c1764adca9de8ac1ff03a5db45`.
Après autorisation explicite du parent et contrôle d'absence de processus
Pulsar, copie vérifiée dans le runtime isolé
`Artifacts/2026-12-10/pulsar-vision-affichage-144/runtime/bin/64bit/`.
L'ancien backend, SHA-256
`8e296d1c527ed8c26729217d25a3d6510a08ff330a904dccefa73b4b544e3e93`,
est sauvegardé hors du chemin DLL dans `backend-backups/` du même artefact.
Le reçu précis est `20261210T132823Z-backend-runtime-stage.json`.

## Premières observations consultées

Dans les artefacts physiques du parent :

- `runs/budget2-1-batch/program-present.json` confirme requested=2, actual=2,
  buffers=3 et HRESULT Set/Get nuls. Au total du processus : 10 015 tests,
  10 011 Present, quatre refus de readiness, zéro erreur et zéro débordement.
  Le total couvre aussi les phases hors fenêtres chronométrées.
- Le parent rapporte, sur chacune des trois fenêtres de 12 secondes
  `budget2-1-batch`, `budget2-2-capacity`, `budget2-3-batch`, 1 728 tests et
  1 728 Present, sans refus dans ces fenêtres ; les compteurs DXGI de
  présentation et de rafraîchissement progressent ensemble. Ces comptes de
  fenêtres sont distincts du snapshot cumulatif ci-dessus.
- `ecran/runs/budget2-2-capacity/display.summary.json` confirme 1 728/1 728
  dessins observés, zéro coalescence, 752/752 lots complets et aucune génération
  de champ manquante. Les intervalles d'observation du bureau ont p95 7,755 ms
  et max 9,209 ms : ce sont des timestamps d'observation, pas des timestamps
  matériels de scanout.
- `ecran/runs/budget2-1-batch/display.summary.json` observe 1 726 dessins et
  deux coalescences du bureau ; les 72 lots logiques sont complets. Cette
  capture seule n'est donc pas exhaustive de tous les Present natifs.
- Le témoin marqué budget 1 confirme actual=1 et deux buffers dans
  `runs/temoin1-1-batch/program-present.json`. La comparaison temporelle des
  fenêtres et les mesures longues restent sous la responsabilité du parent.

## Conclusion à ce checkpoint

Le mécanisme opt-in est réellement compilé, chargé dans le runtime isolé et
ses réglages sont observés sur la vraie swapchain Program. Les premières
mesures soutiennent l'hypothèse d'un manque de marge de la file DXGI à une
frame. Elles ne constituent pas une garantie universelle de 144 Hz : le
témoin à instrumentation identique et les fenêtres longues sans marqueur
restent nécessaires, ainsi que l'examen de la latence ajoutée et des limites
de l'observateur. Aucun budget 3, scénario de device perdu ou resize physique
n'est déclaré qualifié dans ce checkpoint. Aucun push ou publication.
