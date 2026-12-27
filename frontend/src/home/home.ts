import { highestBy, isSame, pick, removeFrom } from "../core/collections";
import { wrapMinutes } from "../core/clock";
import type { RoomId } from "../api/generated/src";
import { hallOf } from "./doors";
import { floorOf } from "./room-geometry";
import {
  devicesOf,
  isLamp,
  type Device,
  type Door,
  type FloorPlan,
  type HeatingStep,
  type Phase,
  type Room,
  type Sensor,
  type SensorPlace,
  type WaitingRoom,
} from "./types";

const SAVED_ROOM_KEYS = [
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
  "lamps",
  "sensors",
  "applied",
  "hueScenes",
  "canAdapt",
  "wantsDoor",
] as const;

const WAITING_ROOM_KEYS = ["id", "name", "holdSeconds", "applied", "hueScenes", "canAdapt"] as const;
const LAMP_PLACE_KEYS = ["kind", "x", "z"] as const;
const SENSOR_PLACE_KEYS = ["x", "y", "z", "nx", "nz"] as const;
const SENSOR_STATE_KEYS = ["roomId", ...SENSOR_PLACE_KEYS] as const;

export type SavedRoom = Pick<Room, (typeof SAVED_ROOM_KEYS)[number]>;

interface RoomClimate {
  temperature: number | null;
  humidity: number | null;
  advice: string;
}

export interface SavedHome {
  climate?: Record<string, RoomClimate>;
  heating?: Record<string, HeatingStep[]>;
  phases: Phase[];
  rooms: SavedRoom[];
  occupiedRoomId: RoomId | null;
  doors: Door[];
  spare: Device[];
  waitingRooms: WaitingRoom[];
}

export type Undo = () => void;

export const createRoom = (saved: SavedRoom): Room => ({
  ...saved,
  draft: structuredClone(saved.applied),
  isLit: false,
  lastMotionAt: 0,
  visits: [],
});

export const sensorPlaceOf = (sensor: Sensor): SensorPlace => pick(sensor, SENSOR_PLACE_KEYS);

const placeOf = (device: Device) =>
  isLamp(device) ? pick(device, LAMP_PLACE_KEYS) : pick(device, SENSOR_STATE_KEYS);

const byId = <T extends { id: string }>(things: readonly T[]) =>
  new Map(things.map((thing) => [thing.id, thing]));

function rememberEach<T extends object>(things: readonly T[], stateOf: (thing: T) => object) {
  const remembered = things.map((thing) => ({ thing, was: structuredClone(stateOf(thing)) }));
  return () => remembered.map(({ thing, was }) => Object.assign(thing, structuredClone(was)));
}

export class Home implements FloorPlan {
  climate: Map<string, RoomClimate>;
  heating: Map<string, HeatingStep[]>;
  rooms: Room[];
  doors: Door[];
  spare: Device[];
  waitingRooms: WaitingRoom[];
  appliedPhases: Phase[];
  phases: Phase[];
  occupiedRoom: Room;

  constructor(saved: SavedHome) {
    this.climate = new Map(Object.entries(saved.climate ?? {}));
    const { phases, rooms, occupiedRoomId, doors, spare, waitingRooms, heating } = structuredClone(saved);
    this.heating = new Map(Object.entries(heating ?? {}));
    this.rooms = rooms.map(createRoom);
    this.doors = doors;
    this.spare = spare;
    this.waitingRooms = waitingRooms;
    this.appliedPhases = phases;
    this.phases = structuredClone(phases);
    this.occupiedRoom = this.rooms.find(({ id }) => id === occupiedRoomId) ?? this.hall;
  }

  get hall() {
    return hallOf(this);
  }

  get roomsWithLamps() {
    const withLamps = this.rooms.filter((room) => room.lamps.length);
    return withLamps.length ? withLamps : this.rooms;
  }

  get rightmostRoom() {
    return highestBy(this.rooms, (room) => room.x + room.width)!;
  }

  get hasUnappliedChanges() {
    return (
      !isSame(this.appliedPhases, this.phases) || this.rooms.some((room) => !isSame(room.applied, room.draft))
    );
  }

  roomOf(device: Device) {
    return this.rooms.find((room) => devicesOf(room).includes(device));
  }

  phaseIndexOf(phaseId: string | null) {
    return this.phases.findIndex(({ id }) => id === phaseId);
  }

  temperatureAt(room: Room, minute: number, away: boolean) {
    const time = wrapMinutes(minute);
    const step = this.heating.get(room.id)?.findLast((entry) => entry.minute <= time);
    return step ? (away ? step.away : step.home) : null;
  }

