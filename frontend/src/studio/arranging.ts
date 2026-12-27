import { RoomId } from "../api/generated/src";
import { freeId, pick, removeFrom } from "../core/collections";
import { nearestFreePlace } from "../home/docking";
import {
  doorSpots,
  doorsOf,
  giveMissingDoors,
  mostUsefulDoor,
  nearestDoorPlace,
  roomsBeside,
} from "../home/doors";
import { createRoom } from "../home/home";
import { mainRectangleOf, middleOf } from "../home/room-geometry";
import {
  isLamp,
  type Device,
  type Door,
  type DoorPlace,
  type Lamp,
  type LampKind,
  type LightByPhase,
  type Phase,
  type Point,
  type Room,
  type WaitingRoom,
} from "../home/types";
import { freeSensorPlace, keepSensorsOnWalls } from "../home/wall-sides";
import { averageLight, lightIn, shifted } from "../light/course";
import type { Studio } from "./studio";

const LAMP_KINDS: LampKind[] = ["ceiling", "table", "floor"];

export class Arranging {
  private copiedRoom: Room | null = null;

  constructor(private readonly studio: Studio) {}

  newRoom(model: Room | null = null): Room {
    const { home } = this.studio;
    const name = this.freeRoomName(model ? model.name.replace(/ \d+$/, "") : "Raum");
    const room = createRoom({
      type: "wohnen",
      width: 3,
      depth: 3,
      shape: null,
      viewAngle: [0.5, 0.74],
      holdSeconds: 300,
      ...(model && structuredClone(pick(model, ["type", "viewAngle", "width", "depth", "shape"]))),
      id: RoomId.parse(freeId(name, [...home.rooms, ...home.waitingRooms])),
      name,
      x: 0,
      z: 0,
      lamps: [],
      sensors: [],
      applied: this.lightsForNewRoom(home.appliedPhases, model, "applied"),
      wantsDoor: true,
    });
    room.draft = this.lightsForNewRoom(home.phases, model, "draft");
    return room;
  }

  roomFrom({ id, name, holdSeconds, applied, hueScenes, canAdapt }: WaitingRoom): Room {
    const room = Object.assign(this.newRoom(), {
      id,
      name,
      holdSeconds,
      hueScenes,
      canAdapt,
      applied: structuredClone(applied),
    });
    Object.assign(room.draft, structuredClone(applied));
    return room;
  }

  addWaitingRoom(waiting: WaitingRoom) {
    const { home } = this.studio;
    this.addRoomNear(this.roomFrom(waiting), null, home.rightmostRoom, () => home.bringBack(waiting));
  }

  addEmptyRoom(floorPoint: Point | null = null) {
    const room = this.newRoom();
    this.addRoomNear(room, floorPoint, this.studio.home.rightmostRoom);
    this.studio.navigation.startRenaming(room);
  }

  copyRoom(room: Room) {
    this.copiedRoom = room;
    this.studio.navigation.flashRoom(room);
  }

  pasteRoom(floorPoint: Point | null) {
    const { home } = this.studio;
    if (!this.copiedRoom) return;
    const neighbour = home.rooms.includes(this.copiedRoom) ? this.copiedRoom : home.rightmostRoom;
    this.addRoomNear(this.newRoom(this.copiedRoom), floorPoint, neighbour);
  }

  removeRoom(room: Room) {
    const { home, isAtHome, navigation } = this.studio;
    if (home.rooms.length < 2 || !home.rooms.includes(room)) return;
    const undo = home.remember();
    if (isAtHome) navigation.stopRenaming();
    else navigation.showHome();
    this.dropRoom(room);
    this.studio.addUndoStep(undo);
    this.studio.save();
  }

  dropRoom(room: Room) {
    const { home, view } = this.studio;
    for (const door of doorsOf(home, room)) {
      for (const neighbour of roomsBeside(home.rooms, door)) neighbour.wantsDoor = true;
      removeFrom(home.doors, door);
    }
    home.letWait(room);
    if (home.occupiedRoom === room) home.occupiedRoom = home.hall;
    if (view.room === room) view.room = home.rooms[0];
  }

  renameRoom(room: Room, name: string) {
    room.name = name;
    this.studio.save();
  }

