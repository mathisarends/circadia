export default {
  size: [1440, 900],
  async run(page, check) {
    const { js, floor, door, shot } = page;
    const doorOf = (id) => js(`doorById("${id}")`);
    const besideDoor = (id) => js(`roomsBeside(doorById("${id}")).map((room) => room.id).sort().join()`);
    const allFit = () => js("doorsFit()");
    const office = "tuer-arbeitszimmer";
    const bedroom = "tuer-schlafzimmer";
    const front = "haustuer";
    await shot("1-ruhe");

    await page.hover(await floor(1.6, 6.4));
    await shot("2-raum-gezeigt");
    check(
      "Türen des Raums leuchten auf",
      await js(`doorMarks.get(doorById("${office}")).classList.contains("near")`),
    );

    const besideSensor = await floor(1.2, 5);
    await page.hover(besideSensor);
    await shot("3-tuer-gezeigt");
    await page.dragTo(besideSensor, await floor(0.35, 5), () => shot("4-ziehen"));
    const moved = await doorOf(office);
    check("Tür entlang der Wand verschoben", Math.abs(moved.x - 0.7) < 0.06 && moved.z === 5, moved);
    check("verbindet dieselben Räume", (await besideDoor(office)) === "arbeitszimmer,flur");
    await shot("5-danach");
    await page.undo();
    check("Zurück", (await doorOf(office)).x === 1.55, await doorOf(office));

    await page.dragTo(besideSensor, await floor(3.1, 7), () => shot("6-aussenwand"));
    const outside = await doorOf(office);
    check(
      "an die Außenwand gezogen",
      outside.x === 3.1 && !outside.horizontal && Math.abs(outside.z - 7) < 0.4,
      outside,
    );
    check("führt nach draußen", (await besideDoor(office)) === "arbeitszimmer");
    check("Haustür bleibt Haustür", (await js("entrance().id")) === front && (await allFit()));
    await page.load();
    check("bleibt nach Neuladen", (await doorOf(office)).x === 3.1);
    await page.undo().catch(() => null);
    await js(`Object.assign(doorById("${office}"), { x: 1.55, z: 5, horizontal: true }); syncScene(); 1`);

    await page.dragTo(await door(front), await floor(4.5, 3.6), () => shot("7-haustuer"));
    const entrance = await doorOf(front);
    check(
      "Haustür an andere Außenwand",
      entrance.z === 3.6 && entrance.horizontal && (await js("hall().id")) === "flur",
      entrance,
    );
    check(
      "Türsensor hängt nicht in der Öffnung",
      await js(`(() => {
      const sensor = deviceById("s2");
      const door = doorById("${front}");
      return Math.abs(sensor.x - door.x) > door.width / 2 || Math.abs(sensor.z - door.z) > 0.2;
    })()`),
      await js(`pick(deviceById("s2"), ["x", "z"])`),
    );
    await js("simulateVisit()");
    await new Promise((done) => setTimeout(done, 3000));
    await shot("8-besuch");
    check(
      "Besuch kommt durch die neue Tür",
      await js("hall().visits.at(-1).secondsLate < 2"),
      await js("hall().visits.at(-1)"),
    );

    await page.hover(await door(bedroom));
    await page.press("Delete");
    check(
      "Entf entfernt die Tür unter der Maus",
      (await js("doors.length")) === 2 && (await js("rooms.length")) === 3,
    );
    await shot("9-ohne-tuer");
    await page.dragTo(await floor(1.2, 1), await floor(1.9, 1));
    await new Promise((done) => setTimeout(done, 1100));
    check(
      "die entfernte Tür kommt nicht von selbst wieder",
      (await js(`doorsOf(room("schlafzimmer")).length`)) === 0,
      await js("[doors, rooms.map((room) => [room.id, room.x, room.wantsDoor])]"),
    );
    await page.press("z", { control: true });
    await page.press("z", { control: true });
    check("Strg+Z holt sie zurück", (await besideDoor(bedroom)) === "flur,schlafzimmer");
    await new Promise((done) => setTimeout(done, 1100));

    await page.click(await door(bedroom));
    await shot("10-angetippt");
    const before = await doorOf(bedroom);
    await page.press("ArrowRight");
    check(
      "Pfeiltaste schiebt um 10 cm",
      Math.abs(Math.abs((await doorOf(bedroom)).x - before.x) - 0.1) < 0.001,
      await doorOf(bedroom),
    );
    await page.click(await page.middleOf(`doorMarks.get(doorById("${bedroom}")).lastElementChild`));
    check("Papierkorb an der Tür", (await js("doors.length")) === 2);
    await page.press("z", { control: true });

    const chip = await page.middleOf(`tray.querySelector(".door-button")`);
    await page.dragTo(chip, await floor(0, 6.5), () => shot("11-neue-tuer"));
    const added = await js("doors.at(-1)");
    check(
      "neue Tür aus der Leiste",
      (await js("doors.length")) === 4 && added.x === 0 && Math.abs(added.z - 6.5) < 0.3,
      added,
    );
    await page.dragTo(await door(added.id), await page.middleOf("tray"), () => shot("12-weglegen"));
    check("Weglegen löscht sie", (await js("doors.length")) === 3);
    await page.click(chip);
    check(
      "Antippen fügt eine Tür hinzu",
      (await js("doors.length")) === 4 && (await allFit()),
      await js("doors.at(-1)"),
    );
    await page.press("z", { control: true });
    await page.hover(await floor(3.75, 1.2));
    await page.press("t");
    const byKey = await js("doors.at(-1)");
    check(
      "T setzt eine Tür an die Maus",
      (await js("doors.length")) === 4 && byKey.x === 3.9 && Math.abs(byKey.z - 1.2) < 0.2,
      byKey,
    );
    await page.press("z", { control: true });

    await page.enter("schlafzimmer");
    await shot("13-im-raum");
    await page.dragTo(await door(bedroom), await floor(0, 1.9), () => shot("14-im-raum-ziehen"));
    const inside = await doorOf(bedroom);
    check("im Raum an eine andere Wand", inside.x === 0 && !inside.horizontal && (await allFit()), inside);
  },
};
