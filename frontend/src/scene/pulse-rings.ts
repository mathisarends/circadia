import { Sprite, SpriteMaterial, type Scene, type Texture } from "three";
import { PULSE_LASTS_MS, type Pulse } from "../studio/simulation";
import { FIELD_COLOR } from "./sensor-model";

export class PulseRings {
  private readonly sprites = new Map<Pulse, Sprite>();

  constructor(
    private readonly overlay: Scene,
    private readonly texture: Texture,
  ) {}

  advance(pulses: readonly Pulse[], now: number) {
    const isActive = pulses.length + this.sprites.size > 0;
    for (const [pulse, sprite] of this.sprites) if (!pulses.includes(pulse)) this.remove(pulse, sprite);
    for (const pulse of pulses) {
      const sprite = this.sprites.get(pulse) ?? this.add(pulse);
      const share = Math.max(0, (now - pulse.startsAt) / PULSE_LASTS_MS);
      sprite.scale.setScalar(0.2 + 2 * share);
      sprite.material.opacity = share > 0 ? 0.95 * (1 - share) : 0;
    }
    return isActive;
  }

  private add(pulse: Pulse) {
    const material = new SpriteMaterial({
      map: this.texture,
      color: FIELD_COLOR,
      transparent: true,
      opacity: 0,
      depthTest: false,
      toneMapped: false,
    });
    const sprite = new Sprite(material);
    sprite.position.set(pulse.place.x, pulse.place.y, pulse.place.z);
    this.overlay.add(sprite);
    this.sprites.set(pulse, sprite);
    return sprite;
  }

  private remove(pulse: Pulse, sprite: Sprite) {
    this.overlay.remove(sprite);
    sprite.material.dispose();
    this.sprites.delete(pulse);
  }
}
