# Concordia — PTP logiciel + ST 2110-20 logiciel (2026-12-11)

Statut : **prouvé en logiciel sur le VPS (netns isolés, veth, ports de
test), dans les limites écrites ci-dessous. Aucun claim broadcast.**
Code : `trinity/concordia/concordia/ptp_soft.py`,
`concordia/st2110.py`, harnais `scripts/prove_ptp2110.py`, tests
`tests/test_ptp2110.py` (36 tests Concordia à ce chantier ; 52/52 sur
l'arbre intégré mergé).
Rapport complet avec chiffres : `TRINITE-MAX-PTP-ST2110-2026-12-11.md`
(workspace Pulsar). Contrats matériel inchangés :
`concordia-hardware.md` — les descripteurs `st2110`/`ptp` de
`interfaces.py` restent le contrat **matériel** (`implemented=False`) ;
le logiciel ci-dessous est un backend séparé, étiqueté honnêtement
`clock_domain = "ptp-soft:<domaine>"`, jamais `ptp:<domaine>`.

## PTP logiciel

- Interopérabilité réelle avec **linuxptp ptp4l 4.0** (paquet Ubuntu
  noble extrait, non installé sur le VPS) : grandmaster ptp4l
  (domaine 127, sync 8/s, timestamping logiciel) ↔ slave ptp4l
  `free_running` (horloge système du VPS jamais disciplinée) sur paire
  veth entre deux netns. Offset mesuré par ptp4l : moyenne settled
  **+32 ns** (run 1, |max| 632 ns) et **+278 ns** (run 2, |max|
  1 560 ns), path delay moyen ~1,5 µs. Même horloge hôte des deux
  côtés : ça prouve BMCA/protocole/servo et le plancher du
  timestamping logiciel, **pas** deux horloges indépendantes.
- Slave Python (`ptp_soft.PtpSlave`, PTPv2 E2E two-step, timestamps
  RX kernel `SO_TIMESTAMPNS`) contre le même GM ptp4l, horloge
  **virtuelle** injectée à +50 ms / +200 ppm (modèle d'oscillateur
  indépendant ; l'oscillateur sous-jacent reste celui de l'hôte) :
  premier offset mesuré 50,25 ms, 1 step, offset settled moyen
  **+39 µs** (std 81 µs, |max| 371 µs), convergence soutenue
  < 100 µs à 25,3 s. Le biais ~dizaines de µs = asymétrie des
  timestamps logiciels sur hôte chargé (load ~9,5–10,3 / 8 cœurs,
  processus en `nice 10`), pas une précision broadcast.
- GM Python de secours (`PtpGrandmaster`, clockClass 248) pour les
  machines sans ptp4l. VM Muse : UDP bloqué (`sendto` → EPERM),
  ptp4l y reste en LISTENING — preuve impossible en VM, d'où le VPS.

## ST 2110-20 logiciel

- Essence réelle : RTP/UDP, payload **RFC 4175**, YCbCr-4:2:2
  **10-bit**, segmentation multi-segments (ligne 640 = 1 600 B →
  2 paquets ≤ 1 220 B, pas de fragmentation IP), marker fin de frame,
  timestamps RTP **ST 2110-10** (90 kHz, époque PTP), SDP
  ST 2110-20 (`sampling/width/height/exactframerate/depth/TCS/
  colorimetry/PM/SSN/TP`, `ts-refclk`, `mediaclk:direct=0`).
- 320×240@25 : **250/250 frames, 60 000/60 000 paquets, 0 perte,
  250 byte-exact** (index de frame encodé in-band, vérifié sans canal
  latéral), fil 39,7 Mb/s (payload nominal 38,4), jitter RFC 3550
  0,144 ms, CPU émetteur 10,7 % / récepteur 14,9 % d'un cœur
  (récepteur inclut slave PTP + vérification + store Concordia),
  période frame depuis timestamps RTP 40,000 ms moyenne.
- 640×360@25 : **250/250, 180 000 paquets, 0 perte, byte-exact**,
  fil ~118 Mb/s (payload 115,2), CPU 21,5 % / 35,7 %, jitter
  0,049 ms. Multicast 239.211.0.1 (320×240) : 125/125, 0 perte.
- Ingestion Concordia : chaque frame complète stockée
  (`media_time_us` = temps PTP époque µs, séquence = index in-band),
  frames incomplètes = gaps explicites, audit
  `unexplained_holes=0`, `hash_failures=0`, identité
  `ptp-soft:127`.
- Latence frame (complétion − timestamp PTP, horloge virtuelle
  disciplinée) ~39,8 ms moyenne à 320×240 : c'est l'étalement
  logiciel des paquets sur la période frame (pacing 90 %), pas le
  réseau (path delay PTP ~1,5 µs).

## Limites honnêtes vs vrai broadcast

- Pas de NIC PTP/PHC, pas de grandmaster traçable (GM = horloge
  système VPS, clockClass 248), pas de profil ST 2059-2 certifié :
  précision logiciel µs–dizaines de µs, pas sub-µs.
- Multicast prouvé sur veth/netns seulement : pas d'IGMP snooping de
  switch, pas de PIM, pas de réseau média dédié.
- Pas de redondance ST 2022-7 (une seule patte), pas de NMOS
  IS-04/05 (SDP généré, pas de registry), pas d'essences -30/-40.
- Pas de traffic shaping matériel (pacing logiciel), pas de raster
  broadcast : 1080p59,94 10-bit 4:2:2 = ~2,49 Gb/s payload ;
  extrapolé linéairement depuis 640×360, le récepteur Python
  demanderait ~8 cœurs — il faut du C/kernel-bypass type Rivermax.
- Un seul hôte physique (deux netns) : pas de preuve inter-machines,
  pas de switch, pas de câble.

## Comment tester

```bash
cd trinity/concordia
python3 -m unittest discover -s tests -v        # 36 tests, sans UDP
# Sur une machine UDP (pas la VM Muse) :
python3 scripts/prove_ptp2110.py ptp-gm    --iface-ip <ip> --seconds 60
python3 scripts/prove_ptp2110.py ptp-slave --iface-ip <ip> --seconds 35
python3 scripts/prove_ptp2110.py recv2110  --bind-ip <ip> --port 5004 \
  --seconds 14 --db /tmp/c.db --ptp-iface-ip <ip>
python3 scripts/prove_ptp2110.py send2110  --dest <ip> --port 5004 --frames 250
python3 scripts/prove_ptp2110.py ptp4l-stats --log ptp4l-slave.log
```