  reachableDoorSpots(takenBy: readonly DoorPlace[] = this.studio.home.doors) {
    const { home, view, isAtHome } = this.studio;
    return doorSpots(home, takenBy).filter((spot) => isAtHome || spot.rooms.includes(view.room));
  }

  newDoorAt([x, z]: Point, { snaps = false } = {}): Door | null {
    const place = nearestDoorPlace(this.reachableDoorSpots(), { x, z }, { snaps });
    return place && { id: freeId("tuer", this.studio.home.doors), ...place };
  }

  addDoor(floorPoint: Point | null = null) {
    const { home, view, isAtHome } = this.studio;
    const door = floorPoint
      ? this.newDoorAt(floorPoint, { snaps: true })
      : mostUsefulDoor(home, isAtHome ? null : view.room);
    if (!door) return;
    this.studio.addUndoStep(home.remember());
    home.doors.push(door);
    keepSensorsOnWalls(home);
    view.focusedDoor = door;
    this.studio.save();
  }

  removeDoor(door: Door) {
    const { home, navigation, view } = this.studio;
    this.studio.addUndoStep(home.remember());
    removeFrom(home.doors, door);
    if (view.focusedDoor === door) view.focusedDoor = null;
    navigation.highlight(null);
    this.studio.save();
  }

  placeSpareDevice(device: Device) {
    const { home, view, isAtHome } = this.studio;
    const ownRoom = isLamp(device) && home.rooms.find(({ id }) => id === device.roomId);
    const room = ownRoom || (isAtHome ? home.occupiedRoom : view.room);
    if (isLamp(device)) [device.x, device.z] = middleOf(mainRectangleOf(room));
    else Object.assign(device, freeSensorPlace(home.doors, room));
    home.moveDeviceTo(device, room);
    this.studio.changed();
  }

  addSpareDevice(device: Device) {
    this.studio.addUndoStep(this.studio.home.remember());
    this.placeSpareDevice(device);
    this.studio.blink(device);
    this.studio.save();
  }

  stowDevice(device: Device) {
    const { home, view } = this.studio;
    home.moveDeviceTo(device, null);
    if (view.lamp === device) view.lamp = null;
    if (view.hoveredLamp === device) view.hoveredLamp = null;
    if (view.hoveredSensor === device) view.hoveredSensor = null;
  }

  removeDevice(device: Device) {
    this.studio.addUndoStep(this.studio.home.remember());
    this.stowDevice(device);
    this.studio.save();
  }

  changeLampKind(lamp: Lamp) {
    this.studio.addUndoStep(this.studio.home.remember());
    lamp.kind = LAMP_KINDS[(LAMP_KINDS.indexOf(lamp.kind) + 1) % LAMP_KINDS.length];
    this.studio.save();
  }

  private addRoomNear(room: Room, floorPoint: Point | null, neighbour: Room, arrive = () => {}) {
    const { home, isAtHome, navigation } = this.studio;
    if (!isAtHome) navigation.showHome();
    const [x, z] = floorPoint
      ? [floorPoint[0] - room.width / 2, floorPoint[1] - room.depth / 2]
      : [neighbour.x + neighbour.width, neighbour.z];
    this.studio.addUndoStep(home.remember());
    Object.assign(room, nearestFreePlace(home.rooms, room, x, z, { mustTouch: true }));
    home.rooms.push(room);
    arrive();
    giveMissingDoors(home);
    keepSensorsOnWalls(home);
    this.studio.save();
  }

  private freeRoomName(base: string) {
    const isTaken = (name: string) => this.studio.home.rooms.some((room) => room.name === name);
    let name = base;
    for (let number = 2; isTaken(name); number++) name = `${base} ${number}`;
    return name;
  }

  private lightsForNewRoom(
    phases: readonly Phase[],
    model: Room | null,
    version: "applied" | "draft",
  ): LightByPhase {
    const models = model ? [model] : this.studio.home.roomsWithLamps;
    return Object.fromEntries(
      phases.map(({ id }) => {
        const light = averageLight(models.map((room) => lightIn(room[version][id], room)));
        return [id, shifted(light, 0, 0)];
      }),
    );
  }
}
