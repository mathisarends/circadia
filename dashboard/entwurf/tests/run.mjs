import { readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { openDraft } from "./browser.mjs";

const AT_ONCE = 4;
const LONGEST_MS = 80000;

const folder = join(dirname(fileURLToPath(import.meta.url)), "scenarios");
const wanted = process.argv.slice(2);
const names = readdirSync(folder)
  .map((file) => file.replace(".mjs", ""))
  .filter((name) => !wanted.length || wanted.includes(name));

async function runScenario(name) {
  const { default: scenario } = await import(pathToFileURL(join(folder, `${name}.mjs`)).href);
  const results = [];
  const check = (label, isGood, detail) => results.push({ label, isGood: Boolean(isGood), detail });
  const page = await openDraft({ name, ...scenario });
  const timeout = new Promise((_, fail) => setTimeout(() => fail(new Error("dauert zu lange")), LONGEST_MS));
  try {
    await Promise.race([scenario.run(page, check), timeout]);
  } catch (error) {
    check(`Abbruch: ${error.message}`, false);
    await page.shot("abbruch");
  }
  check("keine Fehler in der Konsole", !page.errors.length, page.errors.slice(0, 3));
  await page.close();
  return results;
}

let failures = 0;
async function work() {
  while (names.length) {
    const name = names.shift();
    const results = await runScenario(name);
    const failed = results.filter(({ isGood }) => !isGood);
    failures += failed.length;
    console.log(
      `${failed.length ? "FEHLER" : "gut   "} ${name}: ${results.length - failed.length}/${results.length}`,
    );
    for (const { label, detail } of failed) console.log(`       ${label}: ${JSON.stringify(detail)}`);
  }
}

await Promise.all(Array.from({ length: AT_ONCE }, work));
process.exit(failures ? 1 : 0);
