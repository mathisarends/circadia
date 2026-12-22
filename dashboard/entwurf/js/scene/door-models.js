const SILL_HEIGHT = 0.024;
const doorModels = new Map();

function addDoorModel(door) {
  const sill = new THREE.Mesh(
    new THREE.BoxGeometry(1, SILL_HEIGHT, 1),
    flat({ color: "#d8c3a5", transparent: true }),
  );
  sill.position.y = SILL_HEIGHT / 2;
  overlay.add(sill);
  doorModels.set(door, sill);
  seatDoor(door);
}

function removeDoorModel(door) {
  const sill = doorModels.get(door);
  overlay.remove(sill);
  disposeAll(sill);
  doorModels.delete(door);
}

function seatDoor(door) {
  const sill = doorModels.get(door);
  const depth = 2 * WALL_THICKNESS;
  sill.position.x = door.x;
  sill.position.z = door.z;
  sill.scale.x = door.horizontal ? door.width : depth;
  sill.scale.z = door.horizontal ? depth : door.width;
}

const isDoorShown = (door) => isHome() || roomsBeside(door).includes(view.room);
