const pause = (ms) => new Promise((done) => setTimeout(done, ms));

export default {
  size: [1280, 800],
  async run(page, check) {
    const { js, shot } = page;
    const lastVisit = () => js("hall().visits.at(-1)");
    await page.enter("flur");
    await page.press("b");
    await pause(4200);
    check("Licht beim Besuch sofort", (await lastVisit()).secondsLate === 0, await lastVisit());
    await page.press("a");
    await page.press("b");
    await pause(4300);
    check("ohne Türsensor spät", (await lastVisit()).secondsLate >= 1, await lastVisit());
    await js("showTime(hall().visits.at(-1).time)");
    await pause(200);
    await shot("1-spaet");
    check(
      "Spur sagt es",
      (await js(`byId("bubble").hidden ? "" : byId("bubble").textContent`)).includes("zu spät"),
    );
    await js("simulation.fault = 'ok'; returnToNow()");
    await page.click(await page.middleOf(`byId("live")`));
    check("Live an", await js("live.room === view.room"));
  },
};
