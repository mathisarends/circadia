import type { DeviceDrag } from "./device-drag";
import type { DoorDrag } from "./door-drag";
import type { LightDrag } from "./light-drag";
import type { RoomDrag } from "./room-drag";
import type { ScrubDrag, TimingDrag } from "./strip-drags";
import type { TurnDrag } from "./turn-drag";

export interface ScreenPoint {
  x: number;
  y: number;
}

export interface Drag {
  move(point: ScreenPoint): void;
  end(isCancelled: boolean): void;
}

export type ActiveDrag = DeviceDrag | DoorDrag | RoomDrag | LightDrag | TimingDrag | ScrubDrag | TurnDrag;

export const screenPointOf = ({ clientX, clientY }: MouseEvent): ScreenPoint => ({ x: clientX, y: clientY });

export const distanceBetween = (a: ScreenPoint, b: ScreenPoint) => Math.hypot(a.x - b.x, a.y - b.y);
