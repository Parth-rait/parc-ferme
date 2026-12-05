#!/usr/bin/env python3
"""Build the Parc Ferme results catalog (stdlib only).

Usage:
    python3 results_catalog.py [INPUT_ROOT] [OUTPUT_DIR]

INPUT_ROOT must hold results/ and results_2026-12-04/ (default: the HPC copy at
/scratch/parth.rait.pg26/results_catalog_input). The catalog is written to
OUTPUT_DIR, or INPUT_ROOT/catalog/ when omitted. Every number in the catalog is copied from a source file;
nothing is computed beyond counting rows. Prints counts only.
"""
import csv
import html
import json
import os
import re
import shutil
import sys
import time
from urllib.parse import quote
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "/scratch/parth.rait.pg26/results_catalog_input")
OUT = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.join(ROOT, "catalog")
if OUT == ROOT:
    raise SystemExit("OUTPUT_DIR must be a child or sibling of INPUT_ROOT, not INPUT_ROOT itself")

LABEL_WORDS = ("MEASURED", "MODELLED", "ASSUMED", "EXPERIMENTAL")
RUNNING_JOBS = {"20137", "20182", "20183", "20184"}  # RUNNING at copy time (INDEX.txt)
CHANGED_AFTER_COPY = (
    "results_2026-12-04/outputs/w5/diagnostics_2026-12-03/mon_K96_ds10_D_margin.json",
    "results_2026-12-04/outputs/w6/pilot/w6-b5ed761cc226036d/export/race_control_params.json",
    "results_2026-12-04/outputs/learn/pit_2026-12-04/runs/",
)
MILESTONE_ORDER = ["W3", "W4", "W5", "W6", "RL_strategy", "RL_crash", "W9_bridge",
                   "W8_runs_api", "UI", "tests", "W7", "unparsed"]
W6_RUN_RE = re.compile(r"^w6-[0-9a-f]{16}(\.partial)?$")
JOB_RE = re.compile(r"(?:^|[_\-.])(\d{5})(?=$|[_\-.])")
DATE_RE = re.compile(r"(20\d\d-\d\d-\d\d)")
PREV_RE = re.compile(r"\.prev\d*(?=/|\.|$)")
LEARN_RE = re.compile(r"^(q_learning|reinforce)_seed\d+\.json$")
LOG_JOB_RE = re.compile(r"-(\d{4,6})\.(out|err)$")

units = []
excluded = []
index_rows = {}
w5_rows = []
log_by_job = defaultdict(list)
log_text = {}