  adopt({ phases, rooms, doors, spare, waitingRooms, heating, climate }: SavedHome) {
    this.climate = new Map(Object.entries(climate ?? {}));
    this.heating = new Map(Object.entries(heating ?? {}));
    const devices = byId([...this.rooms.flatMap(devicesOf), ...this.spare]);
    const roomsBefore = byId(this.rooms);
    const doorsBefore = byId(this.doors);
    const known = <T extends Device>(device: T) => Object.assign(devices.get(device.id) ?? {}, device) as T;
    if (isSame(this.appliedPhases, this.phases)) this.phases = structuredClone(phases);
    this.appliedPhases = phases;
    this.rooms = rooms.map((saved) => {
      const lamps = saved.lamps.map(known);
      const sensors = saved.sensors.map(known);
      const room = roomsBefore.get(saved.id);
      if (!room) return createRoom({ ...saved, lamps, sensors });
      const draft = isSame(room.applied, room.draft) ? structuredClone(saved.applied) : room.draft;
      return Object.assign(room, saved, { lamps, sensors, draft });
    });
    this.doors = doors.map((door) => Object.assign(doorsBefore.get(door.id) ?? {}, door));
    this.spare = spare.map(known);
    this.waitingRooms = waitingRooms;
    if (!this.rooms.includes(this.occupiedRoom)) this.occupiedRoom = this.hall;
    this.giveLightToEveryPhase();
  }

  applyDraft() {
    this.appliedPhases = structuredClone(this.phases);
    for (const room of this.rooms) room.applied = structuredClone(room.draft);
  }

  moveDeviceTo(device: Device, room: Room | null) {
    const before = this.roomOf(device);
    if (before === (room ?? undefined)) return;
    if (before) removeFrom<Device>(isLamp(device) ? before.lamps : before.sensors, device);
    else removeFrom(this.spare, device);
    if (!isLamp(device)) device.roomId = room?.id ?? null;
    if (!room) this.spare.push(device);
    else if (isLamp(device)) room.lamps.push(device);
    else room.sensors.push(device);
  }

  letWait(room: Room) {
    const devices = [...devicesOf(room), ...this.spare.filter(({ roomId }) => roomId === room.id)];
    removeFrom(this.rooms, room);
    if (!devices.some(isLamp)) {
      for (const sensor of [...room.sensors]) this.spare.push(Object.assign(sensor, { roomId: null }));
      return;
    }
    this.spare = this.spare.filter((device) => !devices.includes(device));
    this.waitingRooms.push({ ...pick(room, WAITING_ROOM_KEYS), devices });
  }

  bringBack(waiting: WaitingRoom) {
    removeFrom(this.waitingRooms, waiting);
    this.spare.push(...waiting.devices);
  }

  forgetLightsOfRemovedPhases() {
    for (const room of this.rooms)
      for (const phaseId of Object.keys(room.draft))
        if (this.phaseIndexOf(phaseId) < 0) delete room.draft[phaseId];
  }

  private giveLightToEveryPhase() {
    for (const room of this.rooms) {
      const [anyLight] = Object.values(room.applied);
      for (const { id } of this.phases) room.draft[id] ??= structuredClone(room.applied[id] ?? anyLight);
    }
    this.forgetLightsOfRemovedPhases();
  }

  remember(): Undo {
    const bringBackRooms = this.rooms.map((room) => {
      const bringBackRoom = rememberEach([room], () => ({
        ...floorOf(room),
        wantsDoor: room.wantsDoor,
        draft: room.draft,
      }));
      const bringBackLamps = rememberEach(room.lamps, placeOf);
      const bringBackSensors = rememberEach(room.sensors, placeOf);
      return () => {
        bringBackRoom();
        return Object.assign(room, { lamps: bringBackLamps(), sensors: bringBackSensors() });
      };
    });
    const bringBackDoors = rememberEach(this.doors, (door) => door);
    const bringBackSpare = rememberEach(this.spare, placeOf);
    const phases = structuredClone(this.phases);
    const { occupiedRoom } = this;
    const waitingRooms = [...this.waitingRooms];
    return () => {
      this.rooms = bringBackRooms.map((bringBack) => bringBack());
      this.doors = bringBackDoors();
      this.spare = bringBackSpare();
      this.phases = structuredClone(phases);
      this.waitingRooms = [...waitingRooms];
      this.occupiedRoom = occupiedRoom;
    };
  }

  toSaved(): SavedHome {
    return {
      ...(this.heating.size && { heating: Object.fromEntries(this.heating) }),
      phases: this.appliedPhases,
      rooms: this.rooms.map((room) => pick(room, SAVED_ROOM_KEYS)),
      occupiedRoomId: this.occupiedRoom.id,
      doors: this.doors,
      spare: this.spare,
      waitingRooms: this.waitingRooms,
    };
  }
}
