const HOME_ANGLES = [
  [0.32, 0.9],
  [1.24, 0.86],
];
const OTHER_ROOM_ANGLES = [
  [0.3, 0.8],
  [1.24, 0.8],
];
const FRAMED_HEIGHT = 1.72;
const FLIGHT_SECONDS = 0.95;
const FIRST_FLIGHT_SECONDS = 2.4;
const MOST_TURN = 0.8;

const cameraPose = { azimuth: 0, elevation: 0, distance: 0, x: 0, y: 0, z: 0 };
const flight = { from: null, to: null, progress: 1, seconds: FLIGHT_SECONDS };
let cameraTurn = 0;
let isFirstMeasure = true;

const dayStripHeight = () => byId("day").offsetHeight;

function aimCamera({ azimuth, elevation, distance, x, y, z }) {
  camera.position.set(
    x + distance * Math.cos(elevation) * Math.cos(azimuth),
    y + distance * Math.sin(elevation),
    z + distance * Math.cos(elevation) * Math.sin(azimuth),
  );
  camera.lookAt(x, y, z);
  camera.updateMatrixWorld();
}

function freeFrame() {
  const above = isHome() ? (viewport.width < 620 ? 84 : 58) : 86;
  const below = dayStripHeight() + (isHome() ? 46 : 4);
  return {
    top: 1 - (2 * above) / viewport.height,
    bottom: 1 - (2 * below) / viewport.height,
    side: viewport.width < 620 ? 0.95 : 0.88,
  };
}

const cornersOf = (room) =>
  [room.x, room.x + room.width].flatMap((x) =>
    [room.z, room.z + room.depth].flatMap((z) => [0, FRAMED_HEIGHT].map((y) => new THREE.Vector3(x, y, z))),
  );

function poseShowing(shownRooms, azimuth, elevation) {
  const { top, bottom, side } = freeFrame();
  const corners = shownRooms.flatMap(cornersOf);
  const right = new THREE.Vector3();
  const up = new THREE.Vector3();
  const pose = { azimuth, elevation, distance: 20, x: 2, y: 0.4, z: 4.3 };
  for (let round = 0; round < 16; round++) {
    aimCamera(pose);
    const seen = corners.map((corner) => corner.clone().project(camera));
    const xs = seen.map((point) => point.x);
    const ys = seen.map((point) => point.y);
    const [left, rightmost] = [Math.min(...xs), Math.max(...xs)];
    const [low, high] = [Math.min(...ys), Math.max(...ys)];
    const reach = Math.tan((camera.fov * Math.PI) / 360) * pose.distance;
    const moveRight = ((left + rightmost) / 2) * reach * camera.aspect;
    const moveUp = ((low + high) / 2 - (top - bottom) / 2) * reach;
    right.setFromMatrixColumn(camera.matrixWorld, 0);
    up.setFromMatrixColumn(camera.matrixWorld, 1);
    pose.x += right.x * moveRight + up.x * moveUp;
    pose.y += up.y * moveUp;
    pose.z += right.z * moveRight + up.z * moveUp;
    const zoom = Math.max((rightmost - left) / (2 * side), (high - low) / (top + bottom));
    pose.distance = clamp(pose.distance * zoom, 2, 80);
  }
  return pose;
}

function bestPose() {
  const angles = isHome() ? HOME_ANGLES : [view.room.viewAngle, ...OTHER_ROOM_ANGLES];
  const poses = angles.map(([azimuth, elevation]) =>
    poseShowing(isHome() ? rooms : [view.room], azimuth, elevation),
  );
  return poses.reduce((best, pose) => (pose.distance < best.distance * 0.86 ? pose : best));
}

function startFlight(pose, { seconds = FLIGHT_SECONDS, jumps = prefersLessMotion } = {}) {
  Object.assign(flight, { from: { ...cameraPose }, to: pose, progress: jumps ? 1 : 0, seconds });
  if (jumps) Object.assign(cameraPose, pose);
  wakeScene();
}

function flyToView() {
  if (!viewport.width) return;
  const pose = bestPose();
  cameraTurn = 0;
  startFlight(pose);
}

function fitHomeInView() {
  if (!viewport.width || !isHome()) return;
  cameraPose.azimuth += cameraTurn;
  cameraTurn = 0;
  startFlight(poseShowing(rooms, cameraPose.azimuth, clamp(cameraPose.elevation, 0.7, 1.1)));
}

function stopFlight() {
  Object.assign(flight, { progress: 1, to: null });
}

function turnCamera(angle) {
  cameraTurn = clamp(angle, -MOST_TURN, MOST_TURN);
  wakeScene();
}

const hasLanded = () => flight.progress > 0.85;
const viewDirection = () => [
  Math.cos(cameraPose.azimuth + cameraTurn),
  Math.sin(cameraPose.azimuth + cameraTurn),
];

function advanceFlight(seconds) {
  if (flight.progress >= 1 || !flight.to) return;
  flight.progress = Math.min(1, flight.progress + seconds / flight.seconds);
  const { progress } = flight;
  const eased = progress < 0.5 ? 4 * progress ** 3 : 1 - (-2 * progress + 2) ** 3 / 2;
  for (const key in flight.to)
    cameraPose[key] = flight.from[key] + (flight.to[key] - flight.from[key]) * eased;
  wakeScene();
}

function raiseRoomsOneByOne() {
  const start = performance.now() + 350;
  rooms.forEach((room, index) => {
    roomModels.get(room).risesAt = start + index * 260;
  });
}

function measureViewport() {
  const { clientWidth: width, clientHeight: height } = sceneHost;
  if (!width || (width === viewport.width && height === viewport.height)) return;
  Object.assign(viewport, { width, height });
  renderer.setPixelRatio(Math.min(width > 1400 ? 1.5 : 2, devicePixelRatio || 1));
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  const pose = bestPose();
  cameraTurn = 0;
  startFlight(pose, { jumps: true });
  if (!isFirstMeasure) return;
  isFirstMeasure = false;
  raiseRoomsOneByOne();
  if (prefersLessMotion) return;
  cameraPose.azimuth -= 0.85;
  cameraPose.elevation += 0.25;
  cameraPose.distance *= 1.5;
  startFlight(pose, { seconds: FIRST_FLIGHT_SECONDS });
}
