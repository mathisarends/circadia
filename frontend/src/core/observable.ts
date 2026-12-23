export class Observable {
  private readonly listeners = new Set<() => void>();
  private hasChanged = true;

  subscribe(listener: () => void) {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  changed() {
    this.hasChanged = true;
  }

  protected notifyOnceChanged() {
    if (!this.hasChanged) return;
    this.hasChanged = false;
    for (const listener of [...this.listeners]) listener();
  }
}
