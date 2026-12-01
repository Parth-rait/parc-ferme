#!/usr/bin/env node
/**
 * Parc Fermé contract validator (TypeScript side): Ajv over contracts/jsonschema/v1.
 *
 *   node contracts/ts/validate.mjs replay <export directory>   manifest, JSON tables, array-format traces as the World writes them
 *   node contracts/ts/validate.mjs ggv <capability document>   a g-g-v capability document
 *
 * Every schema of contracts/jsonschema/v1 is loaded and registered by its $id (they cross-reference by $id; nothing
 * is fetched). Exit 0: valid. Exit 1: invalid, with one readable line per error (file, row, JSON path, message).
 * Exit 2: bad arguments or an unreadable file. It reads only; it writes nothing.
 *
 * A replay export is checked as follows: the manifest against manifest.schema.json; every row of laps, pits,
 * race_control, intervals, grid and weather against its row schema; every trace row against trace_row.schema.json
 * after the array form is expanded with the manifest's columns_order and channel_order (the fixed columns first, then
 * the channels, nested under `channels`); and the sha256 of every file the manifest lists against the file.
 */
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import Ajv2020 from 'ajv/dist/2020.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const SCHEMA_DIR = resolve(HERE, '..', 'jsonschema', 'v1');
const MAX_ERRORS_PER_FILE = 5;
const TABLES = ['laps', 'pits', 'race_control', 'intervals', 'grid', 'weather'];

class UsageError extends Error {}

function readJson(path) {
  let text;
  try {
    text = readFileSync(path, 'utf8');
  } catch (e) {
    throw new UsageError(`cannot read ${path}: ${e.code ?? e.message}`);
  }
  try {
    return JSON.parse(text);
  } catch (e) {
    throw new UsageError(`${path} is not JSON: ${e.message}`);
  }
}

function loadSchemas() {
  // strict on unknown keywords and formats; strictTypes is a style lint (a bare `properties` under allOf is legal) and is off
  const ajv = new Ajv2020({ allErrors: true, strict: true, strictTypes: false });
  // the contract's own annotation keywords (documentation only, no validation effect)
  for (const keyword of ['x-unit', 'x-archive-column-map', 'x-archive-not-carried']) ajv.addKeyword({ keyword, schemaType: ['string', 'object', 'array', 'boolean'] });
  const ids = new Map();
  for (const file of readdirSync(SCHEMA_DIR).sort()) {
    if (!file.endsWith('.schema.json')) continue;
    const schema = readJson(join(SCHEMA_DIR, file));
    ajv.addSchema(schema, schema.$id);
    ids.set(file, schema.$id);
  }
  if (ids.size === 0) throw new UsageError(`no *.schema.json in ${SCHEMA_DIR}`);
  const validator = (file) => {
    const id = ids.get(file);
    if (!id) throw new UsageError(`schema ${file} is not in ${SCHEMA_DIR}`);
    let compiled;
    try {
      compiled = ajv.getSchema(id);
    } catch (e) {
      throw new UsageError(`schema ${file} does not compile: ${e.message}`);
    }
    return compiled;
  };
  return { validator, count: ids.size };
}

/** Readable lines for the errors of one value (at most MAX_ERRORS_PER_FILE kept per file by the caller) */
function describe(where, errors) {
  return errors.map((e) => {
    const params = e.params && Object.keys(e.params).length ? ` ${JSON.stringify(e.params)}` : '';
    return `${where} ${e.instancePath || '/'}: ${e.message}${params}`;
  });
}

function checkRows(report, name, rows, validate, expand = (r) => r) {
  if (!Array.isArray(rows)) {
    report.errors.push(`${name}: expected a JSON array of rows`);
    return 0;
  }
  let bad = 0;
  rows.forEach((row, i) => {
    let value;
    try {
      value = expand(row, i);
    } catch (e) {
      bad++;
      if (bad <= MAX_ERRORS_PER_FILE) report.errors.push(`${name}[${i}] ${e.message}`);
      return;
    }
    if (!validate(value)) {
      bad++;
      if (bad <= MAX_ERRORS_PER_FILE) report.errors.push(...describe(`${name}[${i}]`, validate.errors));
    }
  });
  if (bad > MAX_ERRORS_PER_FILE) report.errors.push(`${name}: ${bad - MAX_ERRORS_PER_FILE} more invalid row(s) not shown`);
  return rows.length;
}