def jload(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except Exception as exc:  # unparsed files are recorded, not guessed
        return None, str(exc)[:160]


def rel(p):
    return os.path.relpath(p, ROOT).replace(os.sep, "/")


def tag_of(r):
    return "3dec" if r.startswith("results/") else "4dec"


def labels_in(*values):
    text = " ".join(v for v in values if isinstance(v, str))
    return sorted({w for w in LABEL_WORDS if re.search(r"\b%s\b" % w, text)})


def job_of(r):
    for part in reversed(r.split("/")):
        m = JOB_RE.search(part)
        if m:
            return m.group(1)
    return None


def date_of(r):
    m = DATE_RE.search(r)
    return m.group(1) if m else None


def milestone_of(r):
    p = r.split("/")
    if p[0] == "results" and len(p) > 1:
        n = p[1]
        if n.startswith(("w3", "diag", "_w3")):
            return "W3"
        if n.startswith("w4"):
            return "W4"
        if n.startswith("w5"):
            return "W5"
        return None
    if r.startswith("results_2026-12-04/w6_corpus"):
        return "W6"
    if len(p) > 2 and p[1] == "outputs":
        n = p[2]
        if n.startswith(("w3rc", "w3_rootcause")):
            return "W3"
        if n.startswith("hpc_checks"):
            return "tests"
        if n.startswith("ui_checks"):
            return "UI"
        if n in ("w4", "w5", "w6"):
            return n.upper()
        if n == "learn":
            return "RL_crash" if len(p) > 3 and p[3].startswith("crash") else "RL_strategy"
        if n == "bridge":
            return "W9_bridge"
        if n == "w7":
            return "W7"
    return None


def is_changed(r):
    return any(r.startswith("results_2026-12-04/" + c) or ("results_2026-12-04/" + c).startswith(r + "/")
               for c in CHANGED_AFTER_COPY) or any(r == "results_2026-12-04/" + c for c in CHANGED_AFTER_COPY)


def scalars(d, limit=15):
    out = {}
    for k, v in d.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
            if len(out) >= limit:
                break
    return out


def find_one(dirpath, name):
    for dp, _, fn in os.walk(dirpath):
        if name in fn:
            return os.path.join(dp, name)
    return None


def new_unit(**kw):
    u = dict(id=None, milestone=None, kind=None, engine=None, track=None, seed=None, cars=None,
             damage=None, config_hash=None, job=None, date=None, status="complete", labels=[],
             metrics={}, sources=[], link=None, _abs=None)
    u.update(kw)
    units.append(u)
    return u


def status_from_name(r):
    if ".preempted" in r:
        return "failed"
    if ".partial" in r or "w6-" in r and r.endswith(".partial"):
        return "partial"
    if PREV_RE.search(r):
        return "old_config"
    return None


def load_logs():
    d = os.path.join(ROOT, "results_2026-12-04", "logs")
    if not os.path.isdir(d):
        return
    for f in os.listdir(d):
        m = LOG_JOB_RE.search(f)
        if m:
            log_by_job[m.group(1)].append(rel(os.path.join(d, f)))
        log_text[rel(os.path.join(d, f))] = open(os.path.join(d, f), encoding="utf-8", errors="replace").read()


ERROR_RE = re.compile(r"Traceback|\bERROR\b|\berror\b|exit [1-9]\d*\b")


def w6_status(d, rid, r, race_json):
    """partial / complete / failed (only on error evidence) / in_progress (recent, empty) / no_output."""
    if ".partial" in r:
        return "partial"
    if race_json:
        return "complete"
    stdout = os.path.join(d, "race_export.stdout.txt")
    text = open(stdout, encoding="utf-8", errors="replace").read() if os.path.isfile(stdout) else ""
    logs_hit = [p for p, t in log_text.items() if rid in t and ERROR_RE.search(t)]
    if ERROR_RE.search(text) or logs_hit:
        return "failed"
    recent = time.time() - os.stat(d).st_mtime < 12 * 3600
    return "in_progress" if recent else "no_output"


def load_index_rows(all_files):
    for f in all_files:
        if os.path.basename(f) == "index.jsonl" and "/outputs/w6/" in "/" + rel(f) or "w6_corpus" in f and os.path.basename(f) == "index.jsonl":
            with open(f, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(row, dict) and row.get("run_id"):
                        index_rows.setdefault(row["run_id"], row)


# ---------- race units (run export folders and standalone gate verdicts) ----------

def build_race(dirpath, verdict_files, id_hint=None):
    r = rel(dirpath)
    man = {}
    if os.path.isfile(os.path.join(dirpath, "manifest.json")):
        man, _ = jload(os.path.join(dirpath, "manifest.json"))
        man = man or {}
    race_json = find_one(dirpath, "race.json")
    rj = (jload(race_json)[0] or {}) if race_json else {}
    rr_path = find_one(dirpath, "run_request.json")
    rr = (jload(rr_path)[0] or {}) if rr_path else {}
    replay = man.get("replay") or {}
    inputs = replay.get("inputs") or {}
    prov = man.get("provenance") or {}
    origin = prov.get("origin") if isinstance(prov, dict) else None
    ids = [man.get("race_id"), (man.get("run_linkage") or {}).get("run_id"), rr.get("run_id"), id_hint,
           os.path.basename(dirpath)]
    rid = next(x for x in ids if x)
    milestone = milestone_of(r)
    metrics = {}
    labels = labels_in(prov.get("label") if isinstance(prov, dict) else None, origin)
    verdict_rels = []
    checks_all = []
    for vf in verdict_files:
        v, err = jload(vf)
        verdict_rels.append(rel(vf))
        if v is None:
            metrics.setdefault("verdict_parse_errors", []).append(rel(vf))
            continue
        labels = sorted(set(labels) | set(labels_in(v.get("origin"))))
        metrics.setdefault("verdicts", []).append({"file": rel(vf), "verdict": v.get("verdict")})
        for c in v.get("checks") or []:
            if isinstance(c, dict):
                checks_all.append("%s:%s" % (c.get("id"), c.get("status")))
    if checks_all:
        metrics["checks"] = checks_all
    if replay:
        metrics["finished"] = replay.get("finished")
        metrics["sim_end_time_s"] = replay.get("sim_end_time_s")
        metrics["laps"] = inputs.get("laps", rr.get("laps"))
    if rj:
        metrics["final_order"] = rj.get("final_order")
        metrics["retired_codes"] = [c.get("code") for c in rj.get("cars") or [] if isinstance(c, dict) and c.get("retired")]
    rep = find_one(dirpath, "repair_report.json")
    if rep:
        metrics["repair_summary"] = (jload(rep)[0] or {}).get("summary")
    bf = find_one(dirpath, "blue_flag_report.json")
    if bf:
        metrics["blue_flag_stats"] = (jload(bf)[0] or {}).get("stats")
    if man:
        metrics["config_hashes"] = man.get("config_hashes")
    status = status_from_name(r)
    if status is None:
        if not man and not rj and not verdict_files:
            status = "failed"
        elif replay.get("finished") is False:
            status = "partial"
        else:
            status = "complete"
    if is_changed(r):
        metrics["changed_after_copy"] = True
    track = man.get("track_id") or inputs.get("track") or rr.get("circuit")
    cars = inputs.get("cars", rr.get("cars"))
    if cars is None and rj.get("cars"):
        cars = len(rj["cars"])
    job = job_of(r)
    sources = [r] + verdict_rels + log_by_job.get(job, []) if job else [r] + verdict_rels
    return new_unit(
        id=rid, milestone=milestone, kind="race",
        engine={"world": "World", "lab": "Lab"}.get(str(origin).lower()) if origin else None,
        track=track, seed=man.get("seed", inputs.get("seed", rr.get("seed"))), cars=cars,
        damage=inputs.get("damage", rr.get("damage")), config_hash=(man.get("world_manifest_hash") or {}).get("hash"),
        job=job, date=date_of(r), status=status, labels=labels, metrics=metrics,
        sources=sources, link=r, _abs=dirpath,
    )


# ---------- main collection ----------

def main():
    scan = [os.path.join(ROOT, "results"), os.path.join(ROOT, "results_2026-12-04", "outputs"),
            os.path.join(ROOT, "results_2026-12-04", "w6_corpus")]
    all_files = []
    for base in scan:
        for dp, _, fn in os.walk(base):
            for f in fn:
                all_files.append(os.path.join(dp, f))
    all_files = [f for f in all_files if os.path.basename(f) != ".DS_Store"]
    load_logs()
    load_index_rows(all_files)

    claimed = set()
    dirs = {os.path.dirname(f) for f in all_files}

    # A. W6 run folders
    w6_dirs = [d for d in dirs if W6_RUN_RE.match(os.path.basename(d))]
    for d in sorted(w6_dirs):
        for f in all_files:
            if f.startswith(d + os.sep):
                claimed.add(f)
        rid = os.path.basename(d)
        rr_path = find_one(d, "run_request.json")
        rr = (jload(rr_path)[0] or {}) if rr_path else {}
        row = index_rows.get(rid, {})
        race_json = find_one(d, "race.json")
        r = rel(d)
        status = w6_status(d, rid, r, race_json)
        u = build_race(d, [], id_hint=rid)
        u.update(milestone="W6", id=rid, status=status, track=rr.get("circuit") or row.get("circuit"),
                 seed=rr.get("seed", row.get("seed")), cars=rr.get("cars", (row.get("cell") or {}).get("cars")),
                 damage=rr.get("damage"), job=job_of(r) or None, date=date_of(r))
        u["metrics"].update({"cell": rr.get("cell") or row.get("cell"), "unstable": row.get("unstable"),
                             "status_as_stated": row.get("status"), "circuit": u["track"]})
        if "w6_index_row" not in u["metrics"]:
            u["metrics"]["w6_index_row"] = bool(row)
        u["sources"] = [r] + log_by_job.get(job_of(r), []) if job_of(r) else [r]

    # B. run folders with manifest.json (skip nested ones inside an already-claimed folder)
    manifest_dirs = sorted(d for d in dirs if os.path.isfile(os.path.join(d, "manifest.json")))
    race_dirs = {}
    for d in manifest_dirs:
        if any(f.startswith(d + os.sep) for f in claimed):
            continue
        if any(d.startswith(o + os.sep) for o in manifest_dirs if o != d and o not in race_dirs):
            continue
        race_dirs[d] = True
        for f in all_files:
            if f.startswith(d + os.sep):
                claimed.add(f)

    # C. preempted folders (no manifest)
    preempted = [d for d in dirs if ".preempted" in os.path.basename(d) and d not in race_dirs]
    for d in sorted(preempted):
        for f in all_files:
            if f.startswith(d + os.sep):
                claimed.add(f)

    # D. gate verdicts attach to their folder, else stand alone
    verdicts_for = defaultdict(list)
    loose_verdicts = []
    for f in all_files:
        name = os.path.basename(f)
        if f in claimed or ".verdict" not in name or not name.endswith(".json"):
            continue
        base = name.split(".verdict")[0]
        target = os.path.join(os.path.dirname(f), base)
        if target in race_dirs or target in preempted:
            verdicts_for[target].append(f)
        else:
            loose_verdicts.append((f, base))
        claimed.add(f)

    for d in sorted(race_dirs):
        build_race(d, sorted(verdicts_for.get(d, [])))
    for d in sorted(preempted):
        u = build_race(d, sorted(verdicts_for.get(d, [])))
        u["status"] = "failed"
    for f, base in loose_verdicts:
        build_race(os.path.dirname(f), [f], id_hint=base)
        units[-1]["_abs"] = f
        units[-1]["link"] = rel(f)
        units[-1]["sources"] = [rel(f)]
        units[-1]["milestone"] = milestone_of(rel(f))

    # E. test summaries (pytest text and hpc / ui summary.txt)
    for f in sorted(all_files):
        if f in claimed:
            continue
        r = rel(f)
        name = os.path.basename(f)
        is_test = name.startswith("pytest") and name.endswith(".txt") or (
            name == "summary.txt" and milestone_of(r) in ("tests", "UI"))
        if not is_test:
            continue
        claimed.add(f)
        text = open(f, encoding="utf-8", errors="replace").read()
        tail = "\n".join(text.splitlines()[-12:])
        passed = failed = None
        m = re.findall(r"(\d+) passed", tail)
        if m:
            passed = int(m[-1])
        m = re.findall(r"(\d+) failed", tail)
        if m:
            failed = int(m[-1])
        exits = [ln.strip() for ln in text.splitlines() if re.search(r"\bexit \d+\b", ln)][:12]
        summary_line = [ln.strip() for ln in text.splitlines() if re.search(r"(passed|failed)", ln)][-1:] or [None]
        job = job_of(r)
        sources = [r] + log_by_job.get(job, []) if job else [r]
        xmls = [rel(os.path.join(os.path.dirname(f), x)) for x in os.listdir(os.path.dirname(f)) if x.endswith(".xml")]
        sources += xmls
        new_unit(id=r, milestone=milestone_of(r) or "unparsed", kind="test_run",
                 job=job, date=date_of(r), status="complete",
                 metrics={"suite": r.split("/")[-2] + "/" + name if "/" in r else name, "passed": passed,
                          "failed": failed, "summary_line": summary_line[0], "exit_lines": exits},
                 sources=sources, link=r, _abs=f)

    # F. RL training runs
    for f in sorted(all_files):
        if f in claimed or not LEARN_RE.match(os.path.basename(f)):
            continue
        claimed.add(f)
        r = rel(f)
        d, err = jload(f)
        if d is None:
            new_unit(id=r, milestone="unparsed", kind="unparsed", link=r, _abs=f, sources=[r],
                     metrics={"parse_error": err})
            continue
        folder = r.split("/")[-3] if r.count("/") >= 3 else ""
        new_unit(id="%s:%s" % (folder, os.path.basename(f)[:-5]),
                 milestone="RL_crash" if "crash" in r else "RL_strategy", kind="training_run",
                 seed=d.get("agent_seed"), job=job_of(r), date=date_of(r),
                 labels=labels_in(d.get("label")), status="complete",
                 metrics={"agent": d.get("agent"), "episodes": d.get("episodes"),
                          "n_heldout": d.get("n_heldout"),
                          "regret_vs_oracle_s": d.get("regret_vs_oracle_s"),
                          "win_rate_vs_half_distance": d.get("win_rate_vs_half_distance"),
                          "agent_legal_rate": d.get("agent_legal_rate"),
                          "held_out_mean_cost_s": d.get("held_out_mean_cost_s")},
                 sources=[r], link=r, _abs=f)

    # G. solver runs (W5 files with a runs list, or single-run files)
    for f in sorted(all_files):
        if f in claimed or not f.endswith(".json"):
            continue
        r = rel(f)
        if milestone_of(r) != "W5":
            continue
        d, err = jload(f)
        if not isinstance(d, dict):
            continue
        runs = d.get("runs") if isinstance(d.get("runs"), list) else None
        if runs is None and ("ocp_lap_s" in d or "K" in d):
            runs = [d]
        if runs is None:
            continue
        claimed.add(f)
        tag = d.get("tag") or os.path.basename(f)[:-5]
        for run in runs:
            if not isinstance(run, dict):
                continue
            if "verifier_lap_ds1_s" in run:
                vl, vf = run.get("verifier_lap_ds1_s"), "verifier_lap_ds1_s"
            elif "verifier_lap_ds2_s" in run:
                vl, vf = run.get("verifier_lap_ds2_s"), "verifier_lap_ds2_s"
            else:
                vl, vf = None, None
            w5_rows.append({
                "tag": tag, "K": run.get("K"), "ds": run.get("ds_requested_m", run.get("ds_m")),
                "ocp_lap": run.get("ocp_lap_s"), "verifier_lap": vl, "verifier_lap_field": vf,
                "margin": run.get("boundary_full_car_margin_min_m"),
                "util": run.get("lateral_utilisation_fine_verifier_profile", run.get("ocp_max_lateral_util")),
                "feasible": run.get("feasible"), "ipopt": run.get("ipopt"),
                "status": run.get("status"), "source": r,
            })
        new_unit(id=tag, milestone="W5", kind="solver_run", job=job_of(r), date=date_of(r),
                 labels=labels_in(d.get("label"), d.get("study")),
                 status="partial" if (d.get("in_progress") or status_from_name(r) == "partial") else
                 (status_from_name(r) or "complete"),
                 metrics={"study_id": d.get("study_id"), "n_runs": len(runs),
                          "in_progress": d.get("in_progress") is not None},
                 sources=[r], link=r, _abs=f)

    # H. leftover JSON: file groups per folder (diagnostic), unparsed where unreadable
    leftovers = defaultdict(list)
    for f in sorted(all_files):
        if f in claimed:
            continue
        r = rel(f)
        if f.endswith(".py") or "diag_tools" in r.split("/"):
            excluded.append(r)
            continue
        if not f.endswith((".json", ".jsonl")):
            continue
        ms = milestone_of(r)
        if f.endswith(".jsonl"):
            excluded.append(r)  # plan / shard inputs, not results
            continue
        d, err = jload(f)
        if d is None:
            new_unit(id=r, milestone=ms or "unparsed", kind="unparsed", link=r, _abs=f, sources=[r],
                     status=None, metrics={"parse_error": err})
            continue
        leftovers[(os.path.dirname(f), ms or "unparsed")].append((f, d))
    for (d, ms), items in sorted(leftovers.items()):
        r = rel(d)
        first = items[0][1] if isinstance(items[0][1], dict) else {}
        new_unit(id=r, milestone=ms, kind="diagnostic", job=job_of(r), date=date_of(r),
                 labels=labels_in(first.get("label"), first.get("origin")),
                 status=status_from_name(r) or "complete",
                 metrics={"files": sorted(os.path.basename(f) for f, _ in items)[:40],
                          "n_files": len(items), "scalars": scalars(first)},
                 sources=[r], link=r, _abs=d)


if __name__ == "__main__":
    main()
    # merge duplicates across the two copies (same milestone, kind and id)
    merged = {}
    final = []
    for u in units:
        if u["kind"] in ("race", "training_run", "solver_run") and u["id"]:
            key = (u["milestone"], u["kind"], u["id"])
            if key in merged:
                base = merged[key]
                for s in u["sources"]:
                    if s not in base["sources"]:
                        base["sources"].append(s)
                base["metrics"]["duplicate_of_sources"] = sorted(set(base["metrics"].get("duplicate_of_sources", []) + [u["link"]]))
                continue
            merged[key] = u
        final.append(u)
    units[:] = final
    for u in units:
        u["_tag"] = tag_of(u["link"] or u["sources"][0])
        if u["milestone"] is None:
            u["milestone"] = "unparsed"
        if u["status"] is None and u["kind"] != "unparsed":
            u["status"] = "complete"

    marker = os.path.join(OUT, ".results_catalog_generated")
    if os.path.isdir(OUT):
        if os.path.isfile(marker):
            generated = {"catalog.json", "catalog.html", "README.txt", "tables", "by_milestone", ".results_catalog_generated"}
            extras = set(os.listdir(OUT)) - generated
            table_dir = os.path.join(OUT, "tables")
            table_names = {"w3_races.csv", "w4_circuits.csv", "w5_runs.csv", "w6_races.csv", "rl_strategy.csv", "tests.csv", "unparsed.csv"}
            if os.path.isdir(table_dir):
                extras.update("tables/" + name for name in set(os.listdir(table_dir)) - table_names)
            milestone_dir = os.path.join(OUT, "by_milestone")
            if os.path.isdir(milestone_dir):
                for directory, subdirs, files in os.walk(milestone_dir):
                    # The first-level directories are generated milestone buckets;
                    # beneath them every entry should be a source symlink.
                    if directory != milestone_dir:
                        extras.update(os.path.relpath(os.path.join(directory, name), OUT)
                                      for name in subdirs if not os.path.islink(os.path.join(directory, name)))
                    extras.update(os.path.relpath(os.path.join(directory, name), OUT)
                                  for name in files if not os.path.islink(os.path.join(directory, name)))
            if extras:
                raise SystemExit("refusing to replace generated catalog containing other files: " + ", ".join(sorted(extras)))
            shutil.rmtree(OUT)
        elif os.listdir(OUT):
            raise SystemExit("refusing to replace an output directory not marked as generated by this script")
        else:
            os.rmdir(OUT)
    os.makedirs(os.path.join(OUT, "tables"))
    os.makedirs(os.path.join(OUT, "by_milestone"))

    counts = Counter(u["milestone"] for u in units)
    kinds = Counter((u["milestone"], u["kind"]) for u in units)
    milestone_summary = {
        milestone: {
            "entries": counts.get(milestone, 0),
            "by_kind": {kind: kinds[(milestone, kind)] for mm, kind in sorted(kinds) if mm == milestone},
        }
        for milestone in MILESTONE_ORDER
    }

    # catalog.json
    entries = []
    for u in sorted(units, key=lambda x: (MILESTONE_ORDER.index(x["milestone"]) if x["milestone"] in MILESTONE_ORDER else 99, x["kind"], str(x["id"]))):
        entries.append({k: u[k] for k in ("id", "milestone", "kind", "engine", "track", "seed", "cars", "damage",
                                           "config_hash", "job", "date", "status", "labels", "metrics", "sources", "link")})
    with open(os.path.join(OUT, "catalog.json"), "w", encoding="utf-8") as fh:
        json.dump({"root": "results_catalog_input", "milestones": milestone_summary, "entries": entries}, fh, indent=1, sort_keys=True)

    # per-milestone symlinks (relative)
    used = defaultdict(set)
    for u in units:
        if not u["link"]:
            continue
        mdir = os.path.join(OUT, "by_milestone", u["milestone"])
        os.makedirs(mdir, exist_ok=True)
        base = "%s__%s" % (u["_tag"], os.path.basename(u["link"].rstrip("/")))
        name, n = base, 2
        while name in used[u["milestone"]]:
            name, n = "%s__%d" % (base, n), n + 1
        used[u["milestone"]].add(name)
        target = os.path.join(ROOT, u["link"])
        os.symlink(os.path.relpath(target, mdir), os.path.join(mdir, name))

    # tables
    def write_csv(name, rows, cols):
        with open(os.path.join(OUT, "tables", name), "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for row in rows:
                w.writerow(row)
        return rows

    def join(v):
        return "" if v is None else ("; ".join(str(x) for x in v) if isinstance(v, list) else str(v))

    tables = {}
    tables["w3_races.csv"] = write_csv("w3_races.csv", [
        {"run_id": u["id"], "track": u["track"], "seed": u["seed"], "cars": u["cars"], "damage": u["damage"],
         "status": u["status"], "verdict": join([v["verdict"] for v in u["metrics"].get("verdicts", [])]),
         "finished": u["metrics"].get("finished"), "retired_codes": join(u["metrics"].get("retired_codes")),
         "labels": join(u["labels"]), "source": u["link"]}
        for u in units if u["milestone"] == "W3" and u["kind"] == "race"],
        ["run_id", "track", "seed", "cars", "damage", "status", "verdict", "finished", "retired_codes", "labels", "source"])
    tables["w6_races.csv"] = write_csv("w6_races.csv", [
        {"run_id": u["id"], "circuit": u["track"], "seed": u["seed"], "cars": u["cars"], "damage": u["damage"],
         "cell": json.dumps(u["metrics"].get("cell"), sort_keys=True),
         "n_retired": "" if u["metrics"].get("retired_codes") is None else len(u["metrics"]["retired_codes"]),
         "unstable": u["metrics"].get("unstable"), "status": u["status"], "source": u["link"]}
        for u in units if u["milestone"] == "W6" and u["kind"] == "race"],
        ["run_id", "circuit", "seed", "cars", "damage", "cell", "n_retired", "unstable", "status", "source"])
    tables["w5_runs.csv"] = write_csv("w5_runs.csv", w5_rows,
        ["tag", "K", "ds", "ocp_lap", "verifier_lap", "verifier_lap_field", "margin", "util", "feasible", "ipopt", "status", "source"])
    rl_rows = []
    for u in units:
        if u["kind"] == "training_run":
            reg = u["metrics"].get("regret_vs_oracle_s") or {}
            rl_rows.append({"agent": u["metrics"].get("agent"), "episodes": u["metrics"].get("episodes"),
                            "regret": reg.get("mean") if isinstance(reg, dict) else None,
                            "regret_ci95": join(reg.get("ci95")) if isinstance(reg, dict) else None,
                            "win_rate": u["metrics"].get("win_rate_vs_half_distance"),
                            "legal_rate": u["metrics"].get("agent_legal_rate"), "run_id": u["id"],
                            "milestone": u["milestone"], "source": u["link"]})
    tables["rl_strategy.csv"] = write_csv("rl_strategy.csv", rl_rows,
        ["agent", "episodes", "regret", "regret_ci95", "win_rate", "legal_rate", "run_id", "milestone", "source"])
    tables["tests.csv"] = write_csv("tests.csv", [
        {"suite": u["metrics"].get("suite"), "passed": u["metrics"].get("passed"), "failed": u["metrics"].get("failed"),
         "job": u["job"], "milestone": u["milestone"], "status": u["status"], "source": u["link"]}
        for u in units if u["kind"] == "test_run"],
        ["suite", "passed", "failed", "job", "milestone", "status", "source"])
    tables["w4_circuits.csv"] = write_csv("w4_circuits.csv", [
        {"circuit": u["track"], "car": re.sub(r"\.prev\d*$", "", os.path.basename(u["link"])).split("_", 1)[-1]
         if u["link"] else None, "race_id": u["id"], "status": u["status"],
         "finished": u["metrics"].get("finished"), "verdict": join([v["verdict"] for v in u["metrics"].get("verdicts", [])]),
         "source": u["link"]}
        for u in units if u["milestone"] == "W4" and u["kind"] == "race"],
        ["circuit", "car", "race_id", "status", "finished", "verdict", "source"])

    # unparsed + excluded lists
    write_csv("unparsed.csv", [{"path": u["link"], "milestone": u["milestone"], "reason": join(u["metrics"].get("parse_error"))}
                               for u in units if u["kind"] == "unparsed"], ["path", "milestone", "reason"])

    # catalog.html (static, inline CSS, no scripts)
    def cell(v, src):
        s = "" if v is None else html.escape(str(v) if not isinstance(v, list) else "; ".join(map(str, v)))
        if v is None or v == "":
            return "<td></td>"
        return '<td title="source: %s">%s</td>' % (html.escape(src or ""), s)

    def table_html(title, fname):
        with open(os.path.join(OUT, "tables", fname), encoding="utf-8") as fh:
            rd = list(csv.DictReader(fh))
        cols = list(rd[0].keys()) if rd else []
        head = "".join("<th>%s</th>" % html.escape(c) for c in cols)
        body = []
        for row in rd:
            src = row.get("source") or ""
            cells = []
            for c in cols:
                if c == "source":
                    target = os.path.relpath(os.path.join(ROOT, src), OUT).replace(os.sep, "/") if src else ""
                    cells.append('<td><a href="%s">%s</a></td>' % (html.escape(quote(target, safe="/._-")), html.escape(src)) if src else "<td></td>")
                else:
                    cells.append(cell(row.get(c), src))
            body.append("<tr>%s</tr>" % "".join(cells))
        return "<h3>%s <small>(%s)</small></h3><div class=\"wrap\"><table><tr>%s</tr>%s</table></div>" % (
            html.escape(title), fname, head, "".join(body))

    srows = "".join("<tr><td>%s</td><td>%d</td><td>%s</td></tr>" % (
        html.escape(m), counts.get(m, 0),
        html.escape(", ".join("%s %d" % (k, v) for (mm, k), v in sorted(kinds.items()) if mm == m)))
        for m in MILESTONE_ORDER)
    sections = "".join(table_html(t, f) for t, f in [
        ("W3 races", "w3_races.csv"), ("W4 circuits", "w4_circuits.csv"), ("W5 runs", "w5_runs.csv"),
        ("W6 races", "w6_races.csv"), ("RL strategy", "rl_strategy.csv"), ("Tests", "tests.csv"),
        ("Unparsed", "unparsed.csv")])
    page = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Parc Ferme results catalog</title>
<style>
:root{--bg:#f7f7f5;--fg:#1d1d1b;--mut:#66665f;--line:#d9d9d2;--acc:#2f5d8a}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#161615;--fg:#ececE6;--mut:#9a9a92;--line:#3a3a36;--acc:#8fb4da}}
:root[data-theme="dark"]{--bg:#161615;--fg:#ececE6;--mut:#9a9a92;--line:#3a3a36;--acc:#8fb4da}
body{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:16px}
h1{font-size:20px} h3{font-size:15px;margin:22px 0 6px;color:var(--acc)}
.wrap{overflow-x:auto} table{border-collapse:collapse;font-size:12px}
th,td{border:1px solid var(--line);padding:3px 6px;text-align:left;white-space:nowrap}
th{background:var(--line)} a{color:var(--acc)} small{color:var(--mut)} p{color:var(--mut)}
</style></head><body>
<h1>Parc Ferme results catalog</h1>
<p>Every number is copied from the source file in its row (hover, or see the source column). Nothing is computed beyond counts.</p>
<h3>Milestones</h3>
<div class="wrap"><table><tr><th>milestone</th><th>entries</th><th>by kind</th></tr>%s</table></div>
%s
</body></html>""" % (srows, sections)
    with open(os.path.join(OUT, "catalog.html"), "w", encoding="utf-8") as fh:
        fh.write(page)

    readme = """catalog/ is generated, additive and read-only input for browsing. Nothing in results/ or results_2026-12-04/ is changed.
catalog.json        one entry per run, race export, solver file group, training run, test summary or diagnostic group.
tables/*.csv        per-milestone tables (w3_races, w4_circuits, w5_runs, w6_races, rl_strategy, tests, unparsed); each row has a source column.
by_milestone/<M>/   RELATIVE symlinks to the source folders or files, prefixed 3dec__ (results/) or 4dec__ (results_2026-12-04/).
catalog.html        static page: milestone counts, each table, and links to the sources (inline CSS, no scripts).
Status: complete / partial / old_config / failed, from folder names and file contents. Gate PASS/FAIL is kept in metrics, not in status.
Metrics are copied from files. n_retired counts the per-car retired flags in race.json (blank when there is no race.json).
W6 status: failed only on error evidence (stdout or logs); no export and recent folder = in_progress; otherwise no_output.
Regenerate (from the Mac, ~/Desktop/f1_hpc_results_2026-12-03/):
  1. rsync results/ and results_2026-12-04/ (no raw_traces.tar.gz) to HPC /scratch/parth.rait.pg26/results_catalog_input/
  2. copy ~/Desktop/f1/scripts/results_catalog.py to the HPC and run:
     $HOME/envs/parc-full/bin/python results_catalog.py /scratch/parth.rait.pg26/results_catalog_input ~/f1/outputs/catalog
     (or omit OUTPUT_DIR to write INPUT_ROOT/catalog/ as before).
  3. Catalog source links are relative symlinks; keep the source tree and catalog on the HPC where they resolve.
"""
    with open(os.path.join(OUT, "README.txt"), "w", encoding="utf-8") as fh:
        fh.write(readme)

    with open(marker, "w", encoding="utf-8") as fh:
        fh.write("Generated by scripts/results_catalog.py. Safe for this script to replace.\n")

    print("units", len(units))
    for m in MILESTONE_ORDER:
        if counts.get(m):
            print("  %s %d" % (m, counts[m]))
    print("tables", {k: len(v) for k, v in tables.items()})
    print("unparsed", sum(1 for u in units if u["kind"] == "unparsed"), "excluded", len(excluded))
