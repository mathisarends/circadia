const PULSE_LASTS_MS = 1500;
const pulses = [];

function pulseAt(sensor) {
  for (const delay of [0, 280]) {
    const material = new THREE.SpriteMaterial({
      map: pulseTexture,
      color: FIELD_COLOR,
      transparent: true,
      opacity: 0,
      depthTest: false,
      toneMapped: false,
    });
    const sprite = new THREE.Sprite(material);
    sprite.position.set(sensor.x, sensor.y, sensor.z);
    overlay.add(sprite);
    pulses.push({ sprite, startsAt: performance.now() + delay });
  }
}

function advancePulses(now) {
  for (const pulse of [...pulses]) {
    const share = (now - pulse.startsAt) / PULSE_LASTS_MS;
    if (share >= 1) {
      overlay.remove(pulse.sprite);
      pulse.sprite.material.dispose();
      removeFrom(pulses, pulse);
    } else if (share > 0) {
      pulse.sprite.scale.setScalar(0.2 + 2 * share);
      pulse.sprite.material.opacity = 0.95 * (1 - share);
    }
    wakeScene();
  }
}

function blinkDevice(device) {
  if (isLamp(device)) lampModels.get(device).blinkedAt = performance.now();
  else pulseAt(device);
  wakeScene();
}
