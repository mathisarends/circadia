import { DAY_MINUTES, minutesIntoStrip, timeInStrip } from "../core/clock";
import { colorAt, LAMP_COLORS, paleLampColor, rgba } from "../core/colors";
import type { Lamp } from "../home/types";
import { fadeOf } from "../light/course";
import type { LightAt } from "../studio/lights";
import type { Studio } from "../studio/studio";
import { fitCanvas } from "./canvas";
import { Glow } from "./glow";
import { CURVE_BOTTOM, CURVE_TOP, type StripScale } from "./strip-scale";

const COURSE_STEP = 6;
const COLOR_STEP = 30;
const LATE_VISIT_COLOR = "#ffa63d";
const FULL_CIRCLE = 2 * Math.PI;

interface Course {
  line: Path2D;
  area: Path2D;
  glowColor: CanvasGradient;
  lineColor: CanvasGradient;
}

interface CourseLook {
  isLandscape?: boolean;
  alpha?: number;
  width?: number;
}

const visiblePower = (brightness: number) =>
  brightness <= 0 ? 0 : 0.15 + 0.85 * Math.pow(brightness / 100, 0.66);

export class CoursePainter {
  private readonly glow = new Glow();
  private pen!: CanvasRenderingContext2D;
  private scale!: StripScale;

  constructor(
    private readonly canvas: HTMLCanvasElement,
    private readonly studio: Studio,
  ) {}

  paint(scale: StripScale) {
    const { lights, home, view, focusedLamp, isAtHome } = this.studio;
    this.scale = scale;
    this.pen = fitCanvas(this.canvas, scale.width, scale.height);
    const shownCourse = lights.shownCourse;
    this.drawCourse(shownCourse, { isLandscape: true, width: 4 });
    if (focusedLamp) this.drawCourse(lights.courseOf(view.room), { alpha: 0.45, width: 1.4 });
    if (isAtHome)
      for (const room of home.roomsWithLamps)
        this.drawCourse(lights.courseOf(room), { alpha: 0.4, width: 1.3 });
    this.drawLampCourses();
    this.drawPhaseEdges(shownCourse);
    if (!isAtHome) this.drawLateVisits();
    this.drawShownTime(shownCourse);
  }

  private drawCourse(lightAt: LightAt, { isLandscape = false, alpha = 1, width = 1.6 }: CourseLook) {
    const { pen } = this;
    const course = this.traceCourse(lightAt);
    pen.lineCap = pen.lineJoin = "round";
    if (isLandscape) this.fillLandscape(course);
    pen.globalAlpha = alpha;
    pen.strokeStyle = course.lineColor;
    pen.lineWidth = width;
    pen.stroke(course.line);
    pen.globalAlpha = 1;
  }

  private traceCourse(lightAt: LightAt): Course {
    const { pen, scale } = this;
    const [left, right] = [scale.xOfMinutes(0), scale.xOfMinutes(DAY_MINUTES)];
    const line = new Path2D();
    const area = new Path2D();
    const glowColor = pen.createLinearGradient(left, 0, right, 0);
    const lineColor = pen.createLinearGradient(left, 0, right, 0);
    area.moveTo(left, scale.height);
    for (let minutes = 0; minutes <= DAY_MINUTES; minutes += COURSE_STEP) {
      const { brightness, warmth } = lightAt(timeInStrip(Math.min(minutes, DAY_MINUTES - 0.01)));
      const x = scale.xOfMinutes(minutes);
      const y = scale.yOfBrightness(brightness);
      line.lineTo(x, y);
      area.lineTo(x, y);
      if (minutes % COLOR_STEP) continue;
      const position = minutes / DAY_MINUTES;
      const strength = 0.25 + 0.75 * visiblePower(brightness);
      glowColor.addColorStop(position, rgba(colorAt(LAMP_COLORS, warmth), strength));
      lineColor.addColorStop(position, paleLampColor(warmth));
    }
    area.lineTo(right, scale.height);
    area.closePath();
    return { line, area, glowColor, lineColor };
  }

