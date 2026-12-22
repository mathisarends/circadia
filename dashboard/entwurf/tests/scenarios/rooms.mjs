const pause = (ms) => new Promise((done) => setTimeout(done, ms));

export default {
  size: [1440, 900],
  async run(page, check) {
    const { js, floor, shot } = page;
    const floorOf = (id) => js(`floorOf("${id}")`);
    const cursor = () => js("sceneCanvas.style.cursor");
    const sound = () => js("noOverlap() && doorsFit()");
    const before = await floorOf("schlafzimmer");
    const lampBefore = await js(`deviceById("b4").x`);

    const inside = await floor(1.9, 1.2);
    await page.hover(inside, 80);
    check("Zeiger zeigt Verschieben", (await cursor()) === "move");
    await page.dragTo(inside, await floor(3.3, 1.25), () => shot("1-verschieben"));
    const moved = await floorOf("schlafzimmer");
    check(
      "Raum verschoben, eingerastet",
      Math.abs(moved.x - 1.4) < 0.01 && moved.z === 0 && moved.width === before.width,
      moved,
    );
    check("Lampen gehen mit", Math.abs((await js(`deviceById("b4").x`)) - lampBefore - moved.x) < 0.01);
    check("Tür zum Flur wandert mit", Math.abs((await js(`doorById("tuer-schlafzimmer").x`)) - 3.35) < 0.01);
    await pause(1100);
    await page.dragTo(await floor(3, 1.2), await floor(1.5, 7.2), () => shot("2-ueber-anderem"));
    check("nie überschnitten", await sound(), await floorOf("schlafzimmer"));
    await page.undo();
    await page.undo();
    check("zurück an den Anfang", JSON.stringify(await floorOf("schlafzimmer")) === JSON.stringify(before));

    const [edgeX, edgeY] = await floor(before.width, 1.4);
    const edge = [edgeX - 2, edgeY];
    await page.hover(edge, 150);
    check("Rand zeigt Ziehen", (await cursor()).includes("resize"));
    await page.dragTo(edge, await floor(before.width + 0.9, 1.4), () => shot("3-groesser"));
    const wider = await floorOf("schlafzimmer");
    check(
      "Raum breiter",
      wider.width > before.width + 0.6 && wider.depth === before.depth && wider.x === 0,
      wider,
    );
    await pause(1100);

    const chip = await page.middleOf(`tray.querySelector(".room-button")`);
    await page.dragTo(chip, await floor(4.7, 6.6), () => shot("4-neuer-raum"));
    check("neuer Raum ohne Lampen", await js("rooms.length === 4 && !rooms[3].lamps.length"));
    check("Name gleich änderbar", await js("isTyping()"));
    await page.type("Küche");
    check(
      "heißt Küche und hat eine Tür",
      (await js("rooms[3].name === 'Küche' && doorsOf(rooms[3]).length === 1")) && (await sound()),
    );
    await pause(1100);
    await shot("5-kueche");

    await js("showRoom(rooms[3])");
    await pause(1300);
    await page.click(await page.middleOf(`tray.querySelector(".pill")`));
    check("Lampe in die Küche gestellt", await js("rooms[3].lamps.length === 1"));
    await page.click(await page.middleOf(`byId("name")`));
    await page.type("Wohnküche");
    check("im Raum umbenannt", (await js("rooms[3].name")) === "Wohnküche");
    await page.leave();

    const kitchen = await js("pick(rooms[3], ['x', 'z', 'width', 'depth'])");
    const grab = await floor(kitchen.x + kitchen.width * 0.25, kitchen.z + kitchen.depth * 0.3);
    await page.dragTo(grab, await page.middleOf("tray"), () => shot("6-loeschen"));
    check(
      "Raum gelöscht, Lampe zurück in der Ablage",
      await js("rooms.length === 3 && spare.some((device) => device.id === 'n1')"),
    );
    check("mit ihm seine Tür", (await js("doors.length")) === 3 && (await sound()));
    await page.undo();
    check(
      "Löschen zurückgenommen",
      await js("rooms.length === 4 && rooms[3].lamps.length === 1 && doors.length === 4"),
    );
    await page.load();
    check(
      "bleibt nach Neuladen",
      await js(
        "rooms.length === 4 && rooms[3].name === 'Wohnküche' && doors.length === 4 && floorOf('schlafzimmer').width > 4.4",
      ),
    );

    const [turnedFrom] = await floor(0, 0);
    await page.drag([260, 200], [120, 0]);
    check(
      "daneben ziehen dreht nur",
      Math.abs((await floor(0, 0))[0] - turnedFrom) > 5 && (await js("rooms.length")) === 4,
    );
  },
};
