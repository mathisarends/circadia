const rooms = [];
const doors = [];
const spare = [];
const schedule = { applied: [], draft: [] };

const emptyRoom = () => ({
  type: "wohnen",
  shape: null,
  viewAngle: [0.5, 0.74],
  holdSeconds: 300,
  lamps: [],
  sensors: [],
  visits: [],
  present: false,
  on: false,
  lastMotion: 0,
  wantsDoor: false,
});

const isLamp = (device) => Boolean(device.kind);
const devicesOf = (room) => [...room.lamps, ...room.sensors];
const deviceListIn = (room, device) => (isLamp(device) ? room.lamps : room.sensors);
const roomOf = (device) => rooms.find((room) => devicesOf(room).includes(device));
const occupiedRoom = () => rooms.find((room) => room.present) ?? hall();
const rightmostRoom = () => rooms.reduce((a, b) => (b.x + b.width > a.x + a.width ? b : a));

function litRooms() {
  const withLamps = rooms.filter((room) => room.lamps.length);
  return withLamps.length ? withLamps : rooms;
}