  private fillLandscape({ line, area, glowColor }: Course) {
    const { pen, scale } = this;
    const { width, height } = scale;
    pen.save();
    pen.clip(area);
    pen.globalAlpha = 0.5;
    pen.fillStyle = glowColor;
    pen.fillRect(0, 0, width, height);
    pen.globalCompositeOperation = "destination-in";
    pen.globalAlpha = 1;
    const fallOff = pen.createLinearGradient(0, CURVE_TOP, 0, height);
    fallOff.addColorStop(0, "#000");
    fallOff.addColorStop(1, "#0002");
    pen.fillStyle = fallOff;
    pen.fillRect(0, 0, width, height);
    pen.restore();

    pen.globalCompositeOperation = "lighter";
    pen.globalAlpha = 0.75;
    pen.drawImage(this.glow.along(line, glowColor, scale), 0, 0, width, height);
    pen.globalCompositeOperation = "source-over";
  }

  private drawLampCourses() {
    const { home, lights } = this.studio;
    for (const lamp of this.lampsWithOwnCourse()) {
      const isHeld = lamp === this.heldLamp;
      const course = lights.courseOf(home.roomOf(lamp)!, lamp);
      this.drawCourse(course, isHeld ? { width: 2.8 } : { alpha: 0.55, width: 1.6 });
    }
  }

  private get heldLamp() {
    const { drag } = this.studio;
    return drag?.kind === "light" && !drag.isOnStrip ? drag.lamp : null;
  }

  private lampsWithOwnCourse(): Lamp[] {
    const { view, focusedLamp, isAtHome } = this.studio;
    const { heldLamp } = this;
    if (isAtHome) return heldLamp ? [heldLamp] : [];
    if (focusedLamp) return [];
    const { lamps, draft } = view.room;
    const hasOwnLight = ({ id }: Lamp) => Object.values(draft).some((light) => light.lamps?.[id]);
    return lamps.filter((lamp) => lamp === heldLamp || hasOwnLight(lamp));
  }

  private drawPhaseEdges(lightAt: LightAt) {
    const { pen, scale } = this;
    const { home, drag } = this.studio;
    const { phases } = home;
    phases.forEach((phase, index) => {
      const x = scale.xOfTime(phase.start);
      const y = scale.yOfBrightness(lightAt(phase.start).brightness);
      if (drag?.kind === "timing" && drag.phaseId === phase.id) {
        const fadeEnds = Math.min(DAY_MINUTES, minutesIntoStrip(phase.start) + fadeOf(phases, index));
        pen.fillStyle = "#ffffff26";
        pen.fillRect(x, 0, Math.max(2, scale.xOfMinutes(fadeEnds) - x), scale.height);
      }
      pen.fillStyle = "#ffffff52";
      pen.fillRect(x - 0.75, y, 1.5, scale.height - y);
    });
  }

  private drawLateVisits() {
    const { simulation, view } = this.studio;
    const { height } = this.scale;
    this.pen.fillStyle = LATE_VISIT_COLOR;
    for (const visit of simulation.lateVisitsIn(view.room)) {
      const x = this.scale.xOfTime(visit.time);
      this.drawFootprint(x - 4, height - 7);
      this.drawFootprint(x + 4, height - 4);
    }
  }

  private drawFootprint(x: number, y: number) {
    this.fillEllipse(x + 1.4, y, 3.2, 1.9);
    this.fillEllipse(x - 3.2, y, 1.6, 1.5);
  }

  private drawShownTime(lightAt: LightAt) {
    const { pen, scale } = this;
    const { shownTime } = this.studio;
    const x = scale.xOfTime(shownTime);
    const y = scale.yOfBrightness(lightAt(shownTime).brightness);
    const beam = pen.createLinearGradient(0, y, 0, scale.height - CURVE_BOTTOM + 6);
    beam.addColorStop(0, "#ffffffe6");
    beam.addColorStop(1, "#ffffff00");
    pen.fillStyle = beam;
    pen.fillRect(x - 0.75, y, 1.5, scale.height - y);
    pen.fillStyle = "#fff";
    this.fillEllipse(x, y, 4, 4);
  }

  private fillEllipse(x: number, y: number, radiusX: number, radiusY: number) {
    this.pen.beginPath();
    this.pen.ellipse(x, y, radiusX, radiusY, 0, 0, FULL_CIRCLE);
    this.pen.fill();
  }
}
