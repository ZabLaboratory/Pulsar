import type { PulsarClient } from "./client.js";

/**
 * Control the singleton PulsarStream output. Configure an rtmp_custom
 * service with an explicit server and key before starting. The server
 * rejects rtmp_common. Confirm status after an accepted start.
 * Use client.destinations for multiple outputs or pinned platform ingests.
 */
export class StreamNamespace {
  constructor(private readonly client: PulsarClient) {}

  async start(): Promise<void> {
    await this.client.call("StartStream");
  }

  async stop(): Promise<void> {
    await this.client.call("StopStream");
  }

  async isActive(): Promise<boolean> {
    const resp = await this.client.call("GetStreamStatus");
    return Boolean((resp as { outputActive: boolean }).outputActive);
  }
}
