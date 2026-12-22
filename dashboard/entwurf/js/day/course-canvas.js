const COURSE_STEP = 6;
const GLOW_LAYERS = [
  { width: 30, alpha: 0.1 },
  { width: 22, alpha: 0.16 },
  { width: 14, alpha: 0.3 },
  { width: 7, alpha: 0.5 },
];

const courseCanvas = byId("course");
const pen = courseCanvas.getContext("2d");
const softeningSteps = [1 / 3, 1 / 6, 1 / 3].map((scale) => ({
  scale,
  canvas: document.createElement("canvas"),
}));

const visiblePower = (brightness) => (brightness <= 0 ? 0 : 0.15 + 0.85 * Math.pow(brightness / 100, 0.66));

function softenedGlow(path, color) {
  softeningSteps.forEach(({ scale, canvas }, index) => {
    canvas.width = Math.ceil(strip.width * scale);
    canvas.height = Math.ceil(strip.height * scale);
    const context = canvas.getContext("2d");
    context.imageSmoothingQuality = "high";
    if (index > 0) {
      context.drawImage(softeningSteps[index - 1].canvas, 0, 0, canvas.width, canvas.height);
      return;
    }
    context.scale(scale, scale);
    context.lineCap = context.lineJoin = "round";
    context.strokeStyle = color;
    for (const { width, alpha } of GLOW_LAYERS) {
      context.lineWidth = width;
      context.globalAlpha = alpha;
      context.stroke(path);
    }
  });
  return softeningSteps.at(-1).canvas;
}

function traceCourse(lightAt) {
  const line = new Path2D();
  const area = new Path2D();
  const glowColor = pen.createLinearGradient(xOfMinutes(0), 0, xOfMinutes(DAY_MINUTES), 0);
  const lineColor = pen.createLinearGradient(xOfMinutes(0), 0, xOfMinutes(DAY_MINUTES), 0);
  area.moveTo(xOfMinutes(0), strip.height);
  for (let minutes = 0; minutes <= DAY_MINUTES; minutes += COURSE_STEP) {
    const { brightness, warmth } = lightAt(timeInStrip(Math.min(minutes, DAY_MINUTES - 0.01)));
    const x = xOfMinutes(minutes);
    const y = yOfBrightness(brightness);
    if (minutes === 0) line.moveTo(x, y);
    else line.lineTo(x, y);
    area.lineTo(x, y);
    if (minutes % 30 === 0) {
      const position = minutes / DAY_MINUTES;
      const strength = 0.25 + 0.75 * visiblePower(brightness);
      glowColor.addColorStop(position, rgba(colorAt(LAMP_COLORS, warmth), strength));
      lineColor.addColorStop(position, paleLampColor(warmth));
    }
  }
  area.lineTo(xOfMinutes(DAY_MINUTES), strip.height);
  area.closePath();
  return { line, area, glowColor, lineColor };
}

function fillLandscape({ line, area, glowColor }) {
  pen.save();
  pen.clip(area);
  pen.globalAlpha = 0.5;
  pen.fillStyle = glowColor;
  pen.fillRect(0, 0, strip.width, strip.height);
  pen.globalCompositeOperation = "destination-in";
  pen.globalAlpha = 1;
  const fallOff = pen.createLinearGradient(0, CURVE_TOP, 0, strip.height);
  fallOff.addColorStop(0, "#000");
  fallOff.addColorStop(1, "#0002");
  pen.fillStyle = fallOff;
  pen.fillRect(0, 0, strip.width, strip.height);
  pen.restore();

  pen.globalCompositeOperation = "lighter";
  pen.globalAlpha = 0.75;
  pen.drawImage(softenedGlow(line, glowColor), 0, 0, strip.width, strip.height);
  pen.globalCompositeOperation = "source-over";
}

