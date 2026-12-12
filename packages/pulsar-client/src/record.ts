import type { PulsarClient } from "./client.js";
import type { OutputState } from "./types.js";

/**
 * Wraps the legacy frontend-stub recording output (frontend-stub's
 * "PulsarRecord" ffmpeg_muxer). This is the singleton, env-driven
 * recording used for "always-on local capture" -- distinct from the
 * multi-stream destinations API where vod_local destinations are also
 * MP4 files but client-named.
 *
 * The path is auto-resolved to <recordDir>/pulsar-<YYYYMMDD-HHMMSS>.mp4
 * by the server. recordDir defaults to <cwd>/recordings; override at
 * boot via PULSAR_RECORD_DIR.
 */
export class RecordNamespace {
  constructor(private readonly client: PulsarClient) {}

  async start(): Promise<void> {
    await this.client.call("StartRecord");
  }

  /**
   * Stop and resolve with the resulting file path. Blocks until the
   * RecordStateChanged event reports STOPPED (with outputPath).
   */
  async stop(timeoutMs = 10_000): Promise<string> {
    return new Promise((resolve, reject) => {
      let ended = false;
      let outputPath: string | undefined;
      let result: "waiting" | "landed" | "pending" = "waiting";
      let poll: ReturnType<typeof setTimeout> | undefined;
      const finish = (error?: unknown) => {
        if (ended) return;
        ended = true;
        clearTimeout(timer);
        clearTimeout(poll);
        this.client.off("recordStateChanged", listener);
        if (error !== undefined) reject(error);
        else if (outputPath) resolve(outputPath);
        else reject(new Error("RecordStateChanged STOPPED without outputPath"));
      };
      const timer = setTimeout(() => {
        this.client.reportPrism({
          severity: "error",
          domain: "broadcast",
          source: "pulsar.record",
          code: "OPERATION_TIMEOUT",
          message: "Pulsar recording stop timed out",
          context: { action: "StopRecord" },
          details: { timeoutMs },
        });
        finish(new Error("RecordNamespace.stop timed out after " + timeoutMs + "ms"));
      }, timeoutMs);

      // STOPPED can precede the request reply. Never issue another stop on
      // 702. Require a terminal path and an inactive readback in that case.
      const settle = async (): Promise<void> => {
        if (ended || !outputPath || result === "waiting") return;
        if (result === "landed") return finish();
        try {
          const status = await this.client.call<{ outputActive: boolean }>("GetRecordStatus");
          if (ended) return;
          if (status.outputActive === false) return finish();
          poll = setTimeout(settle, 50);
        } catch (error) {
          finish(error);
        }
      };
      const listener = (e: { state: OutputState; outputPath?: string }) => {
        if (e.state !== "STOPPED") return;
        this.client.off("recordStateChanged", listener);
        if (!e.outputPath) {
          this.client.reportPrism({
            severity: "error",
            domain: "broadcast",
            source: "pulsar.record",
            code: "ACTION_FAILED",
            message: "Pulsar recording stopped without an output path",
            context: { action: "StopRecord" },
            details: {},
          });
          return finish(new Error("RecordStateChanged STOPPED without outputPath"));
        }
        outputPath = e.outputPath;
        void settle();
      };
      this.client.on("recordStateChanged", listener);
      this.client.call("StopRecord").then(
        () => {
          result = "landed";
          void settle();
        },
        (error: unknown) => {
          if (!isPendingRecordStop(error)) return finish(error);
          result = "pending";
          void settle();
        },
      );
    });
  }

  async pause(): Promise<void> {
    await this.client.call("PauseRecord");
  }

  async resume(): Promise<void> {
    await this.client.call("ResumeRecord");
  }

  async isActive(): Promise<boolean> {
    const resp = await this.client.call("GetRecordStatus");
    return Boolean((resp as { outputActive: boolean }).outputActive);
  }
}

// 702 also covers unrelated processing failures. Only this handler's
// accepted-but-flushing response permits waiting for a later event.
export function isPendingRecordStop(error: unknown): boolean {
  return error instanceof Error && "code" in error && error.code === 702 &&
    error.message.includes("The record output accepted the stop, but it did not settle within");
}
