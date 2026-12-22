const NIGHT_SKY = { inner: [32, 37, 58], outer: [11, 13, 21] };

const tinted = (base, color, share) =>
  rgba(base.map((channel, index) => channel + (color[index] - channel) * share));

function updateHeader() {
  const time = shownTime();
  const isDay = time > SUN.rise && time < SUN.set;
  if (!byId("name").isContentEditable) setText(byId("name"), isHome() ? "" : view.room.name);
  byId("back").hidden = byId("rename").hidden = isHome();
  byId("remove").hidden = rooms.length < 2;
  byId("live").hidden = isHome();
  byId("live").setAttribute("aria-checked", String(live.room === view.room));
  byId("now").hidden = view.previewTime === null;

  const clock = byId("clock");
  setText(clock, clockText(time));
  clock.style.transform = `translateX(${xOfTime(time)}px)`;
  clock.classList.toggle("sun", isDay);
  const scrub = byId("scrub");
  const minutes = Math.floor(minutesIntoStrip(time));
  if (scrub.valueAsNumber !== minutes) scrub.value = minutes;
  scrub.setAttribute("aria-valuetext", clockText(time));

  const skyTime = wrapMinutes(time);
  stage.style.setProperty("--sky-inner", tinted(NIGHT_SKY.inner, colorAt(SKY_LOW_COLORS, skyTime), 0.34));
  stage.style.setProperty("--sky-outer", tinted(NIGHT_SKY.outer, colorAt(SKY_TOP_COLORS, skyTime), 0.26));
}
