import {
  BoxGeometry,
  BufferGeometry,
  DoubleSide,
  Float32BufferAttribute,
  Group,
  LineBasicMaterial,
  LineSegments,
  Mesh,
  MeshBasicMaterial,
  SphereGeometry,
  type Scene,
} from "three";
import { WALL_HEIGHT, WALL_THICKNESS } from "../home/measures";
import { floorOf } from "../home/room-geometry";
import {
  facingAngle,
  lensOf,
  seenFloorStrips,
  SENSOR_REACH,
  SENSOR_TILT,
  type SpacePoint,
} from "../home/sensor-view";
import type { Room, Sensor } from "../home/types";
import { SENSOR_WALL_GAP, wallBehindSensor } from "../home/wall-sides";
import { disposeObject, flat, matte } from "./look";
import type { RoomModel } from "./room-model";

export const FIELD_COLOR = "#7dffc0";
const EYE_COLOR = "#6bd39c";
const BROKEN_EYE_COLOR = "#ff8a3c";
const FIELD_HEIGHT = 0.035;

function createEye() {
  const eye = new Mesh(new SphereGeometry(0.03, 12, 10), new MeshBasicMaterial({ color: EYE_COLOR }));
  eye.position.z = 0.05;
  return eye;
}

function createWallPieceBehind() {
  const geometry = new BoxGeometry(0.3, 1, WALL_THICKNESS);
  geometry.translate(0, 0.5, 0);
  return new Mesh(geometry, flat({ color: "#aab2d0", transparent: true, opacity: 0.3, depthWrite: false }));
}

const GLASS = {
  color: FIELD_COLOR,
  vertexColors: true,
  transparent: true,
  depthWrite: false,
  toneMapped: false,
};

class VertexCollector {
  private readonly positions: number[] = [];
  private readonly colors: number[] = [];

  add(points: SpacePoint[], alphas: number[]) {
    points.forEach((point, index) => {
      this.positions.push(...point);
      this.colors.push(1, 1, 1, alphas[index]);
    });
  }

  applyTo(mesh: { geometry: BufferGeometry }) {
    mesh.geometry.dispose();
    mesh.geometry = new BufferGeometry();
    mesh.geometry.setAttribute("position", new Float32BufferAttribute(this.positions, 3));
    mesh.geometry.setAttribute("color", new Float32BufferAttribute(this.colors, 4));
  }
}

export class SensorModel {
  readonly field = new Mesh(new BufferGeometry(), new MeshBasicMaterial({ ...GLASS, side: DoubleSide }));
  readonly wallPiece = createWallPieceBehind();
  private readonly fieldEdge = new LineSegments(new BufferGeometry(), new LineBasicMaterial(GLASS));
  private readonly body = new Group();
  private readonly eye = createEye();
  private signature = "";

  constructor(
    readonly sensor: Sensor,
    readonly room: Room,
    private readonly roomModel: RoomModel,
    private readonly overlay: Scene,
  ) {
    this.body.rotation.order = "YXZ";
    this.body.add(new Mesh(new BoxGeometry(0.1, 0.14, 0.1), matte("#ffffff", 0.4)), this.eye);
    this.field.frustumCulled = this.fieldEdge.frustumCulled = false;
    this.field.visible = this.fieldEdge.visible = this.wallPiece.visible = false;
    roomModel.contents.add(this.body);
    overlay.add(this.wallPiece, this.field, this.fieldEdge);
  }

  seat() {
    const { sensor, room, body, wallPiece } = this;
    const { x, y, z, nx, nz } = sensor;
    const signature = JSON.stringify([x, y, z, nx, nz, floorOf(room)]);
    if (this.signature === signature) return;
    this.signature = signature;
    const behind = SENSOR_WALL_GAP + WALL_THICKNESS / 2;
    body.position.set(x, y, z);
    body.rotation.set(SENSOR_TILT, facingAngle(sensor), 0);
    wallPiece.position.set(x - nx * behind, 0, z - nz * behind);
    wallPiece.rotation.y = facingAngle(sensor);
    this.drawField();
  }

  showField(isShown: boolean) {
    this.field.visible = this.fieldEdge.visible = isShown;
  }

  paint(isBroken: boolean) {
    this.eye.material.color.set(isBroken ? BROKEN_EYE_COLOR : EYE_COLOR);
    const { sensor, room, wallPiece } = this;
    const { walls, sunken } = this.roomModel;
    const wallTop = walls.heightOf(wallBehindSensor(room, sensor).index);
    const pieceTop = Math.min(WALL_HEIGHT, sensor.y + 0.14);
    wallPiece.visible = sunken < 0.3 && pieceTop - wallTop > 0.02;
    if (!wallPiece.visible) return;
    wallPiece.position.y = wallTop;
    wallPiece.scale.y = pieceTop - wallTop;
  }

  dispose() {
    this.roomModel.contents.remove(this.body);
    this.overlay.remove(this.field, this.fieldEdge, this.wallPiece);
    for (const part of [this.body, this.field, this.fieldEdge, this.wallPiece]) disposeObject(part);
  }

  private drawField() {
    const lens = lensOf(this.sensor);
    const strips = seenFloorStrips(this.room, this.sensor, FIELD_HEIGHT);
    const surface = new VertexCollector();
    const edges = new VertexCollector();
    const alphaAt = ([x, , z]: SpacePoint) =>
      0.3 - 0.2 * Math.min(1, Math.hypot(x - lens[0], z - lens[2]) / SENSOR_REACH);

    strips.forEach((strip, index) => {
      if (!strip) return;
      const { near, far } = strip;
      const next = strips[index + 1];
      const isOuterRay = !next || !strips[index - 1];
      if (isOuterRay) {
        surface.add([lens, near, far], [0.34, 0.05, 0.05]);
        edges.add([lens, near, lens, far, near, far], [1, 0.45, 1, 0.45, 0.45, 0.45]);
      }
      if (!next) return;
      const floorPart = [near, far, next.near, far, next.far, next.near];
      surface.add(floorPart, floorPart.map(alphaAt));
      surface.add([lens, near, next.near, lens, far, next.far], [0.34, 0.03, 0.03, 0.34, 0.03, 0.03]);
      edges.add([near, next.near, far, next.far], [0.45, 0.45, 0.45, 0.45]);
    });
    surface.applyTo(this.field);
    edges.applyTo(this.fieldEdge);
  }
}
