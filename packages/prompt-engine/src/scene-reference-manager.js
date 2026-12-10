import { PromptEngineError } from "./errors.js";

const clone = value => structuredClone(value);

/**
 * Scene references are immutable, versioned baselines. A new location cannot
 * enter production until a human-approved reference image is attached.
 */
export class SceneReferenceManager {
  #scenes = new Map();

  registerBaseline({ location_id, version = 1, name, reference_image, spatial_layout, visual_facts = {}, approval }) {
    if (!location_id || !name) throw new PromptEngineError("INVALID_SCENE", "location_id and name are required.");
    if (!reference_image?.uri || !/^https?:\/\//.test(reference_image.uri)) {
      throw new PromptEngineError("SCENE_REFERENCE_REQUIRED", "A scene baseline requires a valid reference image URI.", { location_id });
    }
    if (approval?.status !== "approved" || !approval?.approved_by) {
      throw new PromptEngineError("SCENE_REFERENCE_NOT_APPROVED", "Scene reference must be explicitly approved by a reviewer.", { location_id, version });
    }
    if (!spatial_layout || typeof spatial_layout !== "object" || Array.isArray(spatial_layout)) {
      throw new PromptEngineError("SCENE_LAYOUT_REQUIRED", "A structured spatial_layout is required.", { location_id });
    }
    const versions = this.#scenes.get(location_id) ?? new Map();
    if (versions.has(version)) throw new PromptEngineError("SCENE_VERSION_EXISTS", "Scene versions are immutable; create a new version.", { location_id, version });
    const record = Object.freeze({
      location_id, version, name, reference_image: clone(reference_image),
      spatial_layout: clone(spatial_layout), visual_facts: clone(visual_facts),
      approval: clone(approval)
    });
    versions.set(version, record);
    this.#scenes.set(location_id, versions);
    return clone(record);
  }

  resolve(location_id, version) {
    const versions = this.#scenes.get(location_id);
    const record = version == null
      ? versions && [...versions.values()].sort((a,b) => b.version - a.version)[0]
      : versions?.get(version);
    if (!record) throw new PromptEngineError("SCENE_BASELINE_NOT_FOUND", "No approved scene baseline exists for the requested location/version.", { location_id, version });
    return clone(record);
  }

  lockShotToScene(shot, { location_id, version }) {
    const scene = this.resolve(location_id, version);
    return {
      ...clone(shot),
      assets: { ...clone(shot.assets ?? {}), location: location_id },
      asset_versions: { ...clone(shot.asset_versions ?? {}), [location_id]: scene.version },
      scene_reference: {
        location_id, version: scene.version,
        reference_image: clone(scene.reference_image),
        spatial_layout: clone(scene.spatial_layout)
      }
    };
  }

  list(location_id) {
    const versions = this.#scenes.get(location_id);
    return versions ? [...versions.values()].sort((a,b) => a.version - b.version).map(clone) : [];
  }
}
