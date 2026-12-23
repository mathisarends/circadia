import { css } from "lit";
import { StudioElement } from "./studio-element";

export const markStyles = css`
  :host {
    display: contents;
  }
  .mark {
    position: absolute;
    top: 0;
    left: 0;
    pointer-events: auto;
    transition: opacity 0.25s;
  }
  .mark.faded {
    opacity: 0.15;
  }
  .mark.gone {
    opacity: 0.35;
  }
  .mark.off {
    opacity: 0;
    pointer-events: none;
  }
`;

interface MarkState {
  isShown: boolean;
  isHeld: boolean;
}

export abstract class MarkElement extends StudioElement {
  protected override readonly followsCamera = true;

  protected markClasses({ isShown, isHeld }: MarkState) {
    const { drag } = this.studio;
    const isOut = drag !== null && "isOut" in drag && drag.isOut;
    return {
      mark: true,
      home: this.studio.isAtHome,
      off: !isShown,
      held: isHeld,
      gone: isHeld && isOut,
      faded: this.isSomethingMoved && !isHeld,
    };
  }

  private get isSomethingMoved() {
    const { drag } = this.studio;
    if (drag?.kind === "light") return drag.hasChanged;
    return drag?.kind === "device" || drag?.kind === "door" || drag?.kind === "room";
  }
}
