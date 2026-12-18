// @clodocapeo/pulsar-client
//
// Typed TypeScript client for Pulsar -- the headless broadcast engine.
// See README.md for a full example.

export { PulsarClient } from "./client.js";
export { mountAnimationLayer } from "./animation-layer.js";
export type { AnimationLayer, AnimationLayerRoute, AnimationLayerOptions, AnimationLayerObs } from "./animation-layer.js";
export type { StingerConfig, TransitionState, TransitionLane, SwitchLaneRequest, LaneSwitchResult } from "./transitions.js";
export {
  PulsarVendorError,
  PulsarNotConnectedError,
  PulsarRuntimeError,
  type PulsarPrismErrorEnvelope,
} from "./errors.js";
export type { PulsarPrismLogEvent } from "./types.js";
export { TypedEventEmitter } from "./events.js";
export type {
  AdaptiveState,
  AudioCapabilities,
  AudioDevice,
  AudioInput,
  AudioMonitoringCapability,
  BitrateAdjustedEvent,
  CapabilityRegime,
  ConnectOptions,
  CreateDestinationInput,
  Destination,
  DestinationKind,
  EncoderFamily,
  GraphicsAdapter,
  InputMuteStateChangedEvent,
  MonitoringDevice,
  MonitoringDeviceList,
  OutputScale,
  ProgramAudioOutput,
  ProgramAudioPts,
  ProgramAudioRoute,
  ProgramAudioSource,
  ProgramAudioTrack,
  OutputState,
  PulsarCapabilities,
  PulsarEventMap,
  PulsarEventName,
  RecordStateChangedEvent,
  SpecialInputs,
  StreamStateChangedEvent,
  StudioModeStateChangedEvent,
  VideoSettings,
  VideoSettingsPatch,
  VideoSettingsPatchResult,
} from "./types.js";
