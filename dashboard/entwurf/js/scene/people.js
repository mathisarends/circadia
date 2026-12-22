const VISITOR_SPEED = 0.72;
const VISITOR_WALKS = 2.6;

const roomAt = (x, z) => rooms.find((room) => contains(room, x, z)) ?? hall();

function addPart(parent, geometry, material, x, y, z) {
  const part = new THREE.Mesh(geometry, material);
  part.position.set(x, y, z);
  parent.add(part);
  return part;
}

function createPerson(coatColor) {
  const figure = new THREE.Group();
  const coat = matte(coatColor);
  const trousers = matte("#2c3040");
  const legs = [-1, 1].map((side) => {
    const hip = new THREE.Group();
    hip.position.set(side * 0.075, 0.74, 0);
    addPart(hip, new THREE.CylinderGeometry(0.055, 0.05, 0.74, 12), trousers, 0, -0.37, 0);
    figure.add(hip);
    return hip;
  });
  addPart(figure, new THREE.CylinderGeometry(0.13, 0.21, 0.7, 20), coat, 0, 1.02, 0);
  addPart(figure, new THREE.SphereGeometry(0.13, 20, 12), coat, 0, 1.37, 0);
  addPart(figure, new THREE.SphereGeometry(0.115, 20, 16), matte("#d3a07a"), 0, 1.58, 0);
  const hair = new THREE.SphereGeometry(0.125, 20, 16, 0, Math.PI * 2, 0, Math.PI * 0.55);
  addPart(figure, hair, matte("#3b2a22"), 0, 1.6, -0.02);
  const shadow = addPart(
    figure,
    new THREE.CircleGeometry(0.27, 24),
    new THREE.MeshBasicMaterial({ color: 0, transparent: true, opacity: 0.32, depthWrite: false }),
    0,
    0.03,
    0,
  );
  shadow.rotation.x = -Math.PI / 2;
  return { figure, legs, path: [], room: null, walked: 0, placeInRoom: [0.7, 0.45] };
}

const resident = createPerson("#d9822b");
const visitor = createPerson("#4f79a8");
resident.figure.rotation.y = 0.9;
visitor.figure.visible = false;

function enterRoom(person, room) {
  person.room = room;
  roomModels.get(room).scene.add(person.figure);
}

function keepPersonInRoom(person) {
  const room = rooms.includes(person.room) ? person.room : occupiedRoom();
  if (!person.path.length) {
    const [shareX, shareZ] = person.placeInRoom;
    const [x, z] = keepInside(room, room.x + room.width * shareX, room.z + room.depth * shareZ, 0.3);
    person.figure.position.set(x, 0, z);
  }
  enterRoom(person, room);
}

function turnTowards(figure, angle) {
  const turn = angle - figure.rotation.y;
  figure.rotation.y += Math.atan2(Math.sin(turn), Math.cos(turn)) * 0.2;
}

function walk(person, seconds) {
  if (!person.path.length) return;
  const { position } = person.figure;
  const [x, z] = person.path[0];
  const dx = x - position.x;
  const dz = z - position.z;
  const distance = Math.hypot(dx, dz);
  const step = VISITOR_SPEED * seconds;
  if (distance <= step) {
    position.set(x, 0, z);
    person.path.shift();
  } else {
    position.x += (dx / distance) * step;
    position.z += (dz / distance) * step;
    turnTowards(person.figure, Math.atan2(dx, dz));
  }
  person.walked += step;
  const isWalking = person.path.length > 0;
  const swing = isWalking ? Math.sin(person.walked * 6.2) * 0.5 : 0;
  person.legs[0].rotation.x = swing;
  person.legs[1].rotation.x = -swing;

  const room = roomAt(position.x, position.z);
  if (room !== person.room) enterRoom(person, room);
  if (!isWalking) person.placeInRoom = [(x - room.x) / room.width, (z - room.z) / room.depth];
  wakeScene();
}

function sendVisitor() {
  const door = entrance();
  const room = hall();
  const { figure } = visitor;
  figure.visible = true;
  if (door) {
    const [dx, dz] = wayInside(door);
    const inside = distanceToWall(room, door.x + dx * 0.1, door.z + dz * 0.1, dx, dz) - 0.25;
    const reach = Math.min(VISITOR_WALKS, inside);
    figure.position.set(door.x + dx * 0.05, 0, door.z + dz * 0.05);
    figure.rotation.y = Math.atan2(dx, dz);
    visitor.path = [[door.x + dx * reach, door.z + dz * reach]];
  } else {
    const area = mainRectangleOf(room);
    figure.position.set(area.x + area.width * 0.7, 0, area.z + area.depth * 0.45);
    visitor.path = [];
  }
  enterRoom(visitor, room);
  wakeScene();
}

const sensorThatSeesVisitor = () =>
  hall().sensors.find((sensor) => {
    const { x, z } = visitor.figure.position;
    return !(sensor.atDoor && simulation.fault === "dead") && sensorSees(hall(), sensor, x, z);
  });
