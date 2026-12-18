import { describe, expect, it, vi } from "vitest";
import { mountAnimationLayer, type AnimationLayerOptions } from "../src/animation-layer.js";

const options: AnimationLayerOptions = {
  inputName: "ZabOverlay:motion:d2526199-a574-486c-8587-5e8fbeb946ec",
  sceneNames: ["Preview", "B"], url: "http://127.0.0.1:39101/motion/run?ticket=test",
  width: 1920, height: 1080, muted: true, volume: 0.6,
};

/** Graph oracle models named inputs and per-scene items independently of requests. */
function engine() {
  let present = false, settings: Record<string, unknown> = {}, muted = false, volume = 1, monitor = "OBS_MONITORING_TYPE_MONITOR_ONLY";
  let uuid = "owned-native-uuid";
  const graph = new Map<string, Record<string, unknown>[]>([["Preview", [{sceneItemId: 1, sceneItemIndex: 0, sourceName: "camera"}]], ["B", [{sceneItemId: 2, sceneItemIndex: 0, sourceName: "game"}]]]);
  const item = (args: Record<string, unknown>) => graph.get(String(args.sceneName))?.find(i => i.sceneItemId === args.sceneItemId);
  const call = vi.fn(async (type: string, args: Record<string, unknown> = {}): Promise<unknown> => {
    switch (type) {
      case "GetInputList": return {inputs: present ? [{inputName: options.inputName, inputUuid: uuid, inputKind: "browser_source"}] : []};
      case "GetSceneList": return {scenes: [...graph.keys()].map(sceneName => ({sceneName}))};
      case "GetInputKindList": return {inputKinds: ["browser_source"]};
      case "GetVideoSettings": return {baseWidth: 1920, baseHeight: 1080};
      case "CreateInput": {
        present = true; settings = {...args.inputSettings as Record<string, unknown>};
        graph.get(String(args.sceneName))!.push({sourceName: options.inputName, sourceUuid: uuid, sceneItemId: 3, sceneItemEnabled: args.sceneItemEnabled, sceneItemIndex: 1});
        return {inputUuid: uuid, sceneItemId: 3};
      }
      case "CreateSceneItem": graph.get(String(args.sceneName))!.push({sourceName: options.inputName, sourceUuid: uuid, sceneItemId: 4, sceneItemEnabled: args.sceneItemEnabled, sceneItemIndex: 1}); return {sceneItemId: 4};
      case "GetSceneItemId": return {sceneItemId: graph.get(String(args.sceneName))!.find(i => i.sourceUuid === uuid)?.sceneItemId};
      case "SetInputMute": muted = Boolean(args.inputMuted); return undefined;
      case "SetInputVolume": volume = Number(args.inputVolumeMul); return undefined;
      case "SetInputAudioMonitorType": monitor = String(args.monitorType); return undefined;
      case "SetSceneItemTransform": item(args)!.sceneItemTransform = args.sceneItemTransform; return undefined;
      case "SetSceneItemIndex": item(args)!.sceneItemIndex = args.sceneItemIndex; return undefined;
      case "SetSceneItemLocked": item(args)!.sceneItemLocked = args.sceneItemLocked; return undefined;
      case "SetSceneItemEnabled": item(args)!.sceneItemEnabled = args.sceneItemEnabled; return undefined;
      case "GetSceneItemList": return {sceneItems: graph.get(String(args.sceneName))};
      case "GetInputSettings": return {inputKind: "browser_source", inputSettings: {...settings}};
      case "GetInputMute": return {inputMuted: muted};
      case "GetInputVolume": return {inputVolumeMul: volume};
      case "GetInputAudioMonitorType": return {monitorType: monitor};
      case "RemoveInput": {
        if (args.inputUuid !== uuid) throw new Error("FOREIGN_DELETE");
        present = false; for (const [name, list] of graph) graph.set(name, list.filter(i => i.sourceUuid !== uuid)); return undefined;
      }
      default: throw new Error("UNEXPECTED_MUTATION " + type);
    }
  });
  return {call, graph, replace: () => {uuid = "foreign-uuid";}, tamper: (key: string, val: unknown) => {settings[key] = val;}};
}

