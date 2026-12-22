const MOST_SHADOW_LAMPS = 4;
const LAMP_KINDS = {
  ceiling: { height: CEILING_LAMP_HEIGHT, lightOffset: -0.1, maxIntensity: 13, glowSize: 1.5 },
  floor: { height: 1.36, lightOffset: 0.1, maxIntensity: 5, glowSize: 1.3, shade: [0.1, 0.17, 0.24] },
  table: { height: 0.78, lightOffset: 0.1, maxIntensity: 3.4, glowSize: 1.1, shade: [0.08, 0.14, 0.2] },
};

const lampModels = new Map();
const lampModelsIn = (room) => room.lamps.map((lamp) => lampModels.get(lamp)).filter(Boolean);

function refreshShadows(room) {
  for (const { light } of lampModelsIn(room)) if (light.castShadow) light.shadow.needsUpdate = true;
}

function enableShadows(light) {
  light.castShadow = true;
  light.shadow.mapSize.set(1024, 1024);
  light.shadow.camera.near = 0.15;
  light.shadow.camera.far = 9;
  light.shadow.bias = -0.003;
  light.shadow.radius = 5;
  light.shadow.autoUpdate = false;
  light.shadow.needsUpdate = true;
}

function createShade({ shade }) {
  const geometry = shade
    ? new THREE.CylinderGeometry(...shade, 28, 1, true)
    : new THREE.SphereGeometry(0.13, 24, 16);
  return new THREE.Mesh(geometry, flat({ color: "#555", side: THREE.DoubleSide }));
}

function createCable() {
  const cable = new THREE.Mesh(
    new THREE.CylinderGeometry(0.008, 0.008, 0.5),
    new THREE.MeshBasicMaterial({ color: "#6b7090" }),
  );
  cable.position.y = CEILING_LAMP_HEIGHT + 0.38;
  return [cable];
}

function createStand({ height }) {
  const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.014, height, 10), matte("#8a8078", 0.5));
  const foot = new THREE.Mesh(new THREE.CylinderGeometry(0.13, 0.14, 0.025, 28), matte("#8a8078", 0.5));
  stem.position.y = height / 2;
  foot.position.y = 0.03;
  stem.castShadow = foot.castShadow = true;
  return [stem, foot];
}

function createGlow() {
  const material = new THREE.SpriteMaterial({
    map: glowTexture,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    transparent: true,
    opacity: 0,
    toneMapped: false,
  });
  return new THREE.Sprite(material);
}

function addLampModel(room, lamp, shown = { brightness: 0, warmth: 70 }) {
  const { scene, contents } = roomModels.get(room);
  const look = LAMP_KINDS[lamp.kind];
  const isCeilingLamp = lamp.kind === "ceiling";
  const shadowLamps = lampModelsIn(room).filter(({ light }) => light.castShadow).length;
  const model = {
    room,
    lamp,
    kind: lamp.kind,
    look,
    shown,
    body: new THREE.Group(),
    light: new THREE.PointLight(0xffffff, 0, 0, 2),
    shade: createShade(look),
    glow: createGlow(),
    lifted: 0,
    blinkedAt: -Infinity,
  };
  if (isCeilingLamp && shadowLamps < MOST_SHADOW_LAMPS) enableShadows(model.light);
  model.body.add(model.shade, ...(isCeilingLamp ? createCable() : createStand(look)));
  scene.add(model.light);
  contents.add(model.body);
  overlay.add(model.glow);
  lampModels.set(lamp, model);
  seatLamp(lamp);
}

function removeLampModel(lamp) {
  const { room, body, light, glow } = lampModels.get(lamp);
  roomModels.get(room)?.scene.remove(light);
  roomModels.get(room)?.contents.remove(body);
  overlay.remove(glow);
  light.dispose();
  lampModels.delete(lamp);
  refreshShadows(room);
}

function rebuildLampModel(room, lamp) {
  const { shown } = lampModels.get(lamp);
  removeLampModel(lamp);
  addLampModel(room, lamp, shown);
}

const lampShadePoint = (lamp) => [lamp.x, LAMP_KINDS[lamp.kind].height, lamp.z];

function seatLamp(lamp) {
  const { room, look, body, shade, light, glow } = lampModels.get(lamp);
  body.position.set(lamp.x, 0, lamp.z);
  shade.position.y = look.height;
  light.position.set(lamp.x, look.height + look.lightOffset, lamp.z);
  glow.position.set(...lampShadePoint(lamp));
  refreshShadows(room);
}
