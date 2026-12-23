import { Vector3 } from "three";
import { lowestBy } from "../core/collections";
import { prefersLessMotion } from "../core/dom";
import { clamp } from "../core/numbers";
import { Observable } from "../core/observable";
import { floorOf } from "../home/room-geometry";
import type { Floor, Room } from "../home/types";
import type { Studio } from "../studio/studio";
import { Projection, type CameraPose } from "./projection";

type ViewAngle = readonly [azimuth: number, elevation: number];

const HOME_ANGLES: ViewAngle[] = [
  [0.32, 0.9],
  [1.24, 0.86],
];
const ROOM_ANGLES: ViewAngle[] = [
  [0.3, 0.8],
  [1.24, 0.8],
];
const FRAMED_HEIGHT = 1.72;
const FLIGHT_SECONDS = 0.95;
const FIRST_FLIGHT_SECONDS = 2.4;
const LANDED_AT = 0.85;
const MOST_TURN = 0.8;
const SMALL_WIDTH = 620;
const CLEARLY_CLOSER = 0.86;

interface Flight {
  from: CameraPose;
  to: CameraPose;
  progress: number;
  seconds: number;
}

const cornersOf = (room: Floor) =>
  [room.x, room.x + room.width].flatMap((x) =>
    [room.z, room.z + room.depth].flatMap((z) => [0, FRAMED_HEIGHT].map((y) => new Vector3(x, y, z))),
  );

export class CameraRig extends Observable {
  readonly projection = new Projection();
  turnAngle = 0;
  private pose: CameraPose = { azimuth: 0, elevation: 0, distance: 0, x: 0, y: 0, z: 0 };
  private flight: Flight | null = null;
  private stripHeight = 0;
  private framedView = "";
  private framedRooms = "";

  constructor(private readonly studio: Studio) {
    super();
  }

  get hasLanded() {
    return this.projection.width > 0 && (!this.flight || this.flight.progress > LANDED_AT);
  }

  get distance() {
    return this.pose.distance;
  }

  get viewDirection() {
    const azimuth = this.pose.azimuth + this.turnAngle;
    return [Math.cos(azimuth), Math.sin(azimuth)] as const;
  }

  get freeHeight() {
    return this.projection.height - this.stripHeight;
  }

  resize(width: number, height: number, stripHeight: number) {
    const { projection } = this;
    const isFirst = !projection.width;
    if (width === projection.width && height === projection.height && stripHeight === this.stripHeight)
      return;
    this.stripHeight = stripHeight;
    projection.resize(width, height);
    this.turnAngle = 0;
    this.pose = this.bestPose();
    this.flight = null;
    this.rememberFrame();
    if (isFirst && !prefersLessMotion) this.flyInFromAfar();
    this.changed();
  }

  turn(angle: number) {
    this.turnAngle = clamp(angle, -MOST_TURN, MOST_TURN);
    this.changed();
  }

  stop() {
    this.flight = null;
  }

  advance(seconds: number) {
    this.followStudio();
    this.advanceFlight(seconds);
    this.projection.aim({ ...this.pose, azimuth: this.pose.azimuth + this.turnAngle });
    this.notifyOnceChanged();
  }

  private followStudio() {
    const { view, home, drag } = this.studio;
    if (this.framedView !== this.currentView) {
      this.turnAngle = 0;
      this.flyTo(this.bestPose());
      this.rememberFrame();
    } else if (view.level === "home" && !drag && this.framedRooms !== this.currentRooms) {
      this.pose.azimuth += this.turnAngle;
      this.turnAngle = 0;
      this.flyTo(this.poseShowing(home.rooms, [this.pose.azimuth, clamp(this.pose.elevation, 0.7, 1.1)]));
      this.rememberFrame();
    }
  }

  private get currentView() {
    const { level, room } = this.studio.view;
    return level === "home" ? level : room.id;
  }

