const STORAGE_KEY = "circadia-wohnung-1";
const DEVICE_KEYS = ["id", "name", "kind", "atDoor", "battery", "x", "y", "z", "nx", "nz"];
const ROOM_KEYS = [
  "id",
  "name",
  "type",
  ...FLOOR_KEYS,
  "viewAngle",
  "holdSeconds",
  "wantsDoor",
  "present",
  "applied",
];

const deviceData = (device) => pick(device, DEVICE_KEYS);
const roomData = (room) => ({
  ...pick(room, ROOM_KEYS),
  lamps: room.lamps.map(deviceData),
  sensors: room.sensors.map(deviceData),
});

function saveHome() {
  const home = {
    phases: schedule.applied,
    rooms: rooms.map(roomData),
    doors,
    spare: spare.map(deviceData),
  };
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(home));
  } catch (error) {
    console.info("Der Browser speichert nichts, Änderungen gelten bis zum Neuladen.", error);
  }
}

function readSavedHome() {
  try {
    const home = JSON.parse(localStorage.getItem(STORAGE_KEY));
    return home?.rooms.length ? home : null;
  } catch {
    return null;
  }
}

function forgetHome() {
  localStorage.removeItem(STORAGE_KEY);
  location.reload();
}

function loadHome() {
  const home = readSavedHome() ?? {
    phases: SAMPLE_PHASES,
    rooms: SAMPLE_ROOMS,
    doors: SAMPLE_DOORS,
    spare: SAMPLE_SPARE,
  };
  schedule.applied = copy(home.phases);
  schedule.draft = copy(home.phases);
  replaceAll(doors, copy(home.doors));
  replaceAll(spare, copy(home.spare));
  replaceAll(
    rooms,
    home.rooms.map((room) => ({ ...emptyRoom(), ...copy(room), draft: copy(room.applied) })),
  );
  const occupied = occupiedRoom();
  Object.assign(occupied, { present: true, on: true, lastMotion: startedAt });
}
