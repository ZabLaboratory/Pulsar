# Concordia — la continuité temporelle des médias

Proposition d’architecture du 11 août 2026 · [Pulsar Trinity](README.md)

## Thèse

Une caméra ne doit pas être « l’input 7 du processus Pulsar A ». Elle doit être une identité média durable, indépendante du PID, du worker, du port ou du protocole utilisé à un instant donné.

## Contrats fondamentaux

```text
SourceRef {
  source_id
  epoch
  clock_domain
  format_hash
  essence_set
  transport
  redundant_legs
  admission_state
  health
}

MediaSample {
  source_id
  epoch
  media_time
  sequence
  duration
  format_hash
  discontinuity
  payload_locator
}

FrameCursor {
  source_id
  epoch
  media_time
}

ProductionCommit {
  intent_id
  requested_show_time
  scheduled_output_frame
  actual_output_frame
  input_frame_cursors[]
  production_generation
  fallback_used
  disposition
}
```

## Propriétés

- `source_id` reste stable pendant le show ;
- `epoch` change lors d’un changement de format ou d’une discontinuité non réconciliable ;
- les frames sont adressables par temps média ;
- les gaps, repeated frames, drops et resyncs sont explicites ;
- les sources asynchrones reçoivent une relation mesurée entre leur temps source et le temps de production ;
- le worker de production peut disparaître sans faire disparaître le registre, les buffers ou l’histoire de la source.

## Responsabilités du media fabric

- gateways SDI/IP/NDI/SRT/RTP/ST 2110 ;
- admission des formats, fréquences, audio et métadonnées ;
- horloges, PTP/timecode/genlock aux frontières appropriées ;
- buffers courts pour switching et resynchronisation ;
- frame store compressé pour ISO/replay ;
- index `(source_id, epoch, media_time)` ;
- santé, jitter, dérive, âge et lock state ;
- backpressure, éviction et quotas ;
- redondance des legs et failure domains.

La première expérience proposée utilise quatre sources synthétiques horodatées et deux workers. Après l’arrêt du premier worker, le second doit retrouver les frames choisies pour le cut à partir des curseurs enregistrés. La [qualification Trinity](README.md) décrit les mesures prévues avant le passage au matériel.
