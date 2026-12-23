import {
  AdditiveBlending,
  CylinderGeometry,
  DoubleSide,
  Group,
  Mesh,
  MeshBasicMaterial,
  PointLight,
  SphereGeometry,
  Sprite,
  SpriteMaterial,
  type Scene,
} from "three";
import { prefersLessMotion } from "../core/dom";
import { LAMP_HEIGHTS } from "../home/measures";
import type { Lamp, LampKind, Light, Room } from "../home/types";
import type { SwitchedLight } from "../studio/lights";
import { disposeObject, flat, lampThreeColor, matte, WHITE, type Look } from "./look";
import type { RoomModel } from "./room-model";

const SETTLED = 0.01;
const BLINK_LASTS_MS = 1700;
const STAND_COLOR = "#8a8078";

interface LampLook {
  lightOffset: number;
  maxIntensity: number;
  glowSize: number;
  shade: [top: number, bottom: number, height: number] | null;
}

const LAMP_LOOKS: Record<LampKind, LampLook> = {
  ceiling: { lightOffset: -0.1, maxIntensity: 13, glowSize: 1.5, shade: null },
  floor: { lightOffset: 0.1, maxIntensity: 5, glowSize: 1.3, shade: [0.1, 0.17, 0.24] },
  table: { lightOffset: 0.1, maxIntensity: 3.4, glowSize: 1.1, shade: [0.08, 0.14, 0.2] },
};

export const lampStrength = (brightness: number) =>
  brightness <= 0 ? 0 : 0.03 + 0.97 * Math.pow(brightness / 100, 1.05);

function createShade({ shade }: LampLook) {
  const geometry = shade ? new CylinderGeometry(...shade, 28, 1, true) : new SphereGeometry(0.13, 24, 16);
  return new Mesh(geometry, flat({ color: "#555", side: DoubleSide }));
}

function createHolder(kind: LampKind) {
  if (kind === "ceiling") {
    const cable = new Mesh(
      new CylinderGeometry(0.008, 0.008, 0.5),
      new MeshBasicMaterial({ color: "#6b7090" }),
    );
    cable.position.y = LAMP_HEIGHTS.ceiling + 0.38;
    return [cable];
  }
  const height = LAMP_HEIGHTS[kind];
  const stem = new Mesh(new CylinderGeometry(0.014, 0.014, height, 10), matte(STAND_COLOR, 0.5));
  const foot = new Mesh(new CylinderGeometry(0.13, 0.14, 0.025, 28), matte(STAND_COLOR, 0.5));
  stem.position.y = height / 2;
  foot.position.y = 0.03;
  stem.castShadow = foot.castShadow = true;
  return [stem, foot];
}

export interface LampFade {
  target: SwitchedLight;
  share: number;
  fadesOutSlowly: boolean;
  seconds: number;
}

export interface LampPaint {
  daylight: number;
  sunken: number;
  isLifted: boolean;
  blinkingFor: number;
}

export class LampModel {
  readonly light = new PointLight(0xffffff, 0, 0, 2);
  shown: Light = { brightness: 0, warmth: 70 };
  private readonly kind: LampKind;
  private readonly body = new Group();
  private readonly shade: ReturnType<typeof createShade>;
  private readonly glow: Sprite;
  private lifted = 0;
  private x = NaN;
  private z = NaN;

  constructor(
    readonly lamp: Lamp,
    readonly room: Room,
    private readonly roomModel: RoomModel,
    private readonly overlay: Scene,
    look: Look,
  ) {
    this.kind = lamp.kind;
    this.shade = createShade(LAMP_LOOKS[lamp.kind]);
    this.glow = new Sprite(
      new SpriteMaterial({
        map: look.glow,
        blending: AdditiveBlending,
        depthWrite: false,
        transparent: true,
        opacity: 0,
        toneMapped: false,
      }),
    );
    this.body.add(this.shade, ...createHolder(lamp.kind));
    roomModel.scene.add(this.light);
    roomModel.contents.add(this.body);
    overlay.add(this.glow);
  }

  isStillRight(room: Room) {
    return this.room === room && this.kind === this.lamp.kind;
  }

  enableShadows() {
    const { shadow } = this.light;
    this.light.castShadow = true;
    shadow.mapSize.set(1024, 1024);
    shadow.camera.near = 0.15;
    shadow.camera.far = 9;
    shadow.bias = -0.003;
    shadow.radius = 5;
    shadow.autoUpdate = false;
    shadow.needsUpdate = true;
  }

  seat() {
    const { lamp, kind } = this;
    if (lamp.x === this.x && lamp.z === this.z) return false;
    this.x = lamp.x;
    this.z = lamp.z;
    const height = LAMP_HEIGHTS[kind];
    this.body.position.set(lamp.x, 0, lamp.z);
    this.shade.position.y = height;
    this.light.position.set(lamp.x, height + LAMP_LOOKS[kind].lightOffset, lamp.z);
    this.glow.position.set(lamp.x, height, lamp.z);
    return true;
  }

  fade({ target, share, fadesOutSlowly, seconds }: LampFade) {
    const { shown } = this;
    const before = shown.brightness + shown.warmth;
    const goal = target.isOn ? target.brightness : 0;
    if (fadesOutSlowly && goal === 0 && shown.brightness > 0)
      shown.brightness = Math.max(0, shown.brightness - Math.max(shown.brightness, 12) * seconds * 1.4);
    else shown.brightness += (goal - shown.brightness) * share;
    if (goal > 0) shown.warmth += (target.warmth - shown.warmth) * (prefersLessMotion ? 1 : 0.3);
    if (Math.abs(goal - shown.brightness) < 0.05) shown.brightness = goal;
    return Math.abs(before - shown.brightness - shown.warmth) > SETTLED;
  }

  paint({ daylight, sunken, isLifted, blinkingFor }: LampPaint) {
    const { shown, light, shade, glow } = this;
    const { maxIntensity, glowSize } = LAMP_LOOKS[this.kind];
    const color = lampThreeColor(shown.warmth);
    const blink = blinkingFor / BLINK_LASTS_MS;
    const strength =
      blink < 1 ? 0.04 + 0.96 * Math.abs(Math.cos(blink * 3 * Math.PI)) : lampStrength(shown.brightness);
    const liftGoal = isLifted ? 1 : 0;
    const isLifting = Math.abs(liftGoal - this.lifted) > SETTLED;
    if (isLifting) this.lifted += (liftGoal - this.lifted) * (prefersLessMotion ? 1 : 0.25);

    light.color.copy(color).lerp(WHITE, 0.2);
    light.intensity = maxIntensity * strength * (1 - 0.96 * sunken);
    shade.scale.setScalar(1 + 0.22 * this.lifted);
    if (strength > 0)
      shade.material.color
        .copy(color)
        .lerp(WHITE, 0.45)
        .multiplyScalar(0.62 + 0.38 * Math.sqrt(strength));
    else shade.material.color.setScalar(0.12 + 0.4 * daylight);
    glow.scale.setScalar(glowSize * (0.6 + 0.6 * Math.sqrt(strength)) * (1 + 0.3 * this.lifted));
    glow.material.color.copy(color);
    glow.material.opacity = Math.pow(strength, 0.45) * 0.62 * (1 - sunken);
    return isLifting || blink < 1;
  }

  dispose() {
    this.roomModel.scene.remove(this.light);
    this.roomModel.contents.remove(this.body);
    this.overlay.remove(this.glow);
    this.light.dispose();
    this.glow.material.dispose();
    disposeObject(this.body);
  }
}