  private get currentRooms() {
    return JSON.stringify(this.studio.home.rooms.map(floorOf));
  }

  private rememberFrame() {
    this.framedView = this.currentView;
    this.framedRooms = this.currentRooms;
  }

  private advanceFlight(seconds: number) {
    const { flight } = this;
    if (!flight) return;
    flight.progress = Math.min(1, flight.progress + seconds / flight.seconds);
    const { progress, from, to } = flight;
    const eased = progress < 0.5 ? 4 * progress ** 3 : 1 - (-2 * progress + 2) ** 3 / 2;
    for (const key of Object.keys(to) as (keyof CameraPose)[])
      this.pose[key] = from[key] + (to[key] - from[key]) * eased;
    if (progress === 1) this.flight = null;
    this.changed();
  }

  private flyTo(pose: CameraPose, seconds = FLIGHT_SECONDS) {
    if (prefersLessMotion) this.pose = pose;
    else this.flight = { from: { ...this.pose }, to: pose, progress: 0, seconds };
    this.changed();
  }

  private flyInFromAfar() {
    const goal = { ...this.pose };
    this.pose.azimuth -= 0.85;
    this.pose.elevation += 0.25;
    this.pose.distance *= 1.5;
    this.flyTo(goal, FIRST_FLIGHT_SECONDS);
  }

  private bestPose() {
    const { view, home, isAtHome } = this.studio;
    const angles = isAtHome ? HOME_ANGLES : [view.room.viewAngle, ...ROOM_ANGLES];
    const [preferred, ...others] = angles.map((angle) =>
      this.poseShowing(isAtHome ? home.rooms : [view.room], angle),
    );
    const closest = lowestBy(others, ({ distance }) => distance)!;
    return closest.distance < preferred.distance * CLEARLY_CLOSER ? closest : preferred;
  }

  private freeFrame() {
    const { width, height } = this.projection;
    const { isAtHome } = this.studio;
    const isSmall = width < SMALL_WIDTH;
    const above = isAtHome ? (isSmall ? 84 : 58) : 86;
    const below = this.stripHeight + (isAtHome ? 46 : 4);
    return { top: 1 - (2 * above) / height, bottom: 1 - (2 * below) / height, side: isSmall ? 0.95 : 0.88 };
  }

  private poseShowing(rooms: readonly Room[], [azimuth, elevation]: ViewAngle): CameraPose {
    const { projection } = this;
    const { camera } = projection;
    const { top, bottom, side } = this.freeFrame();
    const corners = rooms.flatMap(cornersOf);
    const right = new Vector3();
    const up = new Vector3();
    const pose: CameraPose = { azimuth, elevation, distance: 20, x: 2, y: 0.4, z: 4.3 };
    for (let round = 0; round < 16; round++) {
      projection.aim(pose);
      const seen = corners.map((corner) => corner.clone().project(camera));
      const xs = seen.map((point) => point.x);
      const ys = seen.map((point) => point.y);
      const [leftmost, rightmost] = [Math.min(...xs), Math.max(...xs)];
      const [lowest, highest] = [Math.min(...ys), Math.max(...ys)];
      const reach = Math.tan((camera.fov * Math.PI) / 360) * pose.distance;
      const moveRight = ((leftmost + rightmost) / 2) * reach * camera.aspect;
      const moveUp = ((lowest + highest) / 2 - (top - bottom) / 2) * reach;
      right.setFromMatrixColumn(camera.matrixWorld, 0);
      up.setFromMatrixColumn(camera.matrixWorld, 1);
      pose.x += right.x * moveRight + up.x * moveUp;
      pose.y += up.y * moveUp;
      pose.z += right.z * moveRight + up.z * moveUp;
      const zoom = Math.max((rightmost - leftmost) / (2 * side), (highest - lowest) / (top + bottom));
      pose.distance = clamp(pose.distance * zoom, 2, 80);
    }
    return pose;
  }
}