describe("host-owned animation surface", () => {
  it("mounts one input across requested scenes without changing other items, verifies and disposes", async () => {
    const obs = engine();
    const layer = await mountAnimationLayer(obs, options);
    await layer.verify();
    expect(obs.graph.get("Preview")?.map(i => i.sourceName)).toEqual(["camera", options.inputName]);
    expect(obs.graph.get("B")?.map(i => i.sourceName)).toEqual(["game", options.inputName]);
    await Promise.all([layer.dispose(), layer.dispose()]);
    await layer.dispose();
    expect(obs.graph.get("Preview")?.map(i => i.sourceName)).toEqual(["camera"]);
    expect(obs.call.mock.calls.filter(([name]) => name === "RemoveInput")).toHaveLength(1);
    await expect(layer.verify()).rejects.toThrow("ANIMATION_LAYER_ABSENT");
  });

  it("keeps Preview audio muted and permits explicit audio on Program layers", async () => {
    const obs = engine();
    await mountAnimationLayer(obs, {...options, muted: false, sceneNames: ["B"]});
    const create = obs.call.mock.calls.find(([name]) => name === "CreateInput")![1]!;
    expect(create.inputSettings).toMatchObject({reroute_audio: true, webpage_control_level: 0, fps_custom: true, shutdown: false});
    expect(obs.call).toHaveBeenCalledWith("SetInputMute", expect.objectContaining({inputMuted: false}));
  });

  it.each(["https://127.0.0.1:1/", "http://localhost:3/", "file:///x", "http://127.0.0.1/", "http://user:pass@127.0.0.1:3/", "http://127.0.0.1:3/#x", "http://example.org:3/"])("rejects unsafe URL before changing a graph %s", async url => {
    const obs = engine();
    await expect(mountAnimationLayer(obs, {...options, url})).rejects.toThrow("ANIMATION_URL_INVALID");
    expect(obs.call).not.toHaveBeenCalled();
  });

  it("rejects missing scenes, duplicate scenes and existing sources before mutation", async () => {
    const obs = engine();
    await expect(mountAnimationLayer(obs, {...options, sceneNames: ["missing"]})).rejects.toThrow("ANIMATION_SCENE_MISSING");
    await expect(mountAnimationLayer(obs, {...options, sceneNames: ["B", "B"]})).rejects.toThrow("ANIMATION_SCENES_INVALID");
    const layer = await mountAnimationLayer(obs, options);
    await expect(mountAnimationLayer(obs, options)).rejects.toThrow("ANIMATION_INPUT_EXISTS");
    await layer.dispose();
  });

  it("refuses to delete an input replaced by someone else under the same name", async () => {
    const obs = engine();
    const layer = await mountAnimationLayer(obs, options);
    obs.replace();
    await expect(layer.verify()).rejects.toThrow("ANIMATION_OWNERSHIP_CHANGED");
    await expect(layer.dispose()).rejects.toThrow("ANIMATION_OWNERSHIP_CHANGED");
    expect(obs.call.mock.calls.filter(([name]) => name === "RemoveInput")).toHaveLength(0);
  });

  it("detects an altered browser setting and graph order", async () => {
    const obs = engine();
    const layer = await mountAnimationLayer(obs, options);
    obs.tamper("webpage_control_level", 5);
    await expect(layer.verify()).rejects.toThrow("ANIMATION_SETTINGS_CHANGED");
    obs.tamper("webpage_control_level", 0);
    obs.graph.get("B")![1]!.sceneItemIndex = 0;
    obs.graph.get("B")![0]!.sceneItemIndex = 1;
    await expect(layer.verify()).rejects.toThrow("ANIMATION_PLACEMENT_CHANGED");
    await layer.dispose();
  });

  it("cleans a partial mount after an audio or scene mutation failure", async () => {
    const obs = engine(), orig = obs.call.getMockImplementation()!;
    obs.call.mockImplementation(async (name, args) => {
      if (name === "CreateSceneItem") throw new Error("INJECTED");
      return orig(name, args);
    });
    await expect(mountAnimationLayer(obs, options)).rejects.toThrow("INJECTED");
    expect(obs.graph.get("Preview")!.length).toBe(1);
    expect(obs.call).toHaveBeenCalledWith("RemoveInput", {inputUuid: "owned-native-uuid"});
  });

  it("does not remove by name after an ambiguous create timeout", async () => {
    const obs = engine(), orig = obs.call.getMockImplementation()!;
    obs.call.mockImplementation(async (name, args) => {
      if (name === "CreateInput") {await orig(name, args); throw new Error("TIMEOUT");}
      return orig(name, args);
    });
    await expect(mountAnimationLayer(obs, options)).rejects.toThrow("TIMEOUT");
    expect(obs.call.mock.calls.filter(([name]) => name === "RemoveInput")).toHaveLength(0);
  });
});

