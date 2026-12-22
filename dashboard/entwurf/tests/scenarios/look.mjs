export default {
  size: [1920, 1080],
  async run(page, check) {
    const { js, shot } = page;
    await shot("1-zuhause");
    check("Kopf in der Übersicht leer", await js(`byId("name").textContent === ""`));
    await page.enter("flur");
    await shot("2-flur");
    check(
      "Raum zeigt nur den Namen",
      await js(`document.querySelector(".title").textContent.trim() === "Flur"`),
    );
    await page.enter("schlafzimmer");
    await js("showTime(1200)");
    await page.hover(await page.device("b2"), 500);
    await shot("3-ring");
    await page.leave();
    await js("showTime(780)");
    const framesPerSecond = await js(`new Promise((done) => {
      const startedAt = performance.now();
      let frames = 0;
      const count = () => {
        frames++;
        if (performance.now() - startedAt < 1500) requestAnimationFrame(count);
        else done(Math.round(frames / 1.5));
      };
      count();
    })`);
    check("Bilder pro Sekunde", framesPerSecond > 40, framesPerSecond);
    await shot("4-tag");
  },
};
