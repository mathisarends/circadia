export default {
  size: [390, 844],
  finger: true,
  async run(page, check) {
    const { js, floor, door, shot } = page;
    await shot("1-zuhause");
    const from = await door("tuer-schlafzimmer");
    const start = await floor(1.95, 3.6);
    const goal = await floor(3.2, 3.6);
    await page.drag(from, [goal[0] - start[0], goal[1] - start[1]], () => shot("2-ziehen"));
    const moved = await js(`doorById("tuer-schlafzimmer")`);
    check("Tür mit dem Finger verschoben", Math.abs(moved.x - 3.2) < 0.15 && moved.z === 3.6, moved);
    await page.click(await door("tuer-schlafzimmer"));
    await shot("3-angetippt");
    const bin = `doorMarks.get(doorById("tuer-schlafzimmer")).lastElementChild`;
    const isVisible = await js(`(() => {
      const box = ${bin}.getBoundingClientRect();
      return box.width > 0 && box.left >= 0 && box.right <= innerWidth;
    })()`);
    check("Papierkorb erscheint im Bild", isVisible);
    await page.click(await page.middleOf(bin));
    check("Papierkorb entfernt sie", (await js("doors.length")) === 2);
    await page.enter("arbeitszimmer");
    await shot("4-im-raum");
    await page.click(await page.middleOf(`tray.querySelector(".door-button")`));
    check(
      "neue Tür im Raum",
      await js("doors.length === 3 && roomsBeside(doors[2]).includes(view.room) && doorsFit()"),
      await js("doors[2]"),
    );
    await shot("5-neue-tuer");
  },
};
