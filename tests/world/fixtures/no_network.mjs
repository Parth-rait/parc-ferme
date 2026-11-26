// Test-only preload: any network call is recorded to the file after `--netlog` in argv, then throws.
import { appendFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const i = process.argv.indexOf("--netlog");
const o = process.argv.indexOf("--out");
// scripts that refuse unknown flags (race-canonical) record next to their --out file
const logPath = i >= 0 ? process.argv[i + 1] : o >= 0 ? `${process.argv[o + 1]}.netlog` : undefined;

function trap(name) {
  return function trapped(...args) {
    const stack = new Error().stack.split("\n").slice(2, 6).join(" | ");
    if (logPath) appendFileSync(logPath, `${name} ${JSON.stringify(String(args[0]))} ${stack}\n`);
    throw new Error(`network call blocked: ${name}`);
  };
}

globalThis.fetch = trap("fetch");
globalThis.WebSocket = trap("WebSocket");
const net = require("node:net");
net.Socket.prototype.connect = trap("net.Socket.connect");
net.connect = trap("net.connect");
net.createConnection = trap("net.createConnection");
for (const mod of ["node:http", "node:https"]) {
  const m = require(mod);
  m.request = trap(`${mod}.request`);
  m.get = trap(`${mod}.get`);
}
const dns = require("node:dns");
dns.lookup = trap("dns.lookup");
dns.promises.lookup = trap("dns.promises.lookup");
