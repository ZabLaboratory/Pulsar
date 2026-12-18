/** Host-owned browser surface. Playback and media switching remain host responsibilities. */
export interface AnimationLayerObs {
  call(type: string, data?: Record<string, unknown>): Promise<unknown>;
}

export interface AnimationLayerOptions {
  inputName: string;
  sceneNames: string[];
  url: string;
  width: number;
  height: number;
  muted: boolean;
  volume: number;
  /** Keep the browser loaded, silent and disabled until route is called. */
  standby?: boolean;
}

export interface AnimationLayerRoute {
  sceneNames: string[];
  volume: number;
  muted: boolean;
}

export interface AnimationLayer {
  /** Reuse the same input; an empty scene list parks it silently. */
  route(options: AnimationLayerRoute): Promise<void>;
  /** Verifies configuration, ownership and graph placement. Does not certify painted frames. */
  verify(): Promise<void>;
  /** Removes this input and its scene references. Safe to repeat after successful disposal. */
  dispose(): Promise<void>;
}

type RecordValue = Record<string, unknown>;
function record(value: unknown): RecordValue {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error("ANIMATION_RESPONSE_INVALID");
  return value as RecordValue;
}
function array(value: unknown): RecordValue[] {
  if (!Array.isArray(value)) throw new Error("ANIMATION_RESPONSE_INVALID");
  return value.map(record);
}

function validate(options: AnimationLayerOptions): void {
  if (!/^ZabOverlay:motion:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(options.inputName))
    throw new Error("ANIMATION_NAME_INVALID");
  let url: URL;
  try { url = new URL(options.url); } catch { throw new Error("ANIMATION_URL_INVALID"); }
  if (url.protocol !== "http:" || url.hostname !== "127.0.0.1" || !url.port || url.username || url.password || url.hash)
    throw new Error("ANIMATION_URL_INVALID");
  if (!Array.isArray(options.sceneNames) || options.sceneNames.length < 1 || options.sceneNames.length > 16 ||
      new Set(options.sceneNames).size !== options.sceneNames.length ||
      options.sceneNames.some(name => typeof name !== "string" || !name.trim() || name.length > 256))
    throw new Error("ANIMATION_SCENES_INVALID");
  if (options.standby !== undefined && typeof options.standby !== "boolean")
    throw new Error("ANIMATION_OPTIONS_INVALID");
  if (![options.width, options.height].every(n => Number.isInteger(n) && n >= 1 && n <= 8192) ||
      typeof options.muted !== "boolean" || !Number.isFinite(options.volume) || options.volume < 0 || options.volume > 1)
    throw new Error("ANIMATION_OPTIONS_INVALID");
}

/**
 * Mount one independently clocked LSML page above each requested existing scene.
 * A fresh UUID name and engine input UUID fence every readback/removal. This helper
 * never commands a Take or creates, replaces or clears an existing scene.
 */