describe("persistent animation surface", () => {
  it("keeps a standby browser disabled and muted, routes twice with a single input", async () => {
    const obs = engine();
    const layer = await mountAnimationLayer(obs, {...options, sceneNames:["Preview"], standby:true, muted:false});
    expect(obs.graph.get("Preview")![1]!.sceneItemEnabled).toBe(false);
    expect(await obs.call("GetInputMute")).toEqual({inputMuted:true});
    await layer.route({sceneNames:["B"],volume:.3,muted:false});
    expect(obs.graph.get("Preview")![1]!.sceneItemEnabled).toBe(false);
    expect(obs.graph.get("B")![1]!.sceneItemEnabled).toBe(true);
    await layer.route({sceneNames:["Preview"],volume:.6,muted:true});
    expect(obs.graph.get("B")![1]!.sceneItemEnabled).toBe(false);
    expect(obs.graph.get("Preview")![1]!.sceneItemEnabled).toBe(true);
    await layer.route({sceneNames:[],volume:.6,muted:false});
    expect(await obs.call("GetInputMute")).toEqual({inputMuted:true});
    const calls = obs.call.mock.calls;
    expect(calls.filter(([name])=>name==="CreateInput")).toHaveLength(1);
    expect(calls.filter(([name])=>name==="CreateSceneItem")).toHaveLength(1);
    expect(calls.filter(([name])=>name==="RemoveInput")).toHaveLength(0);
    await layer.verify();
    await layer.dispose();
  });

  it("accepts other items above its standby anchor and restores top on admission",async()=>{
    const obs=engine();
    const layer=await mountAnimationLayer(obs,{...options,sceneNames:["Preview"],standby:true});
    obs.graph.get("Preview")!.push({sourceName:"foreign",sceneItemId:55,sceneItemIndex:2});
    await layer.verify();
    const before={...obs.graph.get("Preview")![2]};
    await layer.route({sceneNames:["Preview"],volume:1,muted:true});
    expect(obs.graph.get("Preview")![1]!.sceneItemIndex).toBe(2);
    expect(obs.graph.get("Preview")![2]).toEqual(before);
    await layer.dispose();
  });

  it("reconciles references and deleted scenes without replacing the input",async()=>{
    const obs=engine();
    const layer=await mountAnimationLayer(obs,options);
    obs.graph.set("B",[{sourceName:"new-camera",sceneItemId:55,sceneItemIndex:0}]);
    await layer.route({sceneNames:["B"],volume:.2,muted:true});
    expect(obs.graph.get("B")!.map(i=>i.sourceName)).toEqual(["new-camera",options.inputName]);
    obs.graph.delete("Preview");
    await layer.route({sceneNames:["B"],volume:.2,muted:true});
    await layer.verify();
    expect(obs.call.mock.calls.filter(([name])=>name==="CreateInput")).toHaveLength(1);
    await layer.dispose();
  });

  it("parks after missing targets and mutation failures, then permits explicit recovery",async()=>{
    const obs=engine();
    const layer=await mountAnimationLayer(obs,options);
    await expect(layer.route({sceneNames:["missing"],volume:.3,muted:false})).rejects.toThrow("ANIMATION_SCENE_MISSING");
    expect(obs.graph.get("B")![1]!.sceneItemEnabled).toBe(false);
    expect(obs.graph.get("Preview")![1]!.sceneItemEnabled).toBe(false);
    const orig=obs.call.getMockImplementation()!;
    let fail=true;
    obs.call.mockImplementation(async(name,args)=>{
      if(name==="SetSceneItemTransform"&&fail){fail=false;throw Error("INJECTED");}
      return orig(name,args);
    });
    await expect(layer.route({sceneNames:["B"],volume:.3,muted:false})).rejects.toThrow("INJECTED");
    expect(await obs.call("GetInputMute")).toEqual({inputMuted:true});
    await layer.route({sceneNames:["B"],volume:.3,muted:false});
    await layer.verify();
    await layer.dispose();
  });

  it("serializes routes with disposal and snapshots queued destinations",async()=>{
    const obs=engine();
    const layer=await mountAnimationLayer(obs,{...options,standby:true});
    const destinations=["B"];
    const first=layer.route({sceneNames:destinations,volume:.1,muted:true});
    destinations[0]="missing";
    const second=layer.route({sceneNames:["Preview"],volume:.5,muted:true});
    const disposal=layer.dispose();
    await Promise.all([first,second,disposal]);
    expect(obs.graph.get("B")!.map(i=>i.sourceName)).toEqual(["game"]);
    expect(obs.call.mock.calls.filter(([name])=>name==="RemoveInput")).toHaveLength(1);
    await expect(layer.route({sceneNames:[],volume:0,muted:true})).rejects.toThrow("ANIMATION_LAYER_ABSENT");
  });

  it("refuses a foreign reference under the owned name",async()=>{
    const obs=engine();
    const layer=await mountAnimationLayer(obs,{...options,sceneNames:["Preview"],standby:true});
    obs.graph.get("B")!.push({sourceName:options.inputName,sourceUuid:"foreign",sceneItemId:58,sceneItemIndex:1,sceneItemEnabled:true});
    await expect(layer.route({sceneNames:["B"],volume:.6,muted:true})).rejects.toThrow("ANIMATION_ITEM_OWNERSHIP_CHANGED");
    expect(obs.graph.get("B")![1]!.sceneItemEnabled).toBe(true);
    await layer.dispose();
  });
});
