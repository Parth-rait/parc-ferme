// The app's copy of the World's 12-car field (src/data/field_2026.json) against its recorded hash and its source.
//   node scripts/check-field-copy.mjs            check: exit 1 on any mismatch
//   node scripts/check-field-copy.mjs --write    refresh the copy from ../config/world/field_2026.json and re-record the hash
// The app never reads outside world/: this script is the only thing that touches ../config, and only when it is there.
import { createHash } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const ROOT = process.cwd();
const SOURCE = join(ROOT, "..", "config", "world", "field_2026.json");
const COPY = join(ROOT, "src", "data", "field_2026.json");
const RECORD = join(ROOT, "src", "data", "field_2026.sha256");
const sha = (buf) => createHash("sha256").update(buf).digest("hex");

if (process.argv.includes("--write")) {
  if (!existsSync(SOURCE)) {
    console.error(`no source at ${SOURCE}`);
    process.exit(1);
  }
  const bytes = readFileSync(SOURCE);
  writeFileSync(COPY, bytes);
  writeFileSync(RECORD, `${sha(bytes)}  field_2026.json\n# copied byte for byte from config/world/field_2026.json; refresh with: node scripts/check-field-copy.mjs --write\n`);
  console.log(`wrote ${COPY} (sha256 ${sha(bytes)})`);
  process.exit(0);
}

const copy = readFileSync(COPY);
const recorded = readFileSync(RECORD, "utf8").split(/\s/)[0];
let failed = false;
const report = (ok, text) => {
  console.log(`${ok ? "ok  " : "FAIL"}  ${text}`);
  if (!ok) failed = true;
};
report(sha(copy) === recorded, `copy matches its recorded hash (${sha(copy).slice(0, 16)}...)`);
if (existsSync(SOURCE)) report(sha(readFileSync(SOURCE)) === sha(copy), "copy is byte-identical to config/world/field_2026.json");
else console.log("skip  config/world/field_2026.json not found (a standalone copy of world/): hash check only");
// The copy shows fictional names only: the real inspirations live in the YAML and never reach the app
const text = copy.toString("utf8");
report(!/inspiration/i.test(text), "no inspiration field in the copy");
process.exit(failed ? 1 : 0);
