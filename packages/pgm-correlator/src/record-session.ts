import type { PulsarClient } from "@clodocapeo/pulsar-client";

import { buildArtifact, writeArtifact, type WrittenArtifact } from "./artifact.js";
import { correlate, type CorrelateOptions } from "./correlator.js";
import { extractVisualEvents, type PgmExtractorOptions } from "./pgm-extractor.js";
import { OrionObserver, type OrionObserverOptions } from "./orion-observer.js";
import type { CorrelationArtifact, StateEvent } from "./types.js";

export interface RecordCorrelatedSessionOptions {
  /** Already-connected PulsarClient (packages/pulsar-client). */
  pulsar: PulsarClient;
  /** Passive LSDP viewer connection. */
  orion: OrionObserverOptions;
  outputBaseDir: string;
  sessionId?: string;
  durationMs: number;
  extractor?: PgmExtractorOptions;
  correlate?: CorrelateOptions;
}

export interface RecordCorrelatedSessionResult {
  artifact: CorrelationArtifact;
  paths: WrittenArtifact;
}

/**
 * Record Program while observing Orion, then pair decoded visual changes
 * with the observed timeline. Requires a live viewer and an idle recorder.
 */
export async function recordCorrelatedSession(
  opts: RecordCorrelatedSessionOptions,
): Promise<RecordCorrelatedSessionResult> {
  const sessionId = opts.sessionId ?? new Date().toISOString().replace(/[:.]/g, "-");
  const stateEvents: StateEvent[] = [];

  const observer = new OrionObserver(opts.orion);
  const unsubscribe = observer.onState((e) => stateEvents.push(e));
  await observer.connect();

  // Anchor recordingStartMs to the moment obs-websocket actually confirms
  // STARTED, not to when `record.start()` resolves (which fires on the
  // request ack, ahead of the output actually beginning) -- a closer, but
  // still imperfect, anchor. See KNOWN_DRIFT_SOURCES.clock_skew.
  let recordingStartMs = Date.now();
  const onRecordState = (e: { state: string }) => {
    if (e.state === "STARTED") recordingStartMs = Date.now();
  };
  opts.pulsar.on("recordStateChanged", onRecordState as never);

  await opts.pulsar.record.start();
  await new Promise((resolve) => setTimeout(resolve, opts.durationMs));
  const outputPath = await opts.pulsar.record.stop();

  opts.pulsar.off("recordStateChanged", onRecordState as never);
  observer.close();
  unsubscribe();

  const { visualEvents } = await extractVisualEvents(outputPath, recordingStartMs, opts.extractor);
  const { records, threshold } = correlate(stateEvents, visualEvents, opts.correlate);

  const artifact = buildArtifact({
    sessionId,
    recordingPath: outputPath,
    recordingContainer: outputPath.toLowerCase().endsWith(".mkv") ? "mkv" : "mp4",
    stateEvents,
    visualEvents,
    records,
    threshold,
  });

  const paths = await writeArtifact(opts.outputBaseDir, artifact);
  return { artifact, paths };
}
