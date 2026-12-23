import type { CameraRig } from "../scene/camera-rig";
import type { Studio } from "../studio/studio";
import { screenPointOf } from "./drag";
import { roomUnder } from "./grips";

const PAUSE_MS = 900;
const WHEEL_NEEDS = 60;
const PINCH_NEEDS = 12;

export class WheelZoom {
  private zoomedAt = -Infinity;
  private rolled = 0;

  constructor(
    private readonly studio: Studio,
    private readonly rig: CameraRig,
  ) {}

  roll(event: WheelEvent) {
    event.preventDefault();
    const now = performance.now();
    if (this.studio.drag || now - this.zoomedAt < PAUSE_MS) return;
    const isSameDirection = Math.sign(this.rolled) === Math.sign(event.deltaY);
    this.rolled = isSameDirection ? this.rolled + event.deltaY : event.deltaY;
    if (Math.abs(this.rolled) < (event.ctrlKey ? PINCH_NEEDS : WHEEL_NEEDS)) return;
    const hasZoomed = this.rolled < 0 ? this.zoomIn(event) : this.zoomOut();
    this.rolled = 0;
    if (hasZoomed) this.zoomedAt = now;
  }

  private zoomIn(event: WheelEvent) {
    const { studio, rig } = this;
    const { home, view, navigation, isAtHome } = studio;
    const lamp = view.hoveredLamp;
    const room = lamp ? home.roomOf(lamp) : roomUnder(rig.projection, home.rooms, screenPointOf(event));
    if (!isAtHome || !room) return false;
    navigation.showRoom(room);
    if (lamp) navigation.chooseLamp(lamp);
    return true;
  }

  private zoomOut() {
    if (this.studio.isAtHome) return false;
    this.studio.navigation.showHome();
    return true;
  }
}
