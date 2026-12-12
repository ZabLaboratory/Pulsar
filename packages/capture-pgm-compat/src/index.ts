// Measure spatial contrast and frame-to-frame motion in recorded Program video.

export {
  measureFrameHealth,
  type FrameStats,
  type TemporalDiff,
  type HealthMeasurement,
  type MeasureFrameHealthOptions,
} from "./frame-health.js";
export {
  deriveSeparationThreshold,
  passesThreshold,
  checkMaterialSeparation,
  type SeparationThreshold,
  type MaterialSeparationOptions,
  type MaterialSeparationResult,
} from "./threshold.js";
export { startTestPageServer, type TestPageServer } from "./test-page-server.js";
export {
  runLiveCaptureSession,
  type Scenario,
  type LiveCaptureRecording,
  type RunLiveCaptureSessionOptions,
  type LiveCaptureSessionResult,
} from "./live-capture-session.js";
