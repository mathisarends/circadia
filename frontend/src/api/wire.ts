import { isSame, pick, sortedById } from "../core/collections";
import type { Home, SavedHome } from "../home/home";
import { type Device, type Light, type LightByPhase, type RoomLight } from "../home/types";
import type {
  DoorSchema,
  HomeChangeSchema,
  HomeSchema,
  LampSchema,
  PhaseSchema,
  RoomLightSchema,
  RoomSchema,
  SensorSchema,
} from "./generated/src/home";

export interface Plan {
  phases: PhaseSchema[];
  rooms: Record<string, RoomSchema>;
  doors: DoorSchema[];
}

const PHASE_KEYS = ["id", "name", "start", "fade", "sun"] as const;
const DOOR_KEYS = ["id", "x", "z", "horizontal", "width"] as const;
const LAMP_KEYS = ["id", "name", "roomId", "kind", "x", "z"] as const;
const SENSOR_KEYS = ["id", "name", "roomId", "x", "y", "z", "nx", "nz", "atDoor"] as const;
const ROOM_KEYS = [
  "id",
  "name",
  "type",
  "x",
  "z",
  "width",
  "depth",
  "shape",
  "viewAngle",
  "holdSeconds",
  "wantsDoor",
] as const;

const sceneOptions = ({ hueBase, absolute, dynamic, adaptive }: Partial<RoomLightSchema>) =>
  hueBase ? { hueBase, absolute: !!absolute, dynamic: !!dynamic, adaptive: !!adaptive } : {};

const lightFrom = ({ brightness, warmth, lamps, ...options }: RoomLightSchema): RoomLight => ({
  ...sceneOptions(options),
  brightness,
  warmth,
  ...(lamps && Object.keys(lamps).length && { lamps }),
});

const lightsFrom = (applied: Record<string, RoomLightSchema>): LightByPhase =>
  Object.fromEntries(Object.entries(applied).map(([phaseId, light]) => [phaseId, lightFrom(light)]));

const isLampSchema = (device: LampSchema | SensorSchema): device is LampSchema => "kind" in device;
const sensorFrom = (sensor: SensorSchema) => ({ ...sensor, battery: null });
const deviceFrom = (device: LampSchema | SensorSchema): Device =>
  isLampSchema(device) ? device : sensorFrom(device);

export const savedHomeFrom = (home: HomeSchema): SavedHome => ({
  climate: home.climate,
  heating: home.heating,
  phases: home.phases.map(({ sun, ...phase }) => ({ ...phase, ...(sun && { sun }) })),
  rooms: home.rooms.map((room) => ({
    ...room,
    sensors: room.sensors.map(sensorFrom),
    applied: lightsFrom(room.applied),
  })),
  occupiedRoomId: null,
  doors: home.doors,
  spare: home.spare.map(deviceFrom),
  waitingRooms: home.waitingRooms.map((room) => ({
    ...room,
    applied: lightsFrom(room.applied),
    devices: [],
  })),
});

const plainLight = ({ brightness, warmth, color }: Light) => ({
  brightness,
  warmth,
  ...(color && { color }),
});

const lightOnWire = (light: RoomLight): RoomLightSchema => ({
  ...plainLight(light),
  ...sceneOptions(light),
  lamps: Object.fromEntries(
    Object.keys(light.lamps ?? {})
      .sort()
      .map((lampId) => [lampId, plainLight(light.lamps![lampId])]),
  ),
});

const inMillimeters = (_: string, value: unknown) =>
  typeof value === "number" ? Math.round(value * 1000) / 1000 : value;

export function planOf(home: Home): Plan {
  const phaseIds = home.appliedPhases.map(({ id }) => id);
  const plan: Plan = {
    phases: home.appliedPhases.map((phase) => pick(phase, PHASE_KEYS)),
    rooms: Object.fromEntries(
      home.rooms.map((room) => [
        room.id,
        {
          ...pick(room, ROOM_KEYS),
          lamps: sortedById(room.lamps).map((lamp) => pick(lamp, LAMP_KEYS)),
          sensors: sortedById(room.sensors).map((sensor) => pick(sensor, SENSOR_KEYS)),
          applied: Object.fromEntries(phaseIds.map((id) => [id, lightOnWire(room.applied[id])])),
        },
      ]),
    ),
    doors: home.doors.map((door) => pick(door, DOOR_KEYS)),
  };
  return JSON.parse(JSON.stringify(plan, inMillimeters)) as Plan;
}

export function changeBetween(before: Plan, after: Plan): HomeChangeSchema | null {
  const rooms: Record<string, RoomSchema | null> = {};
  for (const id of Object.keys(before.rooms)) if (!after.rooms[id]) rooms[id] = null;
  for (const [id, room] of Object.entries(after.rooms)) if (!isSame(before.rooms[id], room)) rooms[id] = room;
  const change: HomeChangeSchema = {
    ...(!isSame(before.phases, after.phases) && { phases: after.phases }),
    ...(!isSame(before.doors, after.doors) && { doors: after.doors }),
    ...(Object.keys(rooms).length && { rooms }),
  };
  return Object.keys(change).length ? change : null;
}
