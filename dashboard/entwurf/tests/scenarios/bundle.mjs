import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const folder = fileURLToPath(new URL("../../", import.meta.url));
execFileSync(process.execPath, [`${folder}bundle.mjs`, `${folder}tests/output/bundle.html`]);

export default {
  size: [1280, 800],
  file: "output/bundle.html",
  isBundle: true,
  async run(page, check) {
    const { js, shot } = page;
    const textOf = (selector) => js(`document.querySelector("${selector}").textContent.trim()`);
    const labelNamed = (name) =>
      page.middleOf(
        `[...document.querySelectorAll(".room-label")].find((label) => label.textContent === "${name}")`,
      );
    await shot("1-zuhause");
    check("eine einzige Datei", (await js("document.querySelectorAll('script[src], link').length")) === 0);
    check(
      "alle Räume, Lampen und Türen",
      (await js("[...document.querySelectorAll('.mark')].length")) === 3 + 9 * 2 + 3 + 3,
    );
    const [x, y] = await labelNamed("Arbeitszimmer");
    await page.click([x - 20, y - 150]);
    await pause(1300);
    check("Antippen geht in den Raum", (await textOf("#name")) !== "");
    await shot("2-raum");
    await page.press("Escape");
    await pause(1300);
    check("Escape geht zurück", (await textOf("#name")) === "");
  },
};
