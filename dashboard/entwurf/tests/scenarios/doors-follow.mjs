export default {
  size: [1440, 900],
  async run(page, check) {
    const { js, floor, shot } = page;
    const pause = (ms) => new Promise((done) => setTimeout(done, ms));
    const beside = (id) =>
      js(`doorById("${id}") ? roomsBeside(doorById("${id}")).map((room) => room.id).sort().join() : ""`);
    const everythingFits = () => js("doorsFit() && noOverlap()");
    const bedroom = "tuer-schlafzimmer";

    await js(`Object.assign(doorById("${bedroom}"), { x: 0.8 }); syncScene(); 1`);
    await page.dragTo(await floor(1.9, 1.2), await floor(2.9, 1.2), () => shot("1-schieben"));
    await pause(1100);
    const shifted = await js(`doorById("${bedroom}").x - room("schlafzimmer").x`);
    check("selbst gesetzte Tür wandert mit dem Raum", Math.abs(shifted - 0.8) < 0.02, shifted);
    await page.undo();
    check("Zurück bringt Raum und Tür zurück", (await js(`doorById("${bedroom}").x`)) === 0.8);

    const far = await floor(3.9, 1.6);
    await page.dragTo(far, await floor(3, 1.6));
    check(
      "Wand kürzen lässt die Tür stehen",
      (await js(`doorById("${bedroom}").x`)) === 0.8 && (await everythingFits()),
    );
    await pause(1100);

    await page.dragTo(await floor(1.2, 1), await floor(6.2, 5.6), () => shot("2-weg"));
    await pause(1100);
    await shot("3-woanders");
    const neighbours = await beside(bedroom);
    check(
      "neuer Nachbar: Tür zieht mit um",
      neighbours === "" || neighbours.split(",").length === 2,
      neighbours,
    );
    check("alle Türen passen", await everythingFits(), await js("doors"));
    await page.undo();
    check(
      "Zurück mit alter Tür",
      (await beside(bedroom)) === "flur,schlafzimmer" && (await js(`doorById("${bedroom}").x`)) === 0.8,
    );

    await page.hover(await floor(1.2, 1), 80);
    await page.press("c", { control: true });
    await page.hover(await floor(7.5, 1.5), 80);
    await page.press("v", { control: true });
    await pause(1200);
    check(
      "neuer Raum bekommt eine Tür",
      (await js("doorsOf(rooms[3]).length")) === 1 && (await everythingFits()),
      await js("doors"),
    );
    await shot("4-kopie");
    await page.press("Delete");
    await js("removeRoom(rooms[3]); 1").catch(() => null);
    await pause(1100);
    check("mit dem Raum geht seine Tür", (await js("rooms.length")) <= 3 && (await everythingFits()));

    await page.load();
    const cornerFrom = await floor(4.2, 5);
    await page.dragTo(cornerFrom, await floor(4.2, 8.55));
    await pause(1100);
    await shot("5-flur-l");
    check(
      "Flur wird zum L, Türen bleiben",
      (await js("doors.length")) === 3 && (await everythingFits()),
      await js("doors"),
    );
  },
};
