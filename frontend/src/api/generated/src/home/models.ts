import type { DoorSchema, PhaseSchema, RoomSchema } from "./events.ts";

export type HomeChangeSchema = {
  doors?: DoorSchema[] | null;
  phases?: PhaseSchema[] | null;
  /** Changed rooms. Null takes a room off the floor plan. */
  rooms?: { [key: string]: RoomSchema | null };
};
