import {
  CircleGeometry,
  CylinderGeometry,
  Group,
  Mesh,
  MeshBasicMaterial,
  SphereGeometry,
  type BufferGeometry,
  type Material,
} from "three";
import type { Person } from "../studio/person";
import { matte } from "./look";

function createPart(geometry: BufferGeometry, material: Material, x: number, y: number, z: number) {
  const part = new Mesh(geometry, material);
  part.position.set(x, y, z);
  return part;
}

function createShadow() {
  const material = new MeshBasicMaterial({ color: 0, transparent: true, opacity: 0.32, depthWrite: false });
  const shadow = createPart(new CircleGeometry(0.27, 24), material, 0, 0.03, 0);
  shadow.rotation.x = -Math.PI / 2;
  return shadow;
}

export class PersonModel {
  readonly figure = new Group();
  private readonly legs: Group[];

  constructor(
    readonly person: Person,
    coatColor: string,
  ) {
    const coat = matte(coatColor);
    const trousers = matte("#2c3040");
    const hair = new SphereGeometry(0.125, 20, 16, 0, Math.PI * 2, 0, Math.PI * 0.55);
    this.legs = [-1, 1].map((side) => {
      const hip = new Group();
      hip.position.set(side * 0.075, 0.74, 0);
      hip.add(createPart(new CylinderGeometry(0.055, 0.05, 0.74, 12), trousers, 0, -0.37, 0));
      return hip;
    });
    this.figure.add(
      ...this.legs,
      createPart(new CylinderGeometry(0.13, 0.21, 0.7, 20), coat, 0, 1.02, 0),
      createPart(new SphereGeometry(0.13, 20, 12), coat, 0, 1.37, 0),
      createPart(new SphereGeometry(0.115, 20, 16), matte("#d3a07a"), 0, 1.58, 0),
      createPart(hair, matte("#3b2a22"), 0, 1.6, -0.02),
      createShadow(),
    );
  }

  pose() {
    const { x, z, angle, walked, isWalking } = this.person;
    const swing = isWalking ? Math.sin(walked * 6.2) * 0.5 : 0;
    this.figure.position.set(x, 0, z);
    this.figure.rotation.y = angle;
    this.legs[0].rotation.x = swing;
    this.legs[1].rotation.x = -swing;
  }
}
