import type { WallOrCorner } from "../home/reshaping";
import type { WallSpan } from "../home/room-geometry";
import type { Door, Lamp, Room, Sensor } from "../home/types";

export type Highlight =
  | { kind: "grips"; room: Room; grip?: WallOrCorner }
  | { kind: "alignment"; room: Room }
  | { kind: "door-spots"; spots: WallSpan[] };

export interface View {
  level: "home" | "room";
  room: Room;
  lamp: Lamp | null;
  hoveredLamp: Lamp | null;
  hoveredSensor: Sensor | null;
  hoveredDoor: Door | null;
  focusedDoor: Door | null;
  hoveredRoom: Room | null;
  phaseId: string | null;
  hoveredPhaseId: string | null;
  renamingRoom: Room | null;
  renamingPhaseId: string | null;
  highlight: Highlight | null;
}