function validateReplay(dir, schemas, report) {
  const root = resolve(dir);
  if (!existsSync(join(root, 'manifest.json'))) throw new UsageError(`${root} has no manifest.json`);
  const manifest = readJson(join(root, 'manifest.json'));
  if (!schemas.validator('manifest.schema.json')(manifest)) {
    report.errors.push(...describe('manifest.json', schemas.validator('manifest.schema.json').errors));
    return; // nothing else can be trusted
  }
  report.lines.push('manifest.json: manifest.schema.json ok');
  const replay = manifest.replay;
  if (manifest.export_kind !== 'replay' || !replay) {
    report.errors.push('manifest.json /export_kind: a replay export needs export_kind "replay" and a replay section');
    return;
  }
  for (const table of TABLES) {
    const file = `${table}.json`;
    if (!existsSync(join(root, file))) {
      report.errors.push(`${file}: missing`);
      continue;
    }
    const n = checkRows(report, file, readJson(join(root, file)), schemas.validator(`${table}_row.schema.json`));
    report.lines.push(`${file}: ${n} row(s) against ${table}_row.schema.json`);
  }
  const spec = replay.trace;
  const fixed = spec.columns_order;
  const channels = spec.channel_order;
  const traceValidate = schemas.validator('trace_row.schema.json');
  let traceRows = 0;
  for (const driver of replay.drivers) {
    const file = `traces/${driver}.json`;
    if (!existsSync(join(root, file))) {
      report.errors.push(`${file}: missing`);
      continue;
    }
    const expand =
      spec.format === 'arrays'
        ? (row) => {
            if (!Array.isArray(row) || row.length !== fixed.length + channels.length) {
              throw new Error(`has the wrong width: expected ${fixed.length + channels.length} values (${fixed.length} columns and ${channels.length} channels), got ${Array.isArray(row) ? row.length : typeof row}`);
            }
            const out = {};
            fixed.forEach((c, j) => (out[c] = row[j]));
            out.channels = {};
            channels.forEach((c, j) => (out.channels[c] = row[fixed.length + j]));
            return out;
          }
        : (row) => row;
    traceRows += checkRows(report, file, readJson(join(root, file)), traceValidate, expand);
  }
  report.lines.push(`traces: ${traceRows} row(s) in ${replay.drivers.length} file(s) against trace_row.schema.json (${spec.format}, ${spec.actual_hz} Hz)`);
  for (const f of replay.files) {
    const path = join(root, f.path);
    if (!existsSync(path)) {
      report.errors.push(`${f.path}: listed in the manifest but missing`);
      continue;
    }
    const digest = `sha256:${createHash('sha256').update(readFileSync(path)).digest('hex')}`;
    if (digest !== f.sha256) report.errors.push(`${f.path}: sha256 ${digest} does not match the manifest's ${f.sha256}`);
  }
  report.lines.push(`file hashes: ${replay.files.length} file(s) checked against the manifest`);
}

function validateGgv(path, schemas, report) {
  const doc = readJson(path);
  const validate = schemas.validator('ggv_capability.schema.json');
  if (validate(doc)) report.lines.push(`${path}: ggv_capability.schema.json ok`);
  else report.errors.push(...describe(path, validate.errors.slice(0, 40)));
}

function main(argv) {
  const [kind, target, ...extra] = argv;
  if (!['replay', 'ggv'].includes(kind) || !target || extra.length) {
    throw new UsageError('usage: validate.mjs replay <export directory> | validate.mjs ggv <capability document>');
  }
  const schemas = loadSchemas();
  const report = { lines: [`schemas: ${schemas.count} loaded from contracts/jsonschema/v1`], errors: [] };
  if (kind === 'replay') validateReplay(target, schemas, report);
  else validateGgv(resolve(target), schemas, report);
  for (const l of report.lines) console.log(l);
  if (report.errors.length) {
    for (const e of report.errors) console.error(`INVALID ${e}`);
    console.log(`INVALID: ${report.errors.length} error line(s)`);
    return 1;
  }
  console.log(`VALID: ${kind} ${target}`);
  return 0;
}

try {
  process.exitCode = main(process.argv.slice(2));
} catch (e) {
  if (e instanceof UsageError) {
    console.error(`validate.mjs: ${e.message}`);
    process.exitCode = 2;
  } else {
    throw e;
  }
}
