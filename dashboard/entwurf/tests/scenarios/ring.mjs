const heightOf = (value) => 54 - 1.08 * value;
const widthOf = (value) => Math.sqrt(62 ** 2 - heightOf(value) ** 2);

export default {
  size: [1440, 900],
  async run(page, check) {
    const { js, device, lights, shot } = page;
    await page.enter("schlafzimmer");
    const phaseId = await js("shownPhase().id");
    const ownLight = async (id) => (await lights()).schlafzimmer[phaseId].lamps?.[id];
    const base = (await lights()).schlafzimmer[phaseId];
    const [x, y] = await device("b3");

    await page.hover([x, y], 300);
    await shot("1-offen");
    check(
      "Ring offen beim Zeigen",
      await js(`lampMarks.get(deviceById("b3")).halo.classList.contains("open")`),
    );
    await page.drag([x - widthOf(base.brightness), y + heightOf(base.brightness)], [0, -43], () =>
      shot("2-hell"),
    );
    const brighter = await ownLight("b3");
    check(
      "links: nur Helligkeit, folgt dem Finger",
      Math.abs(brighter.brightness - base.brightness - 40) <= 2 && brighter.warmth === base.warmth,
      brighter,
    );
    await page.hover([x, y], 300);
    await page.drag([x + widthOf(brighter.warmth), y + heightOf(brighter.warmth)], [0, 54], () =>
      shot("3-kuehl"),
    );
    const cooler = await ownLight("b3");
    check(
      "rechts: nur Wärme",
      Math.abs(brighter.warmth - cooler.warmth - 50) <= 2 && cooler.brightness === brighter.brightness,
      cooler,
    );
    await page.hover([x, y], 300);
    await page.click([x - 62, y]);
    check("Antippen springt auf die Hälfte", Math.abs((await ownLight("b3")).brightness - 50) <= 2);
    await page.undo();
    check("Zurück", (await ownLight("b3")).brightness === cooler.brightness);
    check(
      "andere Lampen unverändert",
      Object.keys((await lights()).schlafzimmer[phaseId].lamps).join() === "b3",
    );

    const before = await js(`pick(deviceById("b3"), ["x", "z"])`);
    await page.drag(await device("b3"), [-80, 60]);
    const after = await js(`pick(deviceById("b3"), ["x", "z"])`);
    check("Lampe selbst bewegt sich", Math.hypot(before.x - after.x, before.z - after.z) > 0.2);
    await page.click(await device("b3"));
    await page.hover(await page.phase(3), 400);
    await page.drag(await page.phase(3), [0, -30]);
    check(
      "gewählte Lampe: Punkt unten ändert nur sie",
      Object.keys((await lights()).schlafzimmer.nacht.lamps ?? {}).join() === "b3",
      await js(
        "({ lamp: view.lamp?.id, hovered: view.hoveredLamp?.id, time: shownTime(), night: room('schlafzimmer').draft.nacht, b3: pick(deviceById('b3'), ['x', 'z']) })",
      ),
    );

    await page.leave();
    const [homeX, homeY] = await device("a3");
    await page.hover([homeX, homeY], 300);
    await shot("4-uebersicht");
    const shownId = await js("shownPhase().id");
    const officeLight = async () => (await lights()).arbeitszimmer[shownId];
    const { brightness } = await officeLight();
    await page.drag([homeX - 48.5, homeY], [0, -20]);
    const changed = await officeLight();
    check("Ring in der Übersicht", (changed.lamps?.a3?.brightness ?? 0) > brightness, changed);
  },
};
