import { clockNow } from "../core/clock";
import { entranceOf, wayInside } from "../home/doors";
import { mainRectangleOf } from "../home/room-geometry";
import { sensorSees } from "../home/sensor-view";
import type { Room, Sensor, SensorPlace, Visit } from "../home/types";
import { distanceToWall } from "../home/wall-sides";
import { Person } from "./person";
import type { Studio } from "./studio";

export const PULSE_LASTS_MS = 1500;
const PULSE_DELAYS_MS = [0, 280];
const VISITOR_WALKS = 2.6;
const VISIT_IS_OVER_MS = 3800;
const MOTION_COUNTS_AFTER_MS = 200;
const EXPECTED_DELAY_MS = 500;
const REPAIR_IS_SHOWN_MS = 4500;
const LIGHT_NEVER_CAME = 99;

export type DoorSensorState = "ok" | "dead" | "waiting" | "fixed";

export interface Pulse {
  place: SensorPlace;
  startsAt: number;
}

interface Arrival {
  startedAt: number;
  visit: Visit;
  isSeen: boolean;
}

export class Simulation {
  doorSensorState: DoorSensorState = "ok";
  pulses: Pulse[] = [];
  readonly resident: Person;
  readonly visitor: Person;
  private arrival: Arrival | null = null;
  private advancedAt = performance.now();

  constructor(private readonly studio: Studio) {
    this.resident = new Person(studio.home.occupiedRoom);
    this.visitor = new Person(studio.home.hall);
    this.visitor.isVisible = false;
  }

  get isDoorSensorDown() {
    return this.doorSensorState === "dead" || this.doorSensorState === "waiting";
  }

  lateVisitsIn(room: Room) {
    return room.visits.filter((visit) => visit.time <= clockNow() && visit.secondsLate >= 1);
  }

  lateText({ secondsLate }: Visit) {
    return secondsLate > 60 ? "Licht blieb aus" : `Licht kam ${secondsLate} s zu spät`;
  }

  visit() {
    const { home, view, player, live, navigation, isAtHome } = this.studio;
    const { hall } = home;
    player.returnToNow();
    live.show(null);
    if (!isAtHome && view.room !== hall) navigation.showHome();
    if (this.doorSensorState === "dead") hall.isLit = false;
    const visit: Visit = { time: clockNow(), secondsLate: 0 };
    hall.visits.push(visit);
    this.arrival = { startedAt: performance.now(), visit, isSeen: false };
    this.sendVisitor(hall);
  }

  breakDoorSensor() {
    if (this.doorSensorState === "ok") this.doorSensorState = "dead";
    this.studio.changed();
  }

  changeBattery() {
    this.doorSensorState = "waiting";
    this.studio.changed();
  }

  skipHoldTime() {
    const { hall } = this.studio.home;
    this.studio.player.returnToNow();
    hall.lastMotionAt = performance.now() - hall.holdSeconds * 1000;
  }

  pulse({ x, y, z, nx, nz }: Sensor) {
    const now = performance.now();
    for (const delay of PULSE_DELAYS_MS)
      this.pulses.push({ place: { x, y, z, nx, nz }, startsAt: now + delay });
  }

  advance(now: number) {
    const seconds = Math.min(0.05, (now - this.advancedAt) / 1000);
    this.advancedAt = now;
    this.movePeople(seconds);
    this.advanceVisit(now);
    this.switchOffEmptyRooms(now);
    this.pulses = this.pulses.filter(({ startsAt }) => now - startsAt < PULSE_LASTS_MS);
  }

  private movePeople(seconds: number) {
    const { home } = this.studio;
    const { visitor, resident } = this;
    if (visitor.isWalking) {
      visitor.walk(home, seconds);
      this.studio.changed();
    }
    for (const person of [resident, visitor]) person.stayInRoom(home);
    if (visitor.isVisible && !this.arrival && !home.hall.isLit) {
      visitor.isVisible = false;
      this.studio.changed();
    }
  }

  private sendVisitor(hall: Room) {
    const { home } = this.studio;
    const door = entranceOf(home);
    if (!door) {
      const area = mainRectangleOf(hall);
      this.visitor.appearAt(hall, [area.x + area.width * 0.7, area.z + area.depth * 0.45], null);
      return;
    }
    const [dx, dz] = wayInside(home.rooms, door);
    const inside = distanceToWall(hall, door.x + dx * 0.1, door.z + dz * 0.1, dx, dz) - 0.25;
    const reach = Math.min(VISITOR_WALKS, inside);
    this.visitor.appearAt(
      hall,
      [door.x + dx * 0.05, door.z + dz * 0.05],
      [door.x + dx * reach, door.z + dz * reach],
    );
  }

  private advanceVisit(now: number) {
    const { arrival } = this;
    if (!arrival) return;
    const age = now - arrival.startedAt;
    const sensor = !arrival.isSeen && age > MOTION_COUNTS_AFTER_MS && this.sensorThatSeesVisitor();
    if (sensor) this.noticeVisitor(arrival, sensor, now);
    if (age <= VISIT_IS_OVER_MS) return;
    if (!arrival.isSeen) arrival.visit.secondsLate = LIGHT_NEVER_CAME;
    this.arrival = null;
    this.studio.changed();
  }

  private sensorThatSeesVisitor() {
    const { hall } = this.studio.home;
    const { x, z, room } = this.visitor;
    if (room !== hall) return undefined;
    return hall.sensors.find(
      (sensor) => !(sensor.atDoor && this.doorSensorState === "dead") && sensorSees(hall, sensor, x, z),
    );
  }

  private noticeVisitor(arrival: Arrival, sensor: Sensor, now: number) {
    arrival.isSeen = true;
    arrival.visit.secondsLate = Math.round(Math.max(0, now - arrival.startedAt - EXPECTED_DELAY_MS) / 1000);
    Object.assign(this.studio.home.hall, { isLit: true, lastMotionAt: now });
    this.pulse(sensor);
    this.studio.changed();
    if (sensor.atDoor && this.doorSensorState === "waiting") this.showRepair(sensor);
  }

  private showRepair(sensor: Sensor) {
    this.doorSensorState = "fixed";
    sensor.battery = 100;
    setTimeout(() => {
      if (this.doorSensorState === "fixed") this.doorSensorState = "ok";
      this.studio.changed();
    }, REPAIR_IS_SHOWN_MS);
  }

  private switchOffEmptyRooms(now: number) {
    const { home } = this.studio;
    for (const room of home.rooms)
      if (room.isLit && room !== home.occupiedRoom && now - room.lastMotionAt >= room.holdSeconds * 1000) {
        room.isLit = false;
        this.studio.changed();
      }
  }
}
