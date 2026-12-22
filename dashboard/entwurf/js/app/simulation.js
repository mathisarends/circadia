const VISIT_IS_OVER_MS = 3800;
const MOTION_COUNTS_AFTER_MS = 200;
const EXPECTED_DELAY_MS = 500;
const LIGHT_NEVER_CAME = 99;

const simulation = { fault: "ok", arrival: null };

const isDoorSensorDown = () => simulation.fault === "dead" || simulation.fault === "waiting";
const cameTooLate = (visit) =>
  visit.time <= clockNow() && (visit.secondsLate >= 1 || (visit.usedDoorSensor && isDoorSensorDown()));
const lateText = (visit) =>
  visit.secondsLate > 60 ? "Licht blieb aus" : `Licht kam ${visit.secondsLate || 2} s zu spät`;

function simulateVisit() {
  returnToNow();
  setLiveRoom(null);
  const room = hall();
  if (!isHome() && view.room !== room) showHome();
  if (simulation.fault === "dead") room.on = false;
  const visit = { time: clockNow() };
  room.visits.push(visit);
  simulation.arrival = { startedAt: performance.now(), visit, isSeen: false };
  sendVisitor();
}

function simulateDeadDoorSensor() {
  if (simulation.fault === "ok") simulation.fault = "dead";
}

function skipHoldTime() {
  returnToNow();
  hall().lastMotion = performance.now() - hall().holdSeconds * 1000;
}

function noticeVisitor(sensor, now) {
  const { arrival } = simulation;
  arrival.isSeen = true;
  arrival.visit.secondsLate = Math.round(Math.max(0, now - arrival.startedAt - EXPECTED_DELAY_MS) / 1000);
  Object.assign(hall(), { on: true, lastMotion: now });
  pulseAt(sensor);
  if (!sensor.atDoor || simulation.fault !== "waiting") return;
  simulation.fault = "fixed";
  sensor.battery = 100;
  setTimeout(() => {
    if (simulation.fault === "fixed") simulation.fault = "ok";
  }, 4500);
}

function advanceVisit(now) {
  const { arrival } = simulation;
  if (!arrival) return;
  const age = now - arrival.startedAt;
  const sensor = !arrival.isSeen && age > MOTION_COUNTS_AFTER_MS && sensorThatSeesVisitor();
  if (sensor) noticeVisitor(sensor, now);
  if (age <= VISIT_IS_OVER_MS) return;
  if (!arrival.isSeen) arrival.visit.secondsLate = LIGHT_NEVER_CAME;
  simulation.arrival = null;
}

function switchOffEmptyRooms(now) {
  for (const room of rooms)
    if (room.on && !room.present && now - room.lastMotion >= room.holdSeconds * 1000) {
      room.on = false;
      stripNeedsDrawing = true;
    }
}
