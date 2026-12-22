const sceneHost = byId("scene");
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
const sceneCanvas = renderer.domElement;
const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 80);
const overlay = new THREE.Scene();
const raycaster = new THREE.Raycaster();
const viewport = { width: 0, height: 0 };

let sceneNeedsDrawing = true;
const wakeScene = () => {
  sceneNeedsDrawing = true;
};

renderer.autoClear = false;
renderer.shadowMap.enabled = true;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
renderer.setClearColor(0, 0);
sceneCanvas.setAttribute("aria-hidden", "true");
sceneHost.prepend(sceneCanvas);

function projectToStage(x, y, z) {
  const point = new THREE.Vector3(x, y, z).project(camera);
  return [(point.x * 0.5 + 0.5) * viewport.width, (-point.y * 0.5 + 0.5) * viewport.height];
}

function rayThrough({ x, y }) {
  const position = new THREE.Vector2((x / viewport.width) * 2 - 1, -(y / viewport.height) * 2 + 1);
  raycaster.setFromCamera(position, camera);
  return raycaster.ray;
}

function pointAtHeight(point, height) {
  const { origin, direction } = rayThrough(point);
  const distance = (height - origin.y) / direction.y;
  return [origin.x + direction.x * distance, origin.z + direction.z * distance];
}

const floorPointAt = (point) => pointAtHeight(point, 0);
