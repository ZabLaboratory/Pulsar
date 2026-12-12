# @clodocapeo/pgm-correlator

Compare Orion state events with visible changes in a local Program
recording. This workspace package pairs observations by time. It cannot
read a scene ID from pixels or confirm delivery to a remote viewer.

## Run the component checks

Use Node 18+, npm, `ffmpeg` and `ffprobe` on PATH. From a prepared
[workspace](../../docs/DEVELOPMENT.md) run

```powershell
npm run build
npm test -w @clodocapeo/pgm-correlator
```

The tests use a local [LSDP server](tests/orion-observer.test.ts),
a [generated video](tests/pgm-extractor.test.ts), synthetic timelines
and filesystem output. A live session additionally requires authorized
viewer access to Orion and a connected Pulsar recording the same show.

## Collect a session

Use a dedicated runtime with an idle singleton recorder. Choose a durable
`PULSAR_RECORD_DIR` before launch. The recording path must be readable by
the machine running FFmpeg. Supply a private viewer URL for
`/api/v1/show/stream.lsdp`. The observer uses `lsdp.v1.1` and sends no
input frames. Keep the token out of logs.

```js
import { recordCorrelatedSession } from "@clodocapeo/pgm-correlator"

export async function collect(pulsar, viewerUrl, outputBaseDir) {
  const { artifact, paths } = await recordCorrelatedSession({
    pulsar,
    orion: { url: viewerUrl },
    outputBaseDir,
    durationMs: 30_000
  })
  return { paths, counts: artifact.counts, threshold: artifact.threshold }
}
```

[The collector](src/record-session.ts) starts the observer and recorder,
waits for the requested interval, stops recording, extracts visual changes
and writes `<outputBaseDir>/<sessionId>/correlation.jsonl` and
`summary.json`. The summary references the recording by path. Retain the
media separately. Use a fresh session ID to avoid overwriting a report.
On failure inspect the recorder and viewer connection before retrying.
The collector's cleanup follows the successful recording path.

## Interpret the result

[Matching](src/correlator.ts) processes states earliest first and assigns
each the nearest unused visual timestamp in the window. Defaults allow
200 ms of apparent negative skew and a 5,000 ms candidate ceiling. With
five or more candidate matches the second pass uses the observed 95th
percentile. Otherwise it uses 1,000 ms and records `fallbackUsed` and
`fallbackReasonIfUsed`. Inspect the sample size before citing a result.

| Record | Interpretation |
| --- | --- |
| `matched` | A visual change fell within the time window. Inspect the content to determine cause. |
| `state_without_visual` | A state change may have affected an invisible field or missed detection. |
| `visual_without_state` | Motion can come from animation, playback or an independent transition. |

The initial wall-clock anchor is updated when the recorder reports
`STARTED`. Clock skew, encoder delay and scene-detection sensitivity affect
all comparisons. See [artifact metadata](src/artifact.ts) and the separate
[frame health test](../capture-pgm-compat/README.md).
