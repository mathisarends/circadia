import { createContext } from "@lit/context";
import type { CameraRig } from "../scene/camera-rig";
import type { Studio } from "../studio/studio";

export const studioContext = createContext<Studio>(Symbol("studio"));
export const rigContext = createContext<CameraRig>(Symbol("camera-rig"));
