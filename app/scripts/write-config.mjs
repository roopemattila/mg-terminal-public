// Writes the project folder path into the installer: the installed app runs
// the backend from the project's own Python environment (.venv) and reads data
// from the project's data/ folder. See docs/app/plan.md, phase 3.
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const repo = resolve(here, "..", "..");
mkdirSync(resolve(here, "..", "build"), { recursive: true });
writeFileSync(resolve(here, "..", "build", "mgt-config.json"), JSON.stringify({ repo }, null, 2));
console.log(`mgt-config.json: repo = ${repo}`);
