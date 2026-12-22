import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const folder = dirname(fileURLToPath(import.meta.url));
const target = resolve(process.argv[2] ?? join(folder, "wohnung.html"));
const read = (path) => readFileSync(join(folder, path), "utf8");

const THREE_TAG = /<script type="module">[\s\S]*?from "([^"]+)"[\s\S]*?<\/script>/;
const STYLE_TAGS = /<link rel="stylesheet" href="([^"]+)" \/>/g;
const SCRIPT_TAGS = /[ \t]*<script defer src="([^"]+)"><\/script>\n/g;

const page = read("index.html");
const [, threeUrl] = page.match(THREE_TAG);
const scripts = [...page.matchAll(SCRIPT_TAGS)].map(([, path]) => read(path));
const loadThree = `window.THREE = await import("${threeUrl}").catch(() => null);`;

const bundled = page
  .replace(THREE_TAG, "")
  .replace(SCRIPT_TAGS, "")
  .replace(STYLE_TAGS, (_, path) => `<style>\n${read(path)}</style>`)
  .replace(
    "</body>",
    () => `<script type="module">\n${[loadThree, ...scripts].join("\n")}</script>\n</body>`,
  );

mkdirSync(dirname(target), { recursive: true });
writeFileSync(target, bundled);
console.log(`${target}: ${(bundled.length / 1024).toFixed(0)} KB`);
