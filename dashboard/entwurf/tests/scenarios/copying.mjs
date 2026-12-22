const pause = (ms) => new Promise((done) => setTimeout(done, ms));

export default {
  size: [1280, 800],
  async run(page, check) {
    const { js, floor, shot } = page;
    const control = { control: true };
    await page.hover(await floor(1.2, 1.2), 80);
    await page.press("c", control);
    await page.hover(await floor(6.6, 1.4), 80);
    await page.press("v", control);
    await pause(1200);
    await shot("1-eingefuegt");
    check(
      "Strg+C/V legt eine Kopie an die Maus",
      await js(
        "rooms.length === 4 && rooms[3].name === 'Schlafzimmer 2' && rooms[3].width === 3.9 && !rooms[3].lamps.length",
      ),
    );
    check(
      "eingerastet",
      await js("rooms[3].x === 3.9 && rooms[3].z === 0 && noOverlap() && doorsFit()"),
      await js("floorOf(rooms[3].id)"),
    );
    check(
      "Licht mitkopiert",
      await js("rooms[3].applied.abend.brightness === room('schlafzimmer').applied.abend.brightness"),
    );
    await page.press("v", control);
    await page.press("v", control);
    await pause(1300);
    await shot("2-mehrere");
    check(
      "mehrfach einfügen ohne Überschneidung",
      await js("rooms.length === 6 && noOverlap() && doorsFit()"),
    );
    for (let step = 0; step < 3; step++) await page.press("z", control);
    check("Strg+Z nimmt zurück", await js("rooms.length === 3 && doors.length === 3"));
    await pause(1100);

    await page.enter("arbeitszimmer");
    await page.press("c", control);
    await page.press("v", control);
    await pause(1300);
    check(
      "auch aus dem Raum heraus",
      await js("isHome() && rooms.length === 4 && rooms[3].name === 'Arbeitszimmer 2' && noOverlap()"),
    );
    await js("showTime(780)");
    await page.drag(await page.phase(2), [0, -25]);
    check(
      "Verlauf geht mit lampenlosen Räumen",
      await js("rooms.every((room) => room.draft.abend.brightness > 0)"),
    );
    const middle = await js("[rooms[3].x + rooms[3].width / 2 - 0.6, rooms[3].z + rooms[3].depth / 2]");
    await page.click(await floor(...middle));
    await pause(1300);
    check("Antippen geht in den leeren Raum", await js("!isHome() && view.room === rooms[3]"));
    await shot("3-leer");
  },
};
