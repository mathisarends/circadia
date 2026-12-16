import { memo, useEffect, useMemo, useRef, useState, type MutableRefObject, type ReactNode } from "react";
import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { Line, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import {
  FIELD,
  GRIP,
  WALL_HEIGHT,
  contains,
  edges,
  fan,
  gripAt,
  heading,
  label,
  labelPoint,
  overlap,
  planBounds,
  walls,
  type Device,
  type Door,
  type Handle,
  type PlanRoom,
  type Point,
  type Rect,
  type Wall,
} from "./plan";

export type Mode = "2d" | "3d";
export type Selection = { room: string | null; device: string | null };

type Props = {
  rooms: PlanRoom[];
  openings: Door[];
  ghosts: Record<string, Device | undefined>;
  selection: Selection;
  mode: Mode;
  /** Changes whenever the camera should frame the plan again. */
  view: number;
  onSelect(selection: Selection): void;
  onMoveRoom(room: string, x: number, y: number): void;
  /** Starts dragging a wall or corner of the room as it is now. */
  onReshape(room: PlanRoom, handle: Handle): Gesture;
  onMoveDevice(room: string, device: string, p: Point): void;
  onTurnDevice(room: string, device: string, p: Point): void;
  /** Tells when a drag of anything in the plan starts and ends. */
  onDrag?(active: boolean): void;
};

const COLORS = {
  motion: "#5fe0c2",
  presence: "#b7a3ff",
  lamp: "#ffc372",
  floor: "#6a5a4c",
  hall: "#5e5145",
  extra: "#3a3b46",
  selected: "#6a5f8e",
  overlap: "#6b3442",
  wallSide: "#3c3e51",
  wallTop: "#efeef7",
  accent: "#b7a3ff",
  fixture: "#ecebf3",
};
const FLAT = 0.04;
const THICK = 0.1;
const HANDLE_HEIGHT = WALL_HEIGHT + 0.16;
const noRaycast = () => null;

type Controls = { enabled: boolean; target: THREE.Vector3; update(): void };
export type Gesture = { move(p: Point): void; end?(): void };
type Drag = (height: () => number, begin: (p: Point) => Gesture | null) => (event: ThreeEvent<PointerEvent>) => void;
type Hover = (key: string | null) => void;
/** The wall or corner under the pointer. */
type Hint = { room: string; handle: Handle };
const sameHint = (a: Hint | null, b: Hint | null) =>
  a?.room === b?.room && a?.handle.kind === b?.handle.kind && a?.handle.index === b?.handle.index;

export const deviceKind = (device: Device) =>
  device.kind === "sensor"
    ? device.detects === "presence"
      ? "Präsenzsensor"
      : "Bewegungsmelder"
    : device.fixture === "floor"
      ? "Stehlampe"
      : device.fixture === "table"
        ? "Tischlampe"
        : "Deckenleuchte";

// --- Labels -------------------------------------------------------------------

/** A DOM label pinned to a point of the plan. Lifted labels follow the walls when they fold flat. */
type Anchor = { key: string; x: number; y: number; z: number; lifted: boolean; content: ReactNode };
type LabelElements = MutableRefObject<Map<string, HTMLElement>>;

function anchorsFor({ rooms, ghosts, selection }: Props, hovered: string | null): Anchor[] {
  const anchors: Anchor[] = [];
  for (const room of rooms) {
    const selected = selection.room === room.id && !selection.device;
    anchors.push({
      key: `room:${room.id}`,
      ...labelPoint(room.outline),
      z: 0.05,
      lifted: false,
      content: <div className={`fp-tag${room.extra ? " extra" : ""}${selected ? " selected" : ""}`}>{room.name}</div>,
    });
    const ghost = ghosts[room.id];
    if (ghost) {
      anchors.push({
        key: `ghost:${room.id}`,
        x: ghost.x,
        y: ghost.y,
        z: ghost.z + 0.4,
        lifted: true,
        content: <div className="fp-device-tag ghost">Platz für einen Sensor</div>,
      });
    }
    for (const device of room.devices) {
      const key = `${room.id}/${device.id}`;
      const active = selection.room === room.id && selection.device === device.id;
      if (!active && hovered !== key) continue;
      anchors.push({
        key: `device:${key}`,
        x: device.x,
        y: device.y,
        z: device.z + 0.45,
        lifted: true,
        content: (
          <div className={`fp-device-tag${active ? " active" : ""}`}>
            <b>{label(device.id)}</b>
            <span>
              {deviceKind(device)} · {room.name}
            </span>
          </div>
        ),
      });
    }
  }
  return anchors;
}

export function Scene(props: Props) {
  const elements = useRef(new Map<string, HTMLElement>());
  const [hovered, setHovered] = useState<string | null>(null);
  const anchors = anchorsFor(props, hovered);
  return (
    <>
      <Canvas
        shadows="percentage"
        dpr={[1, 1.5]}
        camera={{ fov: 30, near: 0.1, far: 400, position: [14, 16, 22] }}
        onPointerMissed={() => props.onSelect({ room: null, device: null })}
      >
        <World {...props} anchors={anchors} elements={elements} onHover={setHovered} />
      </Canvas>
      <div className="fp-labels" aria-hidden="true">
        {anchors.map((anchor) => (
          <div
            key={anchor.key}
            className={`fp-label${anchor.lifted ? " lifted" : ""}`}
            ref={(element) => {
              if (element) elements.current.set(anchor.key, element);
              else elements.current.delete(anchor.key);
            }}
          >
            {anchor.content}
          </div>
        ))}
      </div>
    </>
  );
}

// --- The scene ----------------------------------------------------------------

function World(props: Props & { anchors: Anchor[]; elements: LabelElements; onHover: Hover }) {
  const { rooms, openings, selection, mode, anchors, elements, onHover } = props;
  const building = useRef<THREE.Group>(null);
  const height = useRef(mode === "3d" ? 1 : FLAT);
  const projected = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }, delta) => {
    const target = mode === "3d" ? 1 : FLAT;
    height.current += (target - height.current) * Math.min(1, delta * 7);
    building.current?.scale.setY(height.current);
    beamMaterial.uniforms.lift.value = height.current;
    for (const anchor of anchors) {
      const element = elements.current.get(anchor.key);
      if (!element) continue;
      projected.set(anchor.x, anchor.lifted ? anchor.z * height.current : anchor.z, anchor.y).project(camera);
      const x = ((projected.x + 1) / 2) * size.width;
      const y = ((1 - projected.y) / 2) * size.height;
      element.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%)`;
      element.style.visibility = projected.z > 1 ? "hidden" : "visible";
    }
  });

  const drag = useDrag(props.onDrag);
  const level = (z: number) => () => z * height.current;
  const outline = planBounds(rooms);
  const center = { x: outline.x + outline.w / 2, y: outline.y + outline.h / 2 };
  const lightTarget = useMemo(() => new THREE.Object3D(), []);

  const overlapping = new Set<string>();
  rooms.forEach((a, i) =>
    rooms.slice(i + 1).forEach((b) => {
      if (overlap(a, b) > 0.1) overlapping.add(a.id).add(b.id);
    }),
  );
  const editing = rooms.find((room) => room.id === selection.room && !selection.device);
  const [hint, setHint] = useState<Hint | null>(null);
  const showHint = (next: Hint | null) => setHint((current) => (sameHint(current, next) ? current : next));

  return (
    <>
      <Rig mode={mode} view={props.view} outline={outline} />
      <OrbitControls
        makeDefault
        enableRotate={mode === "3d"}
        screenSpacePanning
        minDistance={3}
        maxDistance={80}
        maxPolarAngle={1.32}
        mouseButtons={
          mode === "3d"
            ? { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }
            : { LEFT: THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }
        }
        touches={
          mode === "3d"
            ? { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN }
            : { ONE: THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_PAN }
        }
      />

      <ambientLight intensity={0.35} />
      <hemisphereLight args={["#cdd0ff", "#1d150e", 0.95]} />
      <primitive object={lightTarget} position={[center.x, 0, center.y]} />
      <directionalLight
        castShadow
        target={lightTarget}
        position={[center.x + 7, 15, center.y + 10]}
        intensity={1.5}
        shadow-mapSize={[2048, 2048]}
        shadow-bias={-0.0004}
        shadow-camera-left={-16}
        shadow-camera-right={16}
        shadow-camera-top={16}
        shadow-camera-bottom={-16}
      />
      <FloorGrid x={Math.round(center.x)} y={Math.round(center.y)} />

      {rooms.map((room) => (
        <RoomFloor
          key={room.id}
          room={room}
          color={
            overlapping.has(room.id)
              ? COLORS.overlap
              : selection.room === room.id && !selection.device
                ? COLORS.selected
                : room.extra
                  ? COLORS.extra
                  : room.corridor
                    ? COLORS.hall
                    : COLORS.floor
          }
          active={selection.room === room.id ? selection.device : null}
          ghost={props.ghosts[room.id]}
          drag={drag}
          onSelect={props.onSelect}
          onMoveRoom={props.onMoveRoom}
        />
      ))}
      {openings.map((door, i) => (
        <DoorSwing key={i} door={door} rooms={rooms} />
      ))}

      <group ref={building}>
        <Walls rooms={rooms} openings={openings} />
        {rooms.map((room) => (
          <RoomDevices
            key={room.id}
            room={room}
            active={selection.room === room.id ? selection.device : null}
            ghost={props.ghosts[room.id]}
            drag={drag}
            height={height}
            onSelect={props.onSelect}
            onMoveDevice={props.onMoveDevice}
            onTurnDevice={props.onTurnDevice}
            onHover={onHover}
          />
        ))}
        <WallGrips
          rooms={rooms}
          selection={selection}
          drag={drag}
          scale={() => height.current}
          onHint={showHint}
          onSelect={props.onSelect}
          onReshape={props.onReshape}
        />
        {hint && <GripHint rooms={rooms} hint={hint} />}
        {editing && (
          <Handles room={editing} drag={drag} level={level(HANDLE_HEIGHT)} onReshape={props.onReshape} />
        )}
      </group>
    </>
  );
}

/** What the room parts below need. They only render again when one of these changes. */
type RoomPartProps = {
  room: PlanRoom;
  /** The selected device in this room, if any. */
  active: string | null;
  ghost: Device | undefined;
  drag: Drag;
};

/** A room's floor, what its sensors see and the rings below its devices. */
const RoomFloor = memo(function RoomFloor({
  room,
  color,
  active,
  ghost,
  drag,
  onSelect,
  onMoveRoom,
}: RoomPartProps & { color: string; onSelect: Props["onSelect"]; onMoveRoom: Props["onMoveRoom"] }) {
  return (
    <>
      <Floor
        room={room}
        color={color}
        onPointerDown={drag(
          () => 0,
          (p) => {
            onSelect({ room: room.id, device: null });
            const start = room.outline[0];
            return { move: (q) => onMoveRoom(room.id, start.x + q.x - p.x, start.y + q.y - p.y) };
          },
        )}
      />
      {room.devices
        .filter((device) => device.kind === "sensor")
        .map((sensor) => (
          <FloorField key={sensor.id} sensor={sensor} outline={room.outline} strength={active === sensor.id ? 1.4 : 1} />
        ))}
      {ghost && <FloorField sensor={ghost} outline={room.outline} strength={0.55} ghost />}
      {room.devices.map((device) =>
        active === device.id || device.kind === "sensor" ? <Foot key={device.id} device={device} active={active === device.id} /> : null,
      )}
    </>
  );
});

/** A room's lamps and sensors, which rise and fall with the walls between 3D and 2D. */
const RoomDevices = memo(function RoomDevices({
  room,
  active,
  ghost,
  drag,
  height,
  onSelect,
  onMoveDevice,
  onTurnDevice,
  onHover,
}: RoomPartProps & {
  height: MutableRefObject<number>;
  onSelect: Props["onSelect"];
  onMoveDevice: Props["onMoveDevice"];
  onTurnDevice: Props["onTurnDevice"];
  onHover: Hover;
}) {
  const level = (z: number) => () => z * height.current;
  return (
    <>
      {room.devices.map((device) => {
        const key = `${room.id}/${device.id}`;
        const grab = drag(level(device.z), (p) => {
          onSelect({ room: room.id, device: device.id });
          const dx = device.x - p.x;
          const dy = device.y - p.y;
          return { move: (q) => onMoveDevice(room.id, device.id, { x: q.x + dx, y: q.y + dy }) };
        });
        const hover = (on: boolean) => onHover(on ? key : null);
        if (device.kind === "lamp") return <Lamp key={device.id} lamp={device} onPointerDown={grab} onHover={hover} />;
        const turn = drag(level(device.z), () => ({ move: (q) => onTurnDevice(room.id, device.id, q) }));
        return (
          <group key={device.id}>
            <Tent sensor={device} outline={room.outline} strength={active === device.id ? 1.4 : 0.55} />
            <Sensor sensor={device} onPointerDown={grab} onHover={hover} onTurn={active === device.id ? turn : null} />
          </group>
        );
      })}
      {ghost && (
        <group>
          <Tent sensor={ghost} outline={room.outline} strength={0.45} ghost />
          <Sensor sensor={ghost} ghost />
        </group>
      )}
    </>
  );
});

function cursor(value: string) {
  document.body.style.cursor = value;
}

/**
 * Pointer handlers that show a cursor while the pointer is over an object.
 * The object stops the event, so objects behind it get a pointer-out and the
 * floor below a handle cannot put its own cursor back.
 */
function hoverCursor(value: string | ((event: ThreeEvent<PointerEvent>) => string), onHover?: (on: boolean) => void) {
  return {
    onPointerOver(event: ThreeEvent<PointerEvent>) {
      event.stopPropagation();
      cursor(typeof value === "function" ? value(event) : value);
      onHover?.(true);
    },
    onPointerOut() {
      cursor("");
      onHover?.(false);
    },
  };
}

/** The resize cursor whose arrows run along `axis` of the plan as it appears on screen right now. */
function resizeCursor(camera: THREE.Camera, size: { width: number; height: number }, at: THREE.Vector3, axis: Point) {
  const a = at.clone().project(camera);
  const b = at.clone().add(new THREE.Vector3(axis.x, 0, axis.y)).project(camera);
  // Screen angle of the axis with y pointing down, folded onto 0 to 180 degrees.
  const angle = ((((Math.atan2(-(b.y - a.y) * size.height, (b.x - a.x) * size.width) * 180) / Math.PI) % 180) + 180) % 180;
  if (angle < 22.5 || angle >= 157.5) return "ew-resize";
  if (angle < 67.5) return "nwse-resize";
  if (angle < 112.5) return "ns-resize";
  return "nesw-resize";
}

const across = (a: Point, b: Point): Point => {
  const length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
  return { x: -(b.y - a.y) / length, y: (b.x - a.x) / length };
};

/**
 * Drags on a horizontal plane at the given height and reports points in plan
 * coordinates. The function stays the same between renders.
 */
function useDrag(onDrag?: (active: boolean) => void): Drag {
  const camera = useThree((state) => state.camera);
  const gl = useThree((state) => state.gl);
  const controls = useThree((state) => state.controls) as unknown as Controls | null;
  return useMemo<Drag>(() => {
    const ray = new THREE.Raycaster();
    const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
    const hit = new THREE.Vector3();
    const ndc = new THREE.Vector2();
    const project = (clientX: number, clientY: number, height: number): Point | null => {
      const box = gl.domElement.getBoundingClientRect();
      ndc.set(((clientX - box.left) / box.width) * 2 - 1, -((clientY - box.top) / box.height) * 2 + 1);
      ray.setFromCamera(ndc, camera);
      plane.constant = -height;
      return ray.ray.intersectPlane(plane, hit) ? { x: hit.x, y: hit.z } : null;
    };
    return (height, begin) => (event) => {
      if (event.nativeEvent.button !== 0) return;
      event.stopPropagation();
      const level = height();
      const start = project(event.nativeEvent.clientX, event.nativeEvent.clientY, level);
      const gesture = start && begin(start);
      if (!gesture) return;
      if (controls) controls.enabled = false;
      // Keep the cursor of the handle that was grabbed, a closed hand for everything else.
      const hover = document.body.style.cursor;
      document.body.style.setProperty("--fp-drag-cursor", hover && hover !== "grab" ? hover : "grabbing");
      document.body.classList.add("fp-dragging");
      onDrag?.(true);
      const onMove = (e: PointerEvent) => {
        const p = project(e.clientX, e.clientY, level);
        if (p) gesture.move(p);
      };
      const onUp = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
        window.removeEventListener("pointercancel", onUp);
        if (controls) controls.enabled = true;
        document.body.classList.remove("fp-dragging");
        gesture.end?.();
        onDrag?.(false);
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
      window.addEventListener("pointercancel", onUp);
    };
  }, [camera, gl, controls, onDrag]);
}

/** Frames the plan from above (2D) or at an angle (3D) and glides between the two. */
function Rig({ mode, view, outline }: { mode: Mode; view: number; outline: Rect }) {
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera;
  const controls = useThree((state) => state.controls) as unknown as Controls | null;
  const size = useThree((state) => state.size);
  const flight = useRef<{ from: THREE.Vector3; to: THREE.Vector3; fromTarget: THREE.Vector3; toTarget: THREE.Vector3; t: number } | null>(null);
  const placed = useRef(false);

  useEffect(() => {
    if (!controls || !size.width || !size.height) return;
    const target = new THREE.Vector3(outline.x + outline.w / 2, 0, outline.y + outline.h / 2);
    const vertical = THREE.MathUtils.degToRad(camera.fov) / 2;
    const horizontal = Math.atan(Math.tan(vertical) * (size.width / size.height));
    const flat = Math.max(outline.h / 2 / Math.tan(vertical), outline.w / 2 / Math.tan(horizontal)) * 1.25;
    // Seen at an angle the plan can turn any way, so the 3D view fits a sphere around it and its walls.
    const radius = Math.hypot(outline.w / 2, outline.h / 2, WALL_HEIGHT / 2);
    const tilted = (radius / Math.sin(Math.min(vertical, horizontal))) * 1.02;
    const polar = THREE.MathUtils.degToRad(40);
    const azimuth = THREE.MathUtils.degToRad(24);
    const offset =
      mode === "2d"
        ? new THREE.Vector3(0, flat + 1, 0.001)
        : new THREE.Vector3(Math.sin(polar) * Math.sin(azimuth), Math.cos(polar), Math.sin(polar) * Math.cos(azimuth)).multiplyScalar(tilted);
    const position = target.clone().add(offset);
    if (!placed.current) {
      placed.current = true;
      camera.position.copy(position);
      controls.target.copy(target);
      controls.update();
      return;
    }
    flight.current = { from: camera.position.clone(), to: position, fromTarget: controls.target.clone(), toTarget: target, t: 0 };
    // The outline is read when the view changes, not on every edit.
  }, [mode, view, controls, size.width, size.height]);

  useFrame((_, delta) => {
    const f = flight.current;
    if (!f || !controls) return;
    f.t = Math.min(1, f.t + delta / 0.9);
    const k = f.t < 0.5 ? 4 * f.t ** 3 : 1 - (-2 * f.t + 2) ** 3 / 2;
    camera.position.lerpVectors(f.from, f.to, k);
    controls.target.lerpVectors(f.fromTarget, f.toTarget, k);
    controls.update();
    if (f.t >= 1) flight.current = null;
  });
  return null;
}

// --- Rooms ------------------------------------------------------------------

function useOutlineGeometry(outline: Point[]) {
  const key = JSON.stringify(outline);
  const geometry = useMemo(() => {
    const shape = new THREE.Shape(outline.map((p) => new THREE.Vector2(p.x, -p.y)));
    return { floor: new THREE.ShapeGeometry(shape), slab: new THREE.ExtrudeGeometry(shape, { depth: 0.14, bevelEnabled: false }) };
    // The key stands for the outline.
  }, [key]);
  useEffect(
    () => () => {
      geometry.floor.dispose();
      geometry.slab.dispose();
    },
    [geometry],
  );
  return geometry;
}

const glowMaterial = () =>
  new THREE.ShaderMaterial({
    uniforms: {
      lamps: { value: Array.from({ length: 8 }, () => new THREE.Vector4()) },
      count: { value: 0 },
      tint: { value: new THREE.Color(COLORS.lamp) },
    },
    vertexShader: /* glsl */ `
      varying vec2 vPlan;
      void main() {
        vec4 world = modelMatrix * vec4(position, 1.0);
        vPlan = world.xz;
        gl_Position = projectionMatrix * viewMatrix * world;
      }`,
    fragmentShader: /* glsl */ `
      uniform vec4 lamps[8];
      uniform int count;
      uniform vec3 tint;
      varying vec2 vPlan;
      void main() {
        float light = 0.0;
        for (int i = 0; i < 8; i++) {
          if (i >= count) break;
          vec2 d = vPlan - lamps[i].xy;
          light += lamps[i].z * exp(-dot(d, d) / lamps[i].w);
        }
        gl_FragColor = vec4(tint * min(light, 1.1), 1.0);
      }`,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });

const GRID_REACH = 28;

/**
 * Thin lines every half metre that fade out around the plan, centred on a whole
 * metre. Lines only touch the pixels they cover, where a grid shader would run
 * on every pixel of the screen.
 */
const FloorGrid = memo(function FloorGrid({ x, y }: { x: number; y: number }) {
  const geometry = useMemo(gridGeometry, []);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return (
    <lineSegments geometry={geometry} position={[x, -0.002, y]} raycast={noRaycast}>
      <lineBasicMaterial vertexColors transparent depthWrite={false} />
    </lineSegments>
  );
});

function gridGeometry() {
  const cell = new THREE.Color("#252733");
  const section = new THREE.Color("#323447");
  const fade = (x: number, y: number) => Math.max(0, 1 - Math.hypot(x, y) / GRID_REACH) ** 1.6;
  const positions: number[] = [];
  const colors: number[] = [];
  for (let i = -2 * GRID_REACH; i <= 2 * GRID_REACH; i++) {
    const at = i / 2;
    const color = i % 2 === 0 ? section : cell;
    // Each line comes in one metre pieces, so its fade follows the distance from the centre.
    for (let j = -GRID_REACH; j < GRID_REACH; j++) {
      for (const [x1, y1, x2, y2] of [
        [at, j, at, j + 1],
        [j, at, j + 1, at],
      ]) {
        const a = fade(x1, y1);
        const b = fade(x2, y2);
        if (a === 0 && b === 0) continue;
        positions.push(x1, 0, y1, x2, 0, y2);
        colors.push(color.r, color.g, color.b, a, color.r, color.g, color.b, b);
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 4));
  return geometry;
}

const wallSideMaterial = new THREE.MeshStandardMaterial({ color: COLORS.wallSide, roughness: 0.9 });
const wallTopMaterial = new THREE.MeshBasicMaterial({ color: COLORS.wallTop });

/** Every wall of the plan in two meshes, lit sides and flat white tops, so they cost two draw calls. */
function Walls({ rooms, openings }: { rooms: PlanRoom[]; openings: Door[] }) {
  const { sides, tops } = useMemo(() => wallGeometry(rooms.flatMap((room) => walls(room, openings))), [rooms, openings]);
  useEffect(
    () => () => {
      sides.dispose();
      tops.dispose();
    },
    [sides, tops],
  );
  return (
    <>
      <mesh geometry={sides} material={wallSideMaterial} castShadow receiveShadow raycast={noRaycast} />
      <mesh geometry={tops} material={wallTopMaterial} raycast={noRaycast} />
    </>
  );
}

/** Wall boxes merged into one geometry for their sides and one for their tops. Nobody sees their bottoms. */
function wallGeometry(list: Wall[]) {
  const sides: THREE.BufferGeometry[] = [];
  const tops: THREE.BufferGeometry[] = [];
  for (const wall of list) {
    const horizontal = Math.abs(wall.y1 - wall.y2) < 1e-9;
    const length = Math.hypot(wall.x2 - wall.x1, wall.y2 - wall.y1);
    const box = new THREE.BoxGeometry(horizontal ? length + THICK : THICK, WALL_HEIGHT, horizontal ? THICK : length + THICK);
    box.translate((wall.x1 + wall.x2) / 2, WALL_HEIGHT / 2, (wall.y1 + wall.y2) / 2);
    // A box lists its faces as +x, -x, +y (top), -y (bottom), +z, -z.
    const faces = box.groups.map((group) => Array.from(box.index!.array.slice(group.start, group.start + group.count)));
    const part = (indices: number[]) => {
      const geometry = box.clone();
      geometry.setIndex(indices);
      geometry.clearGroups();
      return geometry;
    };
    tops.push(part(faces[2]));
    sides.push(part([...faces[0], ...faces[1], ...faces[4], ...faces[5]]));
    box.dispose();
  }
  const merge = (parts: THREE.BufferGeometry[]) => {
    const merged = parts.length ? mergeGeometries(parts) : null;
    parts.forEach((part) => part.dispose());
    return merged ?? new THREE.BufferGeometry();
  };
  return { sides: merge(sides), tops: merge(tops) };
}

/** The floor with warm pools of light under each lamp, cut off at the room's walls. */
function Floor({ room, color, onPointerDown }: { room: PlanRoom; color: string; onPointerDown: (e: ThreeEvent<PointerEvent>) => void }) {
  const { floor, slab } = useOutlineGeometry(room.outline);
  const glow = useMemo(glowMaterial, []);
  useEffect(() => () => glow.dispose(), [glow]);
  const lamps = room.devices.filter((device) => device.kind === "lamp").slice(0, 8);
  lamps.forEach((lamp, i) => {
    const ceiling = (lamp.fixture ?? "ceiling") === "ceiling";
    glow.uniforms.lamps.value[i].set(lamp.x, lamp.y, ceiling ? 0.32 : 0.3, ceiling ? 2.6 : 0.7);
  });
  glow.uniforms.count.value = lamps.length;
  return (
    <>
      <mesh geometry={slab} rotation-x={-Math.PI / 2} position-y={-0.14} raycast={noRaycast}>
        <meshStandardMaterial color="#0c0d12" roughness={1} />
      </mesh>
      <mesh
        geometry={floor}
        rotation-x={-Math.PI / 2}
        position-y={0.01}
        receiveShadow
        onPointerDown={onPointerDown}
        {...hoverCursor("grab")}
      >
        <meshStandardMaterial color={color} roughness={0.95} />
      </mesh>
      <mesh geometry={floor} rotation-x={-Math.PI / 2} position-y={0.02} material={glow} raycast={noRaycast} />
    </>
  );
}

/**
 * Invisible bands over the walls of every room. Pointing at one shows the wall
 * or corner a drag would move, and dragging reshapes the room straight away,
 * without selecting it first.
 */
function WallGrips({
  rooms,
  selection,
  drag,
  scale,
  onHint,
  onSelect,
  onReshape,
}: {
  rooms: PlanRoom[];
  selection: Selection;
  drag: Drag;
  /** The current height of the building, from 1 in 3D down to FLAT in 2D. */
  scale: () => number;
  onHint(hint: Hint | null): void;
  onSelect: Props["onSelect"];
  onReshape: Props["onReshape"];
}) {
  const camera = useThree((state) => state.camera);
  const size = useThree((state) => state.size);
  // Devices on a wall, and the turn grip of the selected sensor, keep the pointer for themselves.
  const keepClear = rooms.flatMap((room) =>
    room.devices.flatMap((device) => {
      const spots = [{ x: device.x, y: device.y, z: device.z, radius: 0.35 }];
      if (device.kind === "sensor" && selection.room === room.id && selection.device === device.id) {
        const turn = heading(device.facing);
        spots.push({ x: device.x + turn.x * 0.95, y: device.y + turn.y * 0.95, z: device.z, radius: 0.2 });
      }
      return spots;
    }),
  );
  // Hit only where a drag would move a wall or corner, so the pointer passes on to anything else.
  function raycast(this: THREE.Mesh, raycaster: THREE.Raycaster, intersects: THREE.Intersection[]) {
    const hits: THREE.Intersection[] = [];
    THREE.Mesh.prototype.raycast.call(this, raycaster, hits);
    const lift = scale();
    for (const hit of hits) {
      const { x, y, z } = hit.point;
      if (keepClear.some((spot) => Math.hypot(x - spot.x, y - spot.z * lift, z - spot.y) < spot.radius)) continue;
      if (gripAt(rooms, { x, y: z })) intersects.push(hit);
    }
  }
  const point = (event: ThreeEvent<PointerEvent>) => {
    const grip = gripAt(rooms, { x: event.point.x, y: event.point.z });
    if (!grip) return;
    event.stopPropagation();
    cursor(resizeCursor(camera, size, event.point, grip.axis));
    onHint({ room: grip.room.id, handle: grip.handle });
  };
  const leave = () => {
    cursor("");
    onHint(null);
  };
  const press = (event: ThreeEvent<PointerEvent>) => {
    const grip = gripAt(rooms, { x: event.point.x, y: event.point.z });
    if (!grip) return;
    drag(
      () => event.point.y,
      (p) => {
        onSelect({ room: grip.room.id, device: null });
        const gesture = onReshape(grip.room, grip.handle);
        // Carry the wall or corner itself, wherever in the band the drag began.
        const dx = grip.anchor.x - p.x;
        const dy = grip.anchor.y - p.y;
        return { move: (q) => gesture.move({ x: q.x + dx, y: q.y + dy }), end: gesture.end };
      },
    )(event);
  };
  return rooms.flatMap((room) =>
    edges(room.outline).map(([a, b], i) => (
      <mesh
        key={`${room.id}-grip${i}`}
        position={[(a.x + b.x) / 2, WALL_HEIGHT / 2, (a.y + b.y) / 2]}
        rotation-y={-Math.atan2(b.y - a.y, b.x - a.x)}
        raycast={raycast}
        onPointerMove={point}
        onPointerOut={leave}
        onPointerDown={press}
        visible={false}
      >
        <boxGeometry args={[Math.hypot(b.x - a.x, b.y - a.y) + 2 * GRIP, WALL_HEIGHT + 0.04, 2 * GRIP]} />
        <meshBasicMaterial />
      </mesh>
    )),
  );
}

/** Lights up the wall or corner under the pointer. */
function GripHint({ rooms, hint }: { rooms: PlanRoom[]; hint: Hint }) {
  const outline = rooms.find((room) => room.id === hint.room)?.outline;
  if (!outline || hint.handle.index >= outline.length) return null;
  const a = outline[hint.handle.index];
  if (hint.handle.kind === "corner") {
    return (
      <mesh position={[a.x, HANDLE_HEIGHT, a.y]} renderOrder={22} raycast={noRaycast}>
        <sphereGeometry args={[0.15, 24, 16]} />
        <meshBasicMaterial color="#ffffff" depthTest={false} transparent />
      </mesh>
    );
  }
  const b = outline[(hint.handle.index + 1) % outline.length];
  const top = WALL_HEIGHT + 0.02;
  return (
    <Line
      points={[
        [a.x, top, a.y],
        [b.x, top, b.y],
      ]}
      color={COLORS.accent}
      lineWidth={4}
      depthTest={false}
      transparent
      renderOrder={22}
      raycast={noRaycast}
    />
  );
}

/** White corners and violet wall grips of the selected room. */
function Handles({ room, drag, level, onReshape }: { room: PlanRoom; drag: Drag; level: () => number; onReshape: Props["onReshape"] }) {
  const camera = useThree((state) => state.camera);
  const size = useThree((state) => state.size);
  const n = room.outline.length;
  return (
    <>
      {edges(room.outline).map(([a, b], i) => {
        const horizontal = Math.abs(a.y - b.y) < 1e-9;
        if (Math.hypot(b.x - a.x, b.y - a.y) < 0.9) return null;
        return (
          <mesh
            key={`wall${i}`}
            position={[(a.x + b.x) / 2, HANDLE_HEIGHT, (a.y + b.y) / 2]}
            rotation={horizontal ? [0, 0, Math.PI / 2] : [Math.PI / 2, 0, 0]}
            renderOrder={20}
            onPointerDown={drag(level, () => onReshape(room, { kind: "wall", index: i }))}
            {...hoverCursor((event) => resizeCursor(camera, size, event.point, across(a, b)))}
          >
            <capsuleGeometry args={[0.08, 0.46, 6, 16]} />
            <meshBasicMaterial color={COLORS.accent} depthTest={false} transparent />
          </mesh>
        );
      })}
      {room.outline.map((corner, i) => (
        <mesh
          key={`corner${i}`}
          position={[corner.x, HANDLE_HEIGHT, corner.y]}
          renderOrder={21}
          onPointerDown={drag(level, () => onReshape(room, { kind: "corner", index: i }))}
          {...hoverCursor((event) => {
            // A corner moves along the diagonal between its two walls.
            const before = across(room.outline[(i - 1 + n) % n], corner);
            const after = across(corner, room.outline[(i + 1) % n]);
            return resizeCursor(camera, size, event.point, { x: before.x + after.x, y: before.y + after.y });
          })}
        >
          <sphereGeometry args={[0.15, 24, 16]} />
          <meshBasicMaterial color="#ffffff" depthTest={false} transparent />
        </mesh>
      ))}
    </>
  );
}

/** A door leaf and its swing, drawn on the floor like in a printed plan. */
function DoorSwing({ door, rooms }: { door: Door; rooms: PlanRoom[] }) {
  // A door opens into the room that is not the hallway; the front door opens into the hallway.
  const [first, second] = door.rooms;
  const intoId = second === null || !rooms.find((room) => room.id === first)?.corridor ? first : second;
  const into = rooms.find((room) => room.id === intoId);
  if (!into) return null;
  const along: Point = door.vertical ? { x: 0, y: 1 } : { x: 1, y: 0 };
  const normal: Point = door.vertical ? { x: 1, y: 0 } : { x: 0, y: 1 };
  const sign = contains(into.outline, { x: door.x + normal.x * 0.3, y: door.y + normal.y * 0.3 }) ? 1 : -1;
  const hinge = { x: door.x - (along.x * door.width) / 2, y: door.y - (along.y * door.width) / 2 };
  const arc: [number, number, number][] = [];
  for (let i = 0; i <= 18; i++) {
    const a = (i / 18) * (Math.PI / 2);
    arc.push([
      hinge.x + door.width * (Math.cos(a) * along.x + Math.sin(a) * normal.x * sign),
      0.04,
      hinge.y + door.width * (Math.cos(a) * along.y + Math.sin(a) * normal.y * sign),
    ]);
  }
  return (
    <>
      <Line points={arc} color="#9a9cb3" lineWidth={1} dashed dashSize={0.08} gapSize={0.06} transparent opacity={0.6} raycast={noRaycast} />
      <Line points={[[hinge.x, 0.04, hinge.y], arc[arc.length - 1]]} color="#d9d8e6" lineWidth={1.6} transparent opacity={0.8} raycast={noRaycast} />
    </>
  );
}

// --- Lamps ------------------------------------------------------------------

// The canvas is transparent, so light effects blend normally: additive blending would punch dark holes into the page.
const beamMaterial = new THREE.ShaderMaterial({
  uniforms: { tint: { value: new THREE.Color("#ffd29a") }, lift: { value: 1 } },
  vertexShader: /* glsl */ `
    varying vec2 vUv;
    varying vec3 vNormal;
    varying vec3 vView;
    void main() {
      vUv = uv;
      vec4 view = modelViewMatrix * vec4(position, 1.0);
      vNormal = normalize(normalMatrix * normal);
      vView = normalize(-view.xyz);
      gl_Position = projectionMatrix * view;
    }`,
  fragmentShader: /* glsl */ `
    uniform vec3 tint;
    uniform float lift;
    varying vec2 vUv;
    varying vec3 vNormal;
    varying vec3 vView;
    void main() {
      float along = pow(vUv.y, 1.6);
      float rim = pow(abs(dot(normalize(vNormal), normalize(vView))), 1.5);
      gl_FragColor = vec4(tint, along * rim * 0.16 * smoothstep(0.3, 1.0, lift));
    }`,
  transparent: true,
  depthWrite: false,
  side: THREE.DoubleSide,
});

const shadeMaterial = new THREE.MeshStandardMaterial({
  color: "#f4e6cc",
  emissive: new THREE.Color("#ffb45e"),
  emissiveIntensity: 0.85,
  roughness: 0.6,
  side: THREE.DoubleSide,
});
const fixtureMaterial = new THREE.MeshStandardMaterial({ color: COLORS.fixture, roughness: 0.4 });
const woodMaterial = new THREE.MeshStandardMaterial({ color: "#8c7a68", roughness: 0.75 });
const bulbMaterial = new THREE.MeshBasicMaterial({ color: "#fff3dc", toneMapped: false });

/** A flat ceiling light with a soft cone of light below it. */
function CeilingLight({ z }: { z: number }) {
  return (
    <group position-y={z}>
      <mesh position-y={0.04} material={fixtureMaterial} raycast={noRaycast}>
        <cylinderGeometry args={[0.012, 0.012, 0.1, 8]} />
      </mesh>
      <mesh material={fixtureMaterial} castShadow raycast={noRaycast}>
        <cylinderGeometry args={[0.15, 0.17, 0.035, 40]} />
      </mesh>
      <mesh position-y={-0.019} rotation-x={Math.PI / 2} material={bulbMaterial} raycast={noRaycast}>
        <circleGeometry args={[0.15, 40]} />
      </mesh>
      <mesh position-y={-z / 2 - 0.01} material={beamMaterial} raycast={noRaycast}>
        <cylinderGeometry args={[0.15, 1.2, z - 0.02, 48, 1, true]} />
      </mesh>
    </group>
  );
}

function Shade({ y, top, bottom, height }: { y: number; top: number; bottom: number; height: number }) {
  return (
    <group position-y={y}>
      <mesh material={shadeMaterial} castShadow raycast={noRaycast}>
        <cylinderGeometry args={[top, bottom, height, 32, 1, true]} />
      </mesh>
      <mesh material={bulbMaterial} position-y={-height * 0.15} raycast={noRaycast}>
        <sphereGeometry args={[0.035, 16, 12]} />
      </mesh>
    </group>
  );
}

/** A small side table with a lamp on it. */
function TableLamp({ z }: { z: number }) {
  const top = Math.max(0.3, z - 0.3);
  return (
    <>
      <mesh position-y={top - 0.015} material={woodMaterial} castShadow raycast={noRaycast}>
        <cylinderGeometry args={[0.24, 0.24, 0.03, 32]} />
      </mesh>
      <mesh position-y={(top - 0.03) / 2} material={woodMaterial} raycast={noRaycast}>
        <cylinderGeometry args={[0.025, 0.035, top - 0.03, 12]} />
      </mesh>
      <mesh position-y={top + 0.01} material={fixtureMaterial} raycast={noRaycast}>
        <cylinderGeometry args={[0.055, 0.065, 0.02, 20]} />
      </mesh>
      <mesh position-y={(top + z) / 2} material={fixtureMaterial} raycast={noRaycast}>
        <cylinderGeometry args={[0.01, 0.01, Math.max(0.05, z - top), 8]} />
      </mesh>
      <Shade y={z} top={0.075} bottom={0.12} height={0.15} />
    </>
  );
}

function FloorLamp({ z }: { z: number }) {
  return (
    <>
      <mesh position-y={0.01} material={fixtureMaterial} castShadow raycast={noRaycast}>
        <cylinderGeometry args={[0.15, 0.16, 0.02, 24]} />
      </mesh>
      <mesh position-y={(z - 0.1) / 2} material={fixtureMaterial} castShadow raycast={noRaycast}>
        <cylinderGeometry args={[0.012, 0.012, Math.max(0.1, z - 0.1), 8]} />
      </mesh>
      <Shade y={z} top={0.11} bottom={0.19} height={0.24} />
    </>
  );
}

function Lamp({
  lamp,
  onPointerDown,
  onHover,
}: {
  lamp: Device;
  onPointerDown: (e: ThreeEvent<PointerEvent>) => void;
  onHover: (on: boolean) => void;
}) {
  const fixture = lamp.fixture ?? "ceiling";
  return (
    <group position={[lamp.x, 0, lamp.y]}>
      {fixture === "ceiling" ? <CeilingLight z={lamp.z} /> : fixture === "floor" ? <FloorLamp z={lamp.z} /> : <TableLamp z={lamp.z} />}
      <mesh position-y={lamp.z} visible={false} onPointerDown={onPointerDown} {...hoverCursor("grab", onHover)}>
        <sphereGeometry args={[0.32, 12, 8]} />
        <meshBasicMaterial />
      </mesh>
    </group>
  );
}

/** A ring on the floor below sensors and below the selected device, so both read in the flat plan too. */
function Foot({ device, active }: { device: Device; active: boolean }) {
  const color = active ? COLORS.accent : COLORS[device.detects ?? "motion"];
  return (
    <mesh position={[device.x, 0.045, device.y]} rotation-x={-Math.PI / 2} raycast={noRaycast} renderOrder={4}>
      <ringGeometry args={active ? [0.3, 0.36, 40] : [0.12, 0.16, 32]} />
      <meshBasicMaterial color={color} transparent opacity={active ? 0.95 : 0.8} depthWrite={false} />
    </mesh>
  );
}

// --- Sensors ----------------------------------------------------------------

function fanGeometry(apex: THREE.Vector3, ring: THREE.Vector3[]) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute([apex, ...ring].flatMap((v) => [v.x, v.y, v.z]), 3));
  const index: number[] = [];
  for (let i = 1; i < ring.length; i++) index.push(0, i, i + 1);
  geometry.setIndex(index);
  return geometry;
}

function useFan(sensor: Device, outline: Point[], apexHeight: number, ringHeight: number) {
  const ring = fan(sensor, outline);
  const key = JSON.stringify([sensor.x, sensor.y, sensor.facing, sensor.detects, outline, apexHeight]);
  const geometry = useMemo(
    () => fanGeometry(new THREE.Vector3(sensor.x, apexHeight, sensor.y), ring.map((p) => new THREE.Vector3(p.x, ringHeight, p.y))),
    // The key stands for the sensor and the room.
    [key],
  );
  useEffect(() => () => geometry.dispose(), [geometry]);
  return { geometry, ring };
}

/** The field of view on the floor: strongest near the sensor, with waves running outwards. */
function FloorField({ sensor, outline, strength, ghost = false }: { sensor: Device; outline: Point[]; strength: number; ghost?: boolean }) {
  const { geometry, ring } = useFan(sensor, outline, 0.035, 0.035);
  const material = useMemo(
    () =>
      new THREE.ShaderMaterial({
        uniforms: {
          apex: { value: new THREE.Vector2() },
          range: { value: 5 },
          tint: { value: new THREE.Color() },
          time: { value: 0 },
          strength: { value: 1 },
          waves: { value: 1 },
        },
        vertexShader: /* glsl */ `
          varying vec2 vPlan;
          void main() {
            vec4 world = modelMatrix * vec4(position, 1.0);
            vPlan = world.xz;
            gl_Position = projectionMatrix * viewMatrix * world;
          }`,
        fragmentShader: /* glsl */ `
          uniform vec2 apex;
          uniform float range;
          uniform vec3 tint;
          uniform float time;
          uniform float strength;
          uniform float waves;
          varying vec2 vPlan;
          void main() {
            float d = clamp(distance(vPlan, apex) / range, 0.0, 1.0);
            float body = mix(0.3, 0.05, d);
            float wave = pow(1.0 - fract(d * 2.4 - time * 0.32), 12.0) * (1.0 - d) * waves;
            gl_FragColor = vec4(tint, (body + wave * 0.5) * strength);
          }`,
        transparent: true,
        depthWrite: false,
      }),
    [],
  );
  useEffect(() => () => material.dispose(), [material]);
  material.uniforms.apex.value.set(sensor.x, sensor.y);
  material.uniforms.range.value = FIELD[sensor.detects ?? "motion"].range;
  material.uniforms.tint.value.set(ghost ? "#ffffff" : COLORS[sensor.detects ?? "motion"]);
  material.uniforms.strength.value = strength;
  material.uniforms.waves.value = ghost ? 0 : 1;
  useFrame(({ clock }) => {
    material.uniforms.time.value = clock.elapsedTime;
  });
  return (
    <>
      <mesh geometry={geometry} material={material} raycast={noRaycast} renderOrder={2} />
      {ghost && (
        <Line
          points={[[sensor.x, 0.04, sensor.y], ...ring.map((p): [number, number, number] => [p.x, 0.04, p.y]), [sensor.x, 0.04, sensor.y]]}
          color="#ffffff"
          lineWidth={1.2}
          dashed
          dashSize={0.16}
          gapSize={0.12}
          transparent
          opacity={0.75}
          raycast={noRaycast}
        />
      )}
    </>
  );
}

/** The field of view as a volume that fades out from the sensor down to the floor. */
function Tent({ sensor, outline, strength, ghost = false }: { sensor: Device; outline: Point[]; strength: number; ghost?: boolean }) {
  const { geometry } = useFan(sensor, outline, sensor.z, 0);
  const material = useMemo(
    () =>
      new THREE.ShaderMaterial({
        uniforms: {
          apex: { value: new THREE.Vector3() },
          range: { value: 5 },
          tint: { value: new THREE.Color() },
          strength: { value: 1 },
        },
        vertexShader: /* glsl */ `
          varying vec3 vLocal;
          void main() {
            vLocal = position;
            gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
          }`,
        fragmentShader: /* glsl */ `
          uniform vec3 apex;
          uniform float range;
          uniform vec3 tint;
          uniform float strength;
          varying vec3 vLocal;
          void main() {
            float d = clamp(distance(vLocal, apex) / range, 0.0, 1.0);
            gl_FragColor = vec4(tint, pow(1.0 - d, 1.8) * 0.2 * strength);
          }`,
        transparent: true,
        depthWrite: false,
        side: THREE.DoubleSide,
      }),
    [],
  );
  useEffect(() => () => material.dispose(), [material]);
  material.uniforms.apex.value.set(sensor.x, sensor.z, sensor.y);
  material.uniforms.range.value = FIELD[sensor.detects ?? "motion"].range;
  material.uniforms.tint.value.set(ghost ? "#ffffff" : COLORS[sensor.detects ?? "motion"]);
  material.uniforms.strength.value = strength;
  return <mesh geometry={geometry} material={material} raycast={noRaycast} renderOrder={3} />;
}

/** A small wall-mounted puck whose lens looks where the sensor looks. */
function Sensor({
  sensor,
  ghost = false,
  onPointerDown,
  onHover,
  onTurn = null,
}: {
  sensor: Device;
  ghost?: boolean;
  onPointerDown?: (e: ThreeEvent<PointerEvent>) => void;
  onHover?: (on: boolean) => void;
  onTurn?: ((e: ThreeEvent<PointerEvent>) => void) | null;
}) {
  const tint = ghost ? "#ffffff" : COLORS[sensor.detects ?? "motion"];
  const handle = heading(sensor.facing);
  return (
    <group position={[sensor.x, sensor.z, sensor.y]}>
      <group rotation-y={(-sensor.facing * Math.PI) / 180}>
        <mesh rotation-x={Math.PI / 2} castShadow={!ghost} raycast={noRaycast}>
          <cylinderGeometry args={[0.08, 0.08, 0.055, 28]} />
          <meshStandardMaterial color="#f3f2fa" roughness={0.35} transparent={ghost} opacity={ghost ? 0.5 : 1} />
        </mesh>
        <mesh position-z={-0.029} rotation-y={Math.PI} raycast={noRaycast}>
          <circleGeometry args={[0.048, 24]} />
          <meshBasicMaterial color={tint} toneMapped={false} transparent={ghost} opacity={ghost ? 0.6 : 1} />
        </mesh>
      </group>
      {!ghost && (
        <mesh visible={false} onPointerDown={onPointerDown} {...hoverCursor("grab", onHover)}>
          <sphereGeometry args={[0.3, 12, 8]} />
          <meshBasicMaterial />
        </mesh>
      )}
      {onTurn && (
        <>
          <Line points={[[0, 0, 0], [handle.x * 0.95, 0, handle.y * 0.95]]} color={COLORS.accent} lineWidth={1.5} raycast={noRaycast} />
          <mesh
            position={[handle.x * 0.95, 0, handle.y * 0.95]}
            renderOrder={10}
            onPointerDown={onTurn}
            {...hoverCursor("crosshair")}
          >
            <sphereGeometry args={[0.13, 20, 14]} />
            <meshBasicMaterial color={COLORS.accent} depthTest={false} transparent />
          </mesh>
        </>
      )}
    </group>
  );
}
