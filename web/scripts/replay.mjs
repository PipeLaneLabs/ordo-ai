// Put a recorded run into the page that "npm run build:replay" made.
// Usage: node scripts/replay.mjs recording.json page.html
import { readFileSync, writeFileSync } from "node:fs";

const [recording, output] = process.argv.slice(2);
// "<" would let a file in the recording close the script element.
const data = JSON.stringify(JSON.parse(readFileSync(recording, "utf8"))).replaceAll("<", "\\u003c");
const page = readFileSync(new URL("../dist-replay/index.html", import.meta.url), "utf8");
const root = '<div id="root"></div>';
if (page.split(root).length !== 2)
  throw new Error("The page has no single place for the recording");
writeFileSync(
  output,
  page.replace(
    root,
    () => `${root}<script type="application/json" id="recording">${data}</script>`,
  ),
);
