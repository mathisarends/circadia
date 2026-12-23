import { forgetHome } from "../home/storage";
import type { CameraRig } from "../scene/camera-rig";
import type { Studio } from "../studio/studio";
import type { ScreenPoint } from "./drag";
import { roomUnder } from "./grips";

type Action = () => void;

export class Shortcuts {
  mousePoint: ScreenPoint | null = null;

  private readonly plainKeys: Record<string, Action> = {
    escape: () => this.studio.navigation.stepBack(),
    delete: () => this.removeUnderMouse(),
    backspace: () => this.removeUnderMouse(),
    f2: () => this.renameUnderMouse(),
    n: () => this.studio.arranging.addEmptyRoom(this.floorUnderMouse),
    t: () => this.studio.arranging.addDoor(this.floorUnderMouse),
    b: () => this.studio.simulation.visit(),
    v: () => this.studio.simulation.skipHoldTime(),
    a: () => this.studio.simulation.breakDoorSensor(),
  };

  private readonly controlKeys: Record<string, Action> = {
    c: () => this.copyRoom(),
    v: () => this.studio.arranging.pasteRoom(this.floorUnderMouse),
    z: () => this.studio.undo(),
  };

  constructor(
    private readonly studio: Studio,
    private readonly rig: CameraRig,
  ) {}

  handle(event: KeyboardEvent) {
    if (event.defaultPrevented || this.studio.drag) return;
    const action = this.actionFor(event);
    if (!action) return;
    event.preventDefault();
    action();
  }

  private actionFor(event: KeyboardEvent): Action | undefined {
    const hasControl = event.ctrlKey || event.metaKey;
    if (event.altKey || event.repeat) return undefined;
    if (event.shiftKey) return !hasControl && event.key === "Z" ? this.startOver : undefined;
    return (hasControl ? this.controlKeys : this.plainKeys)[event.key.toLowerCase()];
  }

  private readonly startOver = () => {
    forgetHome();
    location.reload();
  };

  private get floorUnderMouse() {
    return this.mousePoint && this.rig.projection.floorPointAt(this.mousePoint);
  }

  private get roomUnderMouse() {
    const { home, view } = this.studio;
    if (view.hoveredRoom && home.rooms.includes(view.hoveredRoom)) return view.hoveredRoom;
    return this.mousePoint && roomUnder(this.rig.projection, home.rooms, this.mousePoint);
  }

  private get deviceUnderMouse() {
    const { home, view } = this.studio;
    const device = view.lamp ?? view.hoveredLamp ?? view.hoveredSensor;
    return device && home.roomOf(device) ? device : null;
  }

  private get doorUnderMouse() {
    const { home, view } = this.studio;
    const door = view.hoveredDoor ?? view.focusedDoor;
    return door && home.doors.includes(door) ? door : null;
  }

  private removeUnderMouse() {
    const { deviceUnderMouse, doorUnderMouse, roomUnderMouse } = this;
    const { view, phaseEditor, arranging } = this.studio;
    const phaseId = view.phaseId ?? view.hoveredPhaseId;
    if (phaseId) phaseEditor.remove(phaseId);
    else if (deviceUnderMouse) arranging.removeDevice(deviceUnderMouse);
    else if (doorUnderMouse) arranging.removeDoor(doorUnderMouse);
    else if (roomUnderMouse) arranging.removeRoom(roomUnderMouse);
  }

  private renameUnderMouse() {
    const { view, navigation, isAtHome } = this.studio;
    const room = isAtHome ? this.roomUnderMouse : view.room;
    if (room) navigation.startRenaming(room);
  }

  private copyRoom() {
    const { view, arranging, isAtHome } = this.studio;
    const room = isAtHome ? this.roomUnderMouse : view.room;
    if (room) arranging.copyRoom(room);
  }
}
