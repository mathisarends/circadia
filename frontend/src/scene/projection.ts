import { PerspectiveCamera, Raycaster, Vector2, Vector3 } from "three";
import type { ScreenPoint } from "../gestures/drag";
import type { Point } from "../home/types";

export interface Ray {
  origin: Vector3;
  direction: Vector3;
}

export interface CameraPose {
  azimuth: number;
  elevation: number;
  distance: number;
  x: number;
  y: number;
  z: number;
}

export class Projection {
  readonly camera = new PerspectiveCamera(30, 1, 0.1, 80);
  width = 0;
  height = 0;
  private readonly raycaster = new Raycaster();

  resize(width: number, height: number) {
    this.width = width;
    this.height = height;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
  }

  aim({ azimuth, elevation, distance, x, y, z }: CameraPose) {
    this.camera.position.set(
      x + distance * Math.cos(elevation) * Math.cos(azimuth),
      y + distance * Math.sin(elevation),
      z + distance * Math.cos(elevation) * Math.sin(azimuth),
    );
    this.camera.lookAt(x, y, z);
    this.camera.updateMatrixWorld();
  }

  project(x: number, y: number, z: number): ScreenPoint {
    const point = new Vector3(x, y, z).project(this.camera);
    return { x: (point.x * 0.5 + 0.5) * this.width, y: (-point.y * 0.5 + 0.5) * this.height };
  }

  rayThrough({ x, y }: ScreenPoint): Ray {
    const position = new Vector2((x / this.width) * 2 - 1, -(y / this.height) * 2 + 1);
    this.raycaster.setFromCamera(position, this.camera);
    const { origin, direction } = this.raycaster.ray;
    return { origin: origin.clone(), direction: direction.clone() };
  }

  pointAtHeight(point: ScreenPoint, height: number): Point {
    const { origin, direction } = this.rayThrough(point);
    const distance = (height - origin.y) / direction.y;
    return [origin.x + direction.x * distance, origin.z + direction.z * distance];
  }

  floorPointAt(point: ScreenPoint) {
    return this.pointAtHeight(point, 0);
  }
}
