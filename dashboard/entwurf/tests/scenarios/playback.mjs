const pause = (ms) => new Promise((done) => setTimeout(done, ms));

const MEASURE = `(() => {
  const row = byId("playback").getBoundingClientRect();
  const box = track.getBoundingClientRect();
  let gap = Infinity;
  for (const lightAt of shownCourses())
    for (let x = STRIP_SIDE; x <= row.right - box.left; x += 3)
      gap = Math.min(gap, box.top + yOfBrightness(lightAt(timeAtX(x)).brightness) - row.bottom);
  const hidden = [...phaseElements.values()]
    .map(({ point }) => point.firstElementChild.getBoundingClientRect())
    .filter((point) => point.left < row.right && point.right > row.left && point.top < row.bottom && point.bottom > row.top);
  const hitBy = (id) => {
    const button = byId(id).getBoundingClientRect();
    return document.elementFromPoint(button.left + button.width / 2, button.top + button.height / 2)?.closest("button")?.id;
  };
  return { gap: Math.round(gap), hiddenPoints: hidden.length, play: hitBy("play"), now: hitBy("now") };
})()`;

export default {
  size: [1440, 900],
  async run(page, check) {
    const { js, shot } = page;
    for (const [width, height] of [
      [1440, 900],
      [1920, 1080],
      [728, 660],
      [390, 844],
    ]) {
      await page.resize(width, height);
      await js("showTime(1300)");
      for (const brightness of [5, 34, 100]) {
        await js(`for (const room of rooms) room.draft.nacht = lightOf(${brightness}, 80); refresh()`);
        await pause(450);
        const seen = await js(MEASURE);
        const isClose = seen.gap >= 10 && seen.gap <= (width < 800 ? 60 : 14);
        const isUsable = !seen.hiddenPoints && seen.play === "play" && seen.now === "now";
        check(`${width} px, Nacht ${brightness} %`, isClose && isUsable, seen);
      }
      await js("for (const room of rooms) room.draft = copy(room.applied); refresh()");
    }
    await page.resize(1440, 900);
    await js("returnToNow()");
    await pause(400);
    await page.click(await page.middleOf(`byId("play")`));
    check("Abspielen klickbar", await js("Boolean(view.film)"));
    await page.click(await page.middleOf(`byId("play")`));
    await page.click(await page.middleOf(`byId("now")`));
    check("Jetzt klickbar", await js(`view.previewTime === null`));

    await page.enter("flur");
    await js("showTime(1300)");
    await pause(400);
    const inRoom = await js(MEASURE);
    check("im Raum genauso", inRoom.gap >= 10 && inRoom.gap <= 14, inRoom);
    await js("schedule.draft[0].start = 270; schedule.draft[1].start = 330; refresh()");
    await pause(400);
    await page.hover(await page.phase(0), 400);
    await shot("1-frueh");
    check("Ring daneben blendet die Knöpfe aus", await js("stage.classList.contains('crowded')"));
    await page.hover([700, 300], 500);
    check("und wieder ein", await js("!stage.classList.contains('crowded')"));
    check("kein Punkt verdeckt", !(await js(MEASURE)).hiddenPoints);
  },
};
