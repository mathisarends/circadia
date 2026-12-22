export default {
  size: [1440, 900],
  async run(page, check) {
    const { js, phase, phases, lights, shot } = page;
    const names = async () => (await phases()).map(({ name }) => name);
    const xBetween = (from, to) => js(`xOfTime(${to}) - xOfTime(${from})`);
    const lightsBefore = await lights();
    const before = await phases();

    await page.hover(await phase(2), 500);
    await page.drag(await phase(2), [0, -40], () => shot("1-heller"));
    let now = await lights();
    check(
      "Punkt hoch: Abend in allen Räumen heller, Farbe gleich",
      Object.keys(now).every(
        (id) =>
          now[id].abend.brightness > lightsBefore[id].abend.brightness &&
          now[id].abend.warmth === lightsBefore[id].abend.warmth,
      ),
    );
    await page.undo();
    check("Zurück", JSON.stringify(await lights()) === JSON.stringify(lightsBefore));

    await page.drag(await phase(2, "edge"), [90, 0], () => shot("2-breite"));
    const wider = await phases();
    check(
      "Rand ziehen ändert die Breite",
      wider[2].start > before[2].start && wider[2].fade === before[2].fade,
    );
    await page.drag(await phase(2, "fadeEnd"), [45, 0], () => shot("3-uebergang"));
    const faded = await phases();
    check("Übergang länger", faded[2].fade > wider[2].fade && faded[2].start === wider[2].start);
    await page.drag(await phase(2, "time"), [(await xBetween("schedule.draft[2].start", "SUN.set")) + 3, 0]);
    check("rastet am Sonnenuntergang ein", (await phases())[2].sun === "set");

    const [left, top] = await js("(({ left, top }) => [left, top])(track.getBoundingClientRect())");
    await page.click([left + (await js("xOfTime(735)")), top + 80]);
    check("Antippen der Fläche setzt die Uhrzeit", Math.abs((await js("shownTime()")) - 735) < 3);
    await shot("4-plus");
    check("Plus steht am Zeitstrich", await js(`!byId("split").hidden`));
    await page.click(await page.middleOf(`byId("split")`));
    const split = await phases();
    now = await lights();
    check(
      "neuer Abschnitt",
      split.length === 5 && split[2].name === "Mittag" && split[2].start === 735,
      split,
    );
    check(
      "gleiches Licht wie vorher",
      JSON.stringify(now.flur[split[2].id]) === JSON.stringify(now.flur.tag),
    );

    const [ringX, ringY] = await phase(2, "halo");
    await page.drag([ringX + 62, ringY + 30], [0, -60], () => shot("5-waerme"));
    now = await lights();
    const noon = now.flur[split[2].id];
    check(
      "rechter Bogen ändert nur die Wärme",
      noon.warmth > now.flur.tag.warmth && noon.brightness === now.flur.tag.brightness,
      noon,
    );
    await page.click(await phase(2, "name"));
    await page.type("Kochen");
    check("umbenannt", (await names())[2] === "Kochen");

    await js("view.phaseId = null; refresh()");
    await page.drag(
      await phase(3, "edge"),
      [(await xBetween("schedule.draft[3].start", "schedule.draft[2].start")) + 6, 0],
      () => shot("6-zuschieben"),
    );
    check("zugeschoben fällt weg", !(await names()).includes("Kochen"), await names());
    await page.undo();
    check("und kommt zurück", (await phases()).length === 5);

    await page.hover([720, 300], 300);
    if (await js("view.phaseId !== schedule.draft[2].id")) await page.click(await phase(2));
    await shot("7-papierkorb");
    await page.click(
      await page.middleOf("phaseElements.get(schedule.draft[2].id).halo.querySelector('.ring-button')"),
    );
    check("Papierkorb entfernt", (await phases()).length === 4);
    await page.undo();
    await page.click(await page.middleOf(`byId("apply")`));
    check("übernommen", await js("!hasUnappliedChanges()"));
    await page.load();
    check("bleibt nach Neuladen", (await names())[2] === "Kochen");

    for (const time of [330, 480, 850, 1250]) await js(`showTime(${time}); splitPhase()`);
    await page.hover([720, 300], 300);
    await shot("8-acht");
    check(
      "höchstens acht",
      (await phases()).length === 8 && (await js("splitTimeNear(1020)")) === null,
      await names(),
    );
    const tags = await js(`schedule.draft.map(({ id }) => {
      const { left, right } = phaseElements.get(id).time.getBoundingClientRect();
      return { left, right };
    })`);
    check(
      "Uhrzeiten überlappen nicht",
      tags.every((tag, index) => !index || tags[index - 1].right <= tag.left + 1),
    );
    await page.click(await page.middleOf(`byId("play")`));
    await page.hover([720, 300], 600);
    check("Tag läuft ab", await js("Boolean(view.film)"));
  },
};
