const pause = (ms) => new Promise((done) => setTimeout(done, ms));

export default {
  size: [390, 844],
  finger: true,
  async run(page, check) {
    const { js, floor, shot } = page;
    await page.click(await page.label("Flur"));
    check("Antippen macht den Namen änderbar", await js("isTyping()"));
    const binIsVisible = await js(`(() => {
      const bin = document.querySelector(".room-label:has(.typing) .bin").getBoundingClientRect();
      return bin.right <= innerWidth && bin.left >= 0;
    })()`);
    check("Papierkorb im Bild", binIsVisible);
    await page.press("Escape");
    await page.dragTo(await floor(3.9, 0), await floor(2.3, 1.5), () => shot("1-ecke"));
    check(
      "Ecke mit dem Finger",
      await js("room('schlafzimmer').shape?.length === 6 && noOverlap()"),
      await js("floorOf('schlafzimmer')"),
    );
    await pause(1100);
    await page.click(await floor(1.2, 7.8));
    await pause(1300);
    check("Boden antippen geht hinein", await js("!isHome() && view.room.id === 'arbeitszimmer'"));
    await shot("2-im-raum");
  },
};
