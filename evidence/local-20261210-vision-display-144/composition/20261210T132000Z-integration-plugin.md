# Intégration de la réserve de textures dans pulsar-browser

Contribution `/root/composition`, Q-task parent `pulsar-affichage-144`.
Expertise : informatique → graphiques → GPU. Travail local, sans publication.
Le parent conduit la session et la qualification ; `/root/pulsar` possède la
compilation ABI et le runtime d'affichage, `/root/vision` le presenter Vision.

## Version et périmètre

Worktree `D:/Documents/Zab/Pulsar/.worktrees/jarvis-local-20261210-vision-display-144`,
branche `jarvis/local-20261210-vision-display-144`, base
`66bff3f3e17279dbce4c4203bcfeb7f5fb337e22`.
Les modifications de cette contribution sont exclusivement sous
`plugins/pulsar-browser/`, plus ces preuves. Les changements simultanés du
headless, de la documentation générale, des scripts et du module observateur
appartiennent aux autres contributions et sont préservés.

## Modification effectuée

L'option `vision_ready_texture_queue` est désactivée par défaut. Activée sur
la source `browser_source` Vision, elle utilise le vrai chemin
`OnAcceleratedPaint` → copie privée GS/D3D11 → query EVENT →
`BrowserSource::Render`. La variante accélérée historique est raccordée aussi.
`vision_capture_fps` (défaut 288, borné 30–360) règle la capture CEF ; la cadence
de publication reste celle des frames vidéo OBS. Les autres sources conservent
le chemin préexistant.

La file contient huit captures privées au maximum. Chaque ressource CEF est
copiée pendant son callback, puis rendue à CEF. La query GPU est soumise et
flushée après la copie. Le rendu OBS sélectionne une capture terminée en ordre
FIFO au plus une fois par `obs_get_video_frame_time()` et échange les pointeurs
de textures sans nouvelle copie de publication. Les commandes de réutilisation
du précédent affichage suivent ses draws sur le même immediate context. Tous
les appels partagent le verrou graphique OBS ; aucun thread ne concurrence
son contexte D3D11.

Le démarrage exige quatre captures prêtes, ou une seule prête après 250 ms.
Les périodes statiques réaffichent la texture courante. L'ancien garde de
callbacks contrôle la destruction ; un changement de dimensions/format
réinitialise la file, et les ressources pendantes abandonnées sont comptées.
Le budget des neuf textures est de 128 MiB maximum. Un backend/format non
supporté, une allocation ou une query défaillante déclenche le chemin de copie
ordinaire ; l'état actif et les erreurs sont observables.

Une file pleine refuse la nouvelle capture CEF et incrémente `full` : le handle
emprunté ne permet pas de reprise différée. Aucune capture déjà admise n'est
écrasée. Les ordinals sont des identités de captures, pas une déduplication des
états de scène. Cette intégration ne lit ni ne hache les pixels produit.

## Contrat et raccord réels

Le seul signal JavaScript produit est le `CustomEvent` public
`visionTextureQueue`, avec `event.detail.schema = pulsar.vision-texture-queue.v1`.
Il est envoyé depuis le tick réel de la source au plus 20 Hz, y compris si la
file est vide. Champs : `enabled`, `active`, `sourceGeneration`, `queued`
(captures terminées), `pending` (terminées ou en vol), `capacity:8`, `desired:4`,
`outputHz`, et compteurs `received`, `admitted`, `published`, `repeated`, `full`,
`abandoned`, `failures`.

Le proc interne `vision_texture_queue_stats(out string json)` expose ces mêmes
faits à un observateur tenant la source. Il fournit aussi `captureOrdinal`,
`arrivalNs`, `readyObservedNs`, `publicationNs`. Les timestamps monotoniques de
disponibilité sont pris après `GetData == S_OK` et la publication après l'échange.
Le feedback emprunte le mécanisme de tâches CEF déjà protégé par la durée de
vie de la source. Aucun ACK de patch ou de premier état n'est fabriqué.

Le raccord du presenter Vision à cet événement appartient à `/root/vision`.
La fixture de qualification peut journaliser cet événement ; elle ne doit pas
remplacer le contrôleur produit ou exiger le hook privé supprimé.

## Contrôles consultés

- Test CPU `plugins/pulsar-browser/tests/ready-texture-order.cpp` compilé par
  `/root/pulsar` en C++17 `/W4 /WX`, puis exécuté avec succès. Son journal
  consulté est `../jarvis/20261210T131330Z-ready-texture-order.log`.
  Il vérifie amorçage, mise à jour isolée, ordre malgré complétions désordonnées,
  saturation, tour du ring et réinitialisation, avec échecs actifs sous NDEBUG.
- Compilation réelle DLL et helper, journal consulté
  `../jarvis/20261210T131340Z-browser-build.log`.
- Rebuild final du contrat public seul, journal consulté
  `../jarvis/20261210T131650Z-browser-public-event-build.log`.
  DLL SHA-256 `a2cf9363e712d1f36cf6ab00067cde67d0b84164aa52c8188088257f5ae703cf`.
  Helper SHA-256 `0a27bce4397e4ce9ea97709aba89e035379a015bcc7284cad1d37f36be6dad50`.
- `git diff --check -- plugins/pulsar-browser` réussi.
- Les points d'accès ABI GS et leur implémentation D3D11 ont été consultés
  dans les sources : `gs_get_device_obj` retourne le `ID3D11Device` réel et le
  contexte est obtenu par `GetImmediateContext`. Aucun nouvel export libobs
  n'est demandé. `/root/pulsar` possède l'appariement du DLL exact au runtime.

La première DLL `e302338d5e0c0ff089d521f3f2431e52cadcabaea900ab983f705d9e64eea11e`
émettait encore le hook privé et l'événement. Elle a été remplacée avant tout
essai matériel et est explicitement non exécutée.

## Limites de conclusion

À ce checkpoint, la modification et la compilation sont établies ; la
qualification de l'affichage réel Pulsar reste à conduire par le propriétaire
du runtime. Un FIFO externe précédemment testé ne prouve pas cette intégration.
Le chemin CEF utilise ici son horloge interne au plafond 288, pas le pilotage
BeginFrame externe du banc antérieur. Des compteurs natifs et des timestamps
CPU seuls ne prouvent ni les pixels effectivement présentés, ni l'achèvement
GPU aval, ni le scanout, ni une diffusion encodée.

Une conclusion sans perte exige notamment `full == 0`, `failures == 0`, pas
d'abandon inattendu, ordre entrée-sortie et vérification indépendante des pixels
réels. Le feedback producteur doit effectivement être consommé ; cette file
bornée ne crée pas une garantie de débit soutenu à elle seule. La réserve
introduit une latence dont la campagne devra chiffrer les percentiles et le
maximum.
