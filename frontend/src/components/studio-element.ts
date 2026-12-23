import { consume } from "@lit/context";
import { LitElement } from "lit";
import type { CameraRig } from "../scene/camera-rig";
import type { Studio } from "../studio/studio";
import { rigContext, studioContext } from "./context";

export abstract class StudioElement extends LitElement {
  @consume({ context: studioContext }) studio!: Studio;
  @consume({ context: rigContext }) rig!: CameraRig;
  protected readonly followsCamera: boolean = false;
  private subscriptions: (() => void)[] = [];

  override connectedCallback() {
    super.connectedCallback();
    const update = () => this.requestUpdate();
    this.subscriptions = [this.studio.subscribe(update)];
    if (this.followsCamera) this.subscriptions.push(this.rig.subscribe(update));
  }

  override disconnectedCallback() {
    super.disconnectedCallback();
    for (const unsubscribe of this.subscriptions) unsubscribe();
  }
}