function drawCourse(lightAt, { asLandscape = false, alpha = 1, width = 1.6 } = {}) {
  const course = traceCourse(lightAt);
  pen.lineCap = pen.lineJoin = "round";
  if (asLandscape) fillLandscape(course);
  pen.globalAlpha = alpha;
  pen.strokeStyle = course.lineColor;
  pen.lineWidth = width;
  pen.stroke(course.line);
  pen.globalAlpha = 1;
}

function drawRoomCourses() {
  for (const room of litRooms())
    drawCourse((time) => draftLight(room, null, time), { alpha: 0.4, width: 1.3 });
}

function lampsWithOwnCourse() {
  const heldLamp = drag?.isOnLamp ? drag.lamp : null;
  if (isHome()) return heldLamp ? [heldLamp] : [];
  if (focusedLamp()) return [];
  const hasOwnLight = (lamp) => Object.values(view.room.draft).some((light) => light.lamps?.[lamp.id]);
  return view.room.lamps.filter((lamp) => lamp === heldLamp || hasOwnLight(lamp));
}

function drawLampCourses() {
  for (const lamp of lampsWithOwnCourse()) {
    const isHeld = drag?.isOnLamp && drag.lamp === lamp;
    const room = roomOf(lamp);
    drawCourse((time) => draftLight(room, lamp, time), {
      alpha: isHeld ? 1 : 0.55,
      width: isHeld ? 2.8 : 1.6,
    });
  }
}

const isTimingDrag = () => Boolean(drag?.isOnStrip) && (drag.kind === "start" || drag.kind === "fade");

function drawPhaseEdges(lightAt) {
  const phases = schedule.draft;
  phases.forEach((phase, index) => {
    const x = xOfTime(phase.start);
    const y = yOfBrightness(lightAt(phase.start).brightness);
    if (isTimingDrag() && drag.phaseId === phase.id) {
      const fadeEnds = minutesIntoStrip(phase.start) + fadeOf(phases, index);
      pen.fillStyle = "#ffffff26";
      pen.fillRect(x, 0, Math.max(2, xOfMinutes(Math.min(DAY_MINUTES, fadeEnds)) - x), strip.height);
    }
    pen.fillStyle = "#ffffff52";
    pen.fillRect(x - 0.75, y, 1.5, strip.height - y);
  });
}

function drawFootprint(x, y) {
  pen.beginPath();
  pen.ellipse(x + 1.4, y, 3.2, 1.9, 0, 0, 7);
  pen.fill();
  pen.beginPath();
  pen.ellipse(x - 3.2, y, 1.6, 1.5, 0, 0, 7);
  pen.fill();
}

function drawLateVisits() {
  pen.fillStyle = "#ffa63d";
  for (const visit of view.room.visits.filter(cameTooLate)) {
    const x = xOfTime(visit.time);
    drawFootprint(x - 4, strip.height - 7);
    drawFootprint(x + 4, strip.height - 4);
  }
}

function drawShownTime(lightAt) {
  const x = xOfTime(shownTime());
  const y = yOfBrightness(lightAt(shownTime()).brightness);
  const beam = pen.createLinearGradient(0, y, 0, strip.height - CURVE_BOTTOM + 6);
  beam.addColorStop(0, "#ffffffe6");
  beam.addColorStop(1, "#ffffff00");
  pen.fillStyle = beam;
  pen.fillRect(x - 0.75, y, 1.5, strip.height - y);
  pen.fillStyle = "#fff";
  pen.beginPath();
  pen.arc(x, y, 4, 0, 7);
  pen.fill();
}

function drawStrip() {
  const lightAt = shownCourse();
  pen.setTransform(strip.pixelRatio, 0, 0, strip.pixelRatio, 0, 0);
  pen.clearRect(0, 0, strip.width, strip.height);
  drawCourse(lightAt, { asLandscape: true, width: 4 });
  if (focusedLamp()) drawCourse((time) => draftLight(view.room, null, time), { alpha: 0.45, width: 1.4 });
  if (isHome()) drawRoomCourses();
  drawLampCourses();
  drawPhaseEdges(lightAt);
  if (!isHome()) drawLateVisits();
  drawShownTime(lightAt);
}
