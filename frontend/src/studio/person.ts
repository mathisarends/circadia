import { contains, keepInside } from "../home/room-geometry";
import type { Home } from "../home/home";
import type { Point, Room } from "../home/types";

const SPEED = 0.72;
const TURNS_PER_STEP = 0.2;
const WALL_GAP = 0.3;

export class Person {
  x = 0;
  z = 0;
  angle = 0.9;
  walked = 0;
  isVisible = true;
  private path: Point[] = [];
  private placeInRoom: Point = [0.7, 0.45];

  constructor(public room: Room) {}

  get isWalking() {
    return this.path.length > 0;
  }

  appearAt(room: Room, [x, z]: Point, goal: Point | null) {
    Object.assign(this, { room, x, z, isVisible: true, path: goal ? [goal] : [] });
    if (goal) this.angle = Math.atan2(goal[0] - x, goal[1] - z);
    else this.rememberPlace();
  }

  stayInRoom(home: Home) {
    if (!home.rooms.includes(this.room)) this.room = home.occupiedRoom;
    if (this.isWalking) return;
    const { room } = this;
    const [shareX, shareZ] = this.placeInRoom;
    [this.x, this.z] = keepInside(room, room.x + room.width * shareX, room.z + room.depth * shareZ, WALL_GAP);
  }

  walk(home: Home, seconds: number) {
    const [goal] = this.path;
    const dx = goal[0] - this.x;
    const dz = goal[1] - this.z;
    const distance = Math.hypot(dx, dz);
    const step = SPEED * seconds;
    if (distance <= step) {
      [this.x, this.z] = goal;
      this.path.shift();
    } else {
      this.x += (dx / distance) * step;
      this.z += (dz / distance) * step;
      this.turnTowards(Math.atan2(dx, dz));
    }
    this.walked += step;
    this.room = home.rooms.find((room) => contains(room, this.x, this.z)) ?? home.hall;
    if (!this.isWalking) this.rememberPlace();
  }

  private turnTowards(angle: number) {
    const turn = angle - this.angle;
    this.angle += Math.atan2(Math.sin(turn), Math.cos(turn)) * TURNS_PER_STEP;
  }

  private rememberPlace() {
    const { room } = this;
    this.placeInRoom = [(this.x - room.x) / room.width, (this.z - room.z) / room.depth];
  }
}