export async function mountAnimationLayer(obs: AnimationLayerObs, supplied: AnimationLayerOptions): Promise<AnimationLayer> {
  const options = { ...supplied, sceneNames: [...supplied.sceneNames] };
  validate(options);
  const call = async (type: string, data?: RecordValue) => record((await obs.call(type, data)) ?? {});
  const inputs = async () => array((await call("GetInputList")).inputs);
  if ((await inputs()).some(input => input.inputName === options.inputName))
    throw new Error("ANIMATION_INPUT_EXISTS");
  const scenes = array((await call("GetSceneList")).scenes);
  if (!options.sceneNames.every(name => scenes.some(scene => scene.sceneName === name)))
    throw new Error("ANIMATION_SCENE_MISSING");
  const kinds = (await call("GetInputKindList")).inputKinds;
  if (!Array.isArray(kinds) || !kinds.includes("browser_source"))
    throw new Error("ANIMATION_BROWSER_UNAVAILABLE");
  const video = await call("GetVideoSettings");
  if (![video.baseWidth, video.baseHeight].every(n => typeof n === "number" && Number.isInteger(n) && n >= 1 && n <= 8192))
    throw new Error("ANIMATION_VIDEO_SETTINGS_INVALID");
  const settings = {
    url: options.url, width: options.width, height: options.height,
    is_local_file: false, fps: 60, fps_custom: true, shutdown: false,
    restart_when_active: false, reroute_audio: true, webpage_control_level: 0,
    css: "html,body{background:transparent!important;margin:0;overflow:hidden}",
  };
  let inputUuid: string | null = null;
  let disposed = false;
  let queue: Promise<void> = Promise.resolve();
  const serialize = (run: () => Promise<void>): Promise<void> => {
    const next = queue.then(run);
    queue = next.catch(() => {});
    return next;
  };
  let routing: AnimationLayerRoute = {sceneNames: [], volume: options.volume, muted: true};
  const itemIds = new Map<string, number>();
  const transform = {
    positionX: 0, positionY: 0, rotation: 0, scaleX: 1, scaleY: 1,
    alignment: 5, boundsType: "OBS_BOUNDS_SCALE_INNER", boundsAlignment: 0,
    boundsWidth: video.baseWidth, boundsHeight: video.baseHeight,
    cropLeft: 0, cropTop: 0, cropRight: 0, cropBottom: 0,
  };
  const owned = async (): Promise<boolean> => {
    if (!inputUuid) throw new Error("ANIMATION_OWNERSHIP_UNKNOWN");
    const matches = (await inputs()).filter(input => input.inputUuid === inputUuid || input.inputName === options.inputName);
    if (!matches.length) return false;
    if (matches.length !== 1 || matches[0]?.inputUuid !== inputUuid || matches[0]?.inputName !== options.inputName || matches[0]?.inputKind !== "browser_source")
      throw new Error("ANIMATION_OWNERSHIP_CHANGED");
    return true;
  };
  const sceneItems = async (sceneName: string) => array((await call("GetSceneItemList", {sceneName})).sceneItems);
  const findItem = (items: RecordValue[]) => {
    const matches = items.filter(item => item.sourceUuid === inputUuid || item.sourceName === options.inputName);
    if (matches.length > 1 || matches.some(item => item.sourceUuid !== inputUuid || item.sourceName !== options.inputName))
      throw new Error("ANIMATION_ITEM_OWNERSHIP_CHANGED");
    return matches[0];
  };
  const reconcile = async (targets: string[]) => {
    const scenes = array((await call("GetSceneList")).scenes);
    if (!targets.every(name => scenes.some(scene => scene.sceneName === name)))
      throw new Error("ANIMATION_SCENE_MISSING");
    for (const name of itemIds.keys()) if (!scenes.some(scene => scene.sceneName === name)) itemIds.delete(name);
    for (const sceneName of targets) {
      let item = findItem(await sceneItems(sceneName));
      if (!item) item = await call("CreateSceneItem", {sceneName, sourceUuid: inputUuid, sceneItemEnabled: false});
      const id = item.sceneItemId;
      if (typeof id !== "number" || !Number.isInteger(id) || id < 0) throw new Error("ANIMATION_ITEM_MISSING");
      itemIds.set(sceneName, id);
    }
  };
  const park = async () => {
    await call("SetInputMute", {inputUuid, inputMuted: true});
    routing = {...routing, sceneNames: [], muted: true};
    const scenes = array((await call("GetSceneList")).scenes);
    for (const [sceneName] of itemIds) {
      if (!scenes.some(scene => scene.sceneName === sceneName)) {itemIds.delete(sceneName); continue;}
      const item = findItem(await sceneItems(sceneName));
      if (!item) {itemIds.delete(sceneName); continue;}
      itemIds.set(sceneName, Number(item.sceneItemId));
      await call("SetSceneItemEnabled", {sceneName, sceneItemId: item.sceneItemId, sceneItemEnabled: false});
    }
  };
  const verify = async (): Promise<void> => {
    if (disposed || !(await owned())) throw new Error("ANIMATION_LAYER_ABSENT");
    const actual = await call("GetInputSettings", {inputUuid});
    const actualSettings = record(actual.inputSettings);
    if (actual.inputKind !== "browser_source" || Object.entries(settings).some(([key, value]) => actualSettings[key] !== value))
      throw new Error("ANIMATION_SETTINGS_CHANGED");
    const mute = await call("GetInputMute", {inputUuid});
    const gain = await call("GetInputVolume", {inputUuid});
    const monitor = await call("GetInputAudioMonitorType", {inputUuid});
    if (mute.inputMuted !== routing.muted || typeof gain.inputVolumeMul !== "number" ||
        Math.abs(gain.inputVolumeMul - routing.volume) > 0.0001 || monitor.monitorType !== "OBS_MONITORING_TYPE_NONE")
      throw new Error("ANIMATION_AUDIO_CHANGED");
    for (const [sceneName, id] of itemIds) {
      const items = await sceneItems(sceneName);
      const item = findItem(items);
      const enabled = routing.sceneNames.includes(sceneName);
      if (!item || item.sceneItemId !== id || item.sceneItemEnabled !== enabled || item.sceneItemLocked !== true ||
          (enabled && item.sceneItemIndex !== Math.max(...items.map(i => Number(i.sceneItemIndex)))))
        throw new Error("ANIMATION_PLACEMENT_CHANGED");
      const current = record(item.sceneItemTransform);
      if (Object.entries(transform).some(([key, value]) => typeof value === "number"
        ? typeof current[key] !== "number" || Math.abs((current[key] as number) - value) > 0.01
        : current[key] !== value)) throw new Error("ANIMATION_TRANSFORM_CHANGED");
    }
  };
  const route = async (suppliedRoute: AnimationLayerRoute) => {
    const next = {...suppliedRoute, sceneNames: [...suppliedRoute.sceneNames]};
    if (!Array.isArray(next.sceneNames) || next.sceneNames.length > 16 || new Set(next.sceneNames).size !== next.sceneNames.length ||
        next.sceneNames.some(name => typeof name !== "string" || !name.trim() || name.length > 256)) throw new Error("ANIMATION_SCENES_INVALID");
    if (typeof next.muted !== "boolean" || !Number.isFinite(next.volume) || next.volume < 0 || next.volume > 1)
      throw new Error("ANIMATION_OPTIONS_INVALID");
    if (disposed || !(await owned())) throw new Error("ANIMATION_LAYER_ABSENT");
    if (!next.sceneNames.length) next.muted = true;
    try {
      await park();
      await reconcile(next.sceneNames);
      await call("SetInputVolume", {inputUuid, inputVolumeMul: next.volume});
      for (const sceneName of next.sceneNames) {
        const id = itemIds.get(sceneName)!;
        await call("SetSceneItemTransform", {sceneName, sceneItemId: id, sceneItemTransform: transform});
        await call("SetSceneItemLocked", {sceneName, sceneItemId: id, sceneItemLocked: true});
        const items = await sceneItems(sceneName);
        if (findItem(items)?.sceneItemId !== id) throw new Error("ANIMATION_ITEM_OWNERSHIP_CHANGED");
        await call("SetSceneItemIndex", {sceneName, sceneItemId: id, sceneItemIndex: items.length - 1});
      }
      for (const sceneName of next.sceneNames) await call("SetSceneItemEnabled", {sceneName, sceneItemId: itemIds.get(sceneName), sceneItemEnabled: true});
      await call("SetInputMute", {inputUuid, inputMuted: next.muted});
      routing = next;
      await verify();
    } catch (error) {
      if (await owned()) {
        try {await park();} catch (cleanup) {throw new AggregateError([error, cleanup], "ANIMATION_ROUTE_AND_PARK_FAILED");}
      }
      throw error;
    }
  };
  const dispose = async () => {
    if (disposed) return;
    if (await owned()) await call("RemoveInput", {inputUuid});
    disposed = true;
  };
  try {
    // Engine UUID is required. An ambiguous CreateInput error is never followed
    // by a name-based deletion, which could remove another caller's source.
    const created = await call("CreateInput", {
      sceneName: options.sceneNames[0], inputName: options.inputName,
      inputKind: "browser_source", inputSettings: settings, sceneItemEnabled: false,
    });
    if (typeof created.inputUuid !== "string" || !created.inputUuid)
      throw new Error("ANIMATION_OWNERSHIP_UNKNOWN");
    inputUuid = created.inputUuid;
    await call("SetInputMute", {inputUuid, inputMuted: true});
    const id = created.sceneItemId;
    if (typeof id !== "number" || !Number.isInteger(id) || id < 0) throw new Error("ANIMATION_ITEM_MISSING");
    itemIds.set(options.sceneNames[0]!, id);
    await call("SetInputAudioMonitorType", {inputUuid, monitorType: "OBS_MONITORING_TYPE_NONE"});
    await call("SetSceneItemTransform", {sceneName: options.sceneNames[0], sceneItemId: id, sceneItemTransform: transform});
    await call("SetSceneItemLocked", {sceneName: options.sceneNames[0], sceneItemId: id, sceneItemLocked: true});
    await route({sceneNames: options.standby ? [] : options.sceneNames, volume: options.volume, muted: options.muted});
    return {
      verify: () => serialize(verify),
      route: next => {
        const copy = {...next, sceneNames: [...next.sceneNames]};
        return serialize(() => route(copy));
      },
      dispose: () => serialize(dispose),
    };
  } catch (error) {
    if (inputUuid) {
      try { await dispose(); } catch (cleanup) {
        throw new AggregateError([error, cleanup], "ANIMATION_MOUNT_AND_CLEANUP_FAILED");
      }
    }
    throw error;
  }
}
