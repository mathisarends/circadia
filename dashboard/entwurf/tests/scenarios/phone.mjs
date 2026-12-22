const pause = (ms) => new Promise((done) => setTimeout(done, ms));

export default {
  size: [390, 844],
  finger: true,
  async run(page, check) {
    const { js, device, floor, lights, phase, phases, shot } = page;
    await shot("1-zuhause");
    check("kein Seitwärtsrollen", await js("document.documentElement.scrollWidth <= innerWidth"));
    const trayIsFree = await js(`(() => {
      const chips = [...tray.querySelectorAll(".pill")].map((chip) => chip.getBoundingClientRect());
      const others = [...document.querySelectorAll(".room-label, #play")].map((label) => label.getBoundingClientRect());
      return chips.every((chip) => chip.left >= 0 && chip.right <= innerWidth && others.every((other) =>
        chip.right < other.left || other.right < chip.left || chip.bottom < other.top || other.bottom < chip.top));
    })()`);
    check("Ablage verdeckt keine Schilder", trayIsFree);

    await page.click(await device("b1"));
    await pause(1300);
    check("Antippen zoomt hinein", await js("!isHome() && view.lamp?.id === 'b1'"));
    const [x, y] = await device("b1");
    const phaseId = await js("shownPhase().id");
    const lampLightNow = async () => {
      const light = (await lights()).schlafzimmer[phaseId];
      return light.lamps?.b1 ?? light;
    };
    const before = await lampLightNow();
    await page.drag([x - 55, y + 28], [0, -50], () => shot("2-hell"));
    const brighter = await lampLightNow();
    check("Helligkeit mit dem Finger", brighter.brightness > before.brightness, brighter);
    await page.drag([x + 55, y - 28], [0, 60]);
    const cooler = await lampLightNow();
    check(
      "Wärme mit dem Finger",
      cooler.warmth < brighter.warmth && cooler.brightness === brighter.brightness,
      cooler,
    );

    await js("chooseLamp(null)");
    await page.click(await phase(1));
    await shot("3-verlauf");
    check("Punkt antippen öffnet den Ring", await js("view.phaseId === 'tag'"));
    const dayBefore = (await lights()).schlafzimmer.tag.warmth;
    const [ringX, ringY] = await phase(1, "halo");
    await page.drag([ringX + 62, ringY], [0, -30]);
    check("Wärme im Verlauf", (await lights()).schlafzimmer.tag.warmth > dayBefore);
    await js("view.phaseId = null; showTime(850)");
    await pause(200);
    await page.click(await page.middleOf(`byId("split")`));
    check("Plus teilt", (await phases()).length === 5);
    await js("view.phaseId = null; refresh()");
    const nightStart = (await phases())[4].start;
    await page.drag(await phase(4, "time"), [-14, 0]);
    check("Uhrzeit mit dem Finger", (await phases())[4].start < nightStart);
    const applyIsFree = await js(`(() => {
      const apply = byId("apply").getBoundingClientRect();
      return apply.right <= innerWidth && apply.top >= byId("live").getBoundingClientRect().bottom;
    })()`);
    check("Übernehmen frei sichtbar", applyIsFree);

    await page.leave();
    await shot("4-uebersicht");
    const start = await js("floorOf('schlafzimmer').x");
    await page.dragTo(await floor(1.2, 1), await floor(2.4, 1), () => shot("5-verschieben"));
    check(
      "Raum mit dem Finger",
      (await js("floorOf('schlafzimmer').x")) > start + 0.5 && (await js("noOverlap()")),
    );
    await page.undo();

    const [sensorX, sensorY] = await device("s1");
    const heightBefore = await js("deviceById('s1').y");
    let followed = null;
    await page.drag([sensorX, sensorY], [-6, 40], async () => {
      const [nowX, nowY] = await device("s1");
      followed = {
        offset: Math.hypot(nowX - sensorX + 6, nowY - sensorY - 40),
        showsField: await js("sensorModels.get(deviceById('s1')).field.visible"),
      };
    });
    check("Sensor folgt dem Finger, Feld sichtbar", followed.offset <= 4 && followed.showsField, followed);
    check("Höhe geändert", Math.abs((await js("deviceById('s1').y")) - heightBefore) > 0.1);
  },
};
