export class Delay {
  private timer = 0;

  start(milliseconds: number, action: () => void) {
    this.cancel();
    this.timer = window.setTimeout(action, milliseconds);
  }

  cancel() {
    clearTimeout(this.timer);
  }
}
