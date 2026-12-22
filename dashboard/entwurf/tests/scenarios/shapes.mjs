const pause = (ms) => new Promise((done) => setTimeout(done, ms));

export default {
  size: [1440, 900],
  async run(page, check) {
    const { js, floor, shot } = page;
    const cornerCount = (id) => js(`outlineOf(room("${id}")).length`);
    const isTidy = () =>
      js(
        "noOverlap() && doorsFit() && rooms.every((room) => devicesOf(room).every((device) => contains(room, device.x, device.z)))",
      );
    const pullFloor = async (from, to, label) => {
      await page.dragTo(await floor(...from), await floor(...to), label && (() => shot(label)));
      await pause(1100);
    };
    await page.hover(await floor(4.2, 5), 120);
    await shot("1-wand");
    check("Zeiger zeigt Ziehen", (await js("sceneCanvas.style.cursor")).includes("resize"));
    await pullFloor([4.2, 5], [4.2, 8.55], "2-flur-wird-l");
    check(
      "Flur fließt als L um das Arbeitszimmer",
      (await cornerCount("flur")) === 6 && (await js("room('flur').depth")) === 5,
    );
    check("alles an seinem Platz", await isTidy());
    for (const id of ["s2", "s3"]) {
      const staysInside = await js(`(() => {
        const sensor = deviceById("${id}");
        const numbers = sensorModels.get(sensor).field.geometry.attributes.position.array;
        for (let index = 0; index < numbers.length; index += 3)
          if (!contains(roomOf(sensor), numbers[index], numbers[index + 2])) return false;
        return numbers.length > 90;
      })()`);
      check(`Sichtfeld ${id} bleibt im L`, staysInside);
    }
    await page.load();
    check("L bleibt nach Neuladen", (await cornerCount("flur")) === 6);
    await page.enter("flur");
    await shot("3-im-l");
    await page.leave();

    const [lampX, lampY] = await page.device("f2");
    const [footX, footY] = await js("anchorOf(deviceById('f2'))");
    const [goalX, goalY] = await js("projectToStage(4.2, CEILING_LAMP_HEIGHT, 7.6)");
    await page.drag([lampX, lampY], [goalX - footX, goalY - footY]);
    check("Lampe in den neuen Arm gestellt", (await js("deviceById('f2').z")) > 7);

    await pullFloor([3.9, 0], [2.4, 1.4], "4-ecke-nach-innen");
    check(
      "Ecke nach innen: Schlafzimmer wird ein L",
      (await cornerCount("schlafzimmer")) === 6 && (await isTidy()),
    );
    await page.hover(await floor(1.2, 1), 80);
    await page.press("c", { control: true });
    await page.hover(await floor(7.5, 1.5), 80);
    await page.press("v", { control: true });
    await pause(1200);
    check(
      "Kopie hat dieselbe Form",
      await js("rooms.length === 4 && same(rooms[3].shape, room('schlafzimmer').shape)"),
    );
    const [copyX, copyZ] = await js("[rooms[3].x + 0.6, rooms[3].z + 0.6]");
    await pullFloor([copyX, copyZ], [copyX + 0.8, copyZ + 2.2]);
    check("L verschieben ohne Überschneidung", await isTidy(), await js("floorOf(rooms[3].id)"));
    await page.press("z", { control: true });
    await page.press("z", { control: true });
    check("Strg+Z zweimal", (await js("rooms.length")) === 3);
    await pause(1100);

    await pullFloor([2.4, 1.4], [1.8, 1.9]);
    check(
      "innere Ecke ändert den Ausschnitt",
      (await cornerCount("schlafzimmer")) === 6 &&
        (await js("room('schlafzimmer').shape.some(([x]) => x > 1.5 && x < 2.2)")),
      await js("room('schlafzimmer').shape"),
    );
    await page.undo();
    await page.undo();
    check("zurück zum Rechteck", (await cornerCount("schlafzimmer")) === 4);
    await pullFloor([3.9, 1.6], [3, 1.6]);
    check(
      "Wand nach innen: kleiner",
      Math.abs((await js("room('schlafzimmer').width")) - 3) < 0.11 && (await isTidy()),
    );
  },
};
