import type { SavedHome } from "../home/home";
import type { Lamp, Room, Sensor } from "../home/types";
import type { SwitchedLight } from "./lights";
import type { Studio } from "./studio";

export interface HomeLink {
  readonly isDemo: boolean;
  readonly savedHome: SavedHome;
  start(studio: Studio): void;
  save(): void;
  advance(now: number): void;
  reportedLight(lamp: Lamp): SwitchedLight | null;
  reportMotion(sensor: Sensor): void;
  leaveRoom(room: Room): void;
  startOver(): void;
}
