"""Little's Law load table for the API (PLAN_TRACK_A.md Task A7).

Closed-loop users (no think time) send a fixed mix of requests to the API for a fixed time, at 1, 2
and 4 users. For each level the table gives the arrival rate (lambda, completed requests per
second), the mean time in system (W, seconds from send to the last byte) and L = lambda * W, the
mean number of requests in the system. Little's Law says L equals the number of users; the column
`L / users` is the check on the measurement (near 1.00), not a result about the API.

Start: with no `--url` the app starts in this process (uvicorn on 127.0.0.1, a free port); with
`--url` it runs against that server. Nothing leaves localhost. Writes reports/load_test.md.

    uv run --extra track-a python scripts/load_test.py [--duration 20] [--users 1 2 4]
        [--url http://127.0.0.1:8000] [--out reports/load_test.md]
"""

from __future__ import annotations

import argparse
import http.client
import itertools
import json
import socket
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RACE = "2024_monza"
# (label, method, path, body). The cut moves so state requests are not all one cache hit; the
# what-if is the heavy call (a fit and a Monte Carlo run on the backend).
MIX = [
    ("GET /health", "GET", "/health", None),
    ("GET /api/races", "GET", "/api/races", None),
    *[
        ("GET /api/race/state", "GET", f"/api/race/state?race_id={RACE}&cut_lap={c}", None)
        for c in (10, 20, 30, 40)
    ],
    (
        "POST /api/what-if",
        "POST",
        "/api/what-if",
        {
            "race_id": RACE,
            "driver": "NOR",
            "cut_lap": 25,
            "alt_pit_lap": 30,
            "alt_compound": "HARD",
            "n_runs": 100,
        },
    ),
    (
        "POST /api/decision-audit",
        "POST",
        "/api/decision-audit",
        {"race_id": RACE, "driver": "LEC", "decision_lap": 20, "view_lap": 30},
    ),
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_in_process() -> tuple[str, object]:
    import uvicorn

    from parc.api.app import create_app

    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True).start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "/health", timeout=1).read()
            return url, server
        except OSError:
            time.sleep(0.1)
    raise SystemExit("the in-process app did not start")


def call(base: str, method: str, path: str, body: dict | None) -> int:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            r.read()
            return r.status
    except urllib.error.HTTPError as e:
        e.read()
        return e.code
    except (OSError, http.client.HTTPException):  # URLError, timeouts and resets are OSErrors
        return 0  # no response at all: an error row, it must not kill the user thread


def run_level(base: str, users: int, duration: float) -> dict:
    """`users` closed-loop clients for `duration` seconds; every request is timed."""
    samples: list[tuple[str, float, int]] = []
    lock = threading.Lock()
    stop = time.perf_counter() + duration
    counter = itertools.count()

    def user() -> None:
        while time.perf_counter() < stop:
            label, method, path, body = MIX[next(counter) % len(MIX)]
            t0 = time.perf_counter()
            status = call(base, method, path, body)
            dt = time.perf_counter() - t0
            with lock:
                samples.append((label, dt, status))

    t_start = time.perf_counter()
    threads = [threading.Thread(target=user) for _ in range(users)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.perf_counter() - t_start
    times = sorted(dt for _, dt, _ in samples)
    n = len(times)
    lam = n / wall
    w = statistics.fmean(times)
    by_label: dict[str, list[float]] = {}
    for label, dt, _ in samples:
        by_label.setdefault(label, []).append(dt)
    return {
        "users": users,
        "requests": n,
        "errors": sum(1 for _, _, s in samples if s >= 500 or s == 0),
        "refused_4xx": sum(1 for _, _, s in samples if 400 <= s < 500),
        "wall_s": wall,
        "lambda": lam,
        "w_s": w,
        "p95_s": times[min(n - 1, int(0.95 * n))],
        "L": lam * w,
        "by_label": {k: (len(v), statistics.fmean(v), max(v)) for k, v in sorted(by_label.items())},
    }


def render(rows: list[dict], base: str, duration: float) -> str:
    out = [
        "# Load test: Little's Law table",
        "",
        f"Server: `{base}` (localhost only). {duration:g} s per level, closed-loop users with no "
        f"think time, request mix of {len(MIX)} calls on `{RACE}` repeated in order "
        "(health, race list, four race states, one what-if with 100 runs, one decision audit).",
        "",
        "lambda = completed requests per second. W = mean time in system (send to last byte). "
        "L = lambda x W. Little's Law gives L = users, so `L / users` near 1.00 is the check that "
        "the measurement is sound; it is not a property of the API. Users stop sending at the "
        "deadline and the wall time includes the drain of requests still in flight, so with slow "
        "calls and few requests L / users falls below 1 (users idle while the last calls finish). "
        "Errors are HTTP 5xx and requests that got no response (connection error, timeout); refused 4xx are valid refusals counted separately.",
        "",
        "| users | requests | lambda (req/s) | W mean (s) | W p95 (s) | L = lambda x W | L / users "
        "| 5xx | 4xx |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        out.append(
            f"| {r['users']} | {r['requests']} | {r['lambda']:.2f} | {r['w_s']:.3f} | "
            f"{r['p95_s']:.3f} | {r['L']:.2f} | {r['L'] / r['users']:.2f} | {r['errors']} | "
            f"{r['refused_4xx']} |"
        )
    out += ["", "## Mean and worst time per call", ""]
    out += ["| call | " + " | ".join(f"{r['users']} user(s)" for r in rows) + " |"]
    out += ["|---|" + "---:|" * len(rows)]
    for label in rows[0]["by_label"]:
        cells = []
        for r in rows:
            n, mean, worst = r["by_label"].get(label, (0, 0.0, 0.0))
            cells.append(f"{mean * 1000:.0f} ms mean, {worst * 1000:.0f} ms max (n={n})")
        out.append(f"| {label} | " + " | ".join(cells) + " |")
    out += [
        "",
        "The API serialises cache misses behind one lock (`parc.api.app`), so with more users the "
        "heavy calls queue: expect W to grow while lambda stays near flat. This is a single "
        "process on one machine; it says nothing about other hardware.",
        "",
    ]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--url", help="an already running server; default: start the app in-process")
    p.add_argument("--duration", type=float, default=20.0, help="seconds per level")
    p.add_argument("--users", type=int, nargs="+", default=[1, 2, 4])
    p.add_argument("--out", default=str(ROOT / "reports" / "load_test.md"))
    a = p.parse_args()
    server = None
    if a.url:
        base = a.url.rstrip("/")
        if not base.startswith(("http://127.0.0.1", "http://localhost")):
            raise SystemExit("the load test talks to localhost only")
    else:
        base, server = start_in_process()
    try:
        for _label, method, path, body in MIX:  # warm-up: one pass, not measured
            call(base, method, path, body)
        rows = []
        for n in a.users:
            rows.append(run_level(base, n, a.duration))
            print(
                f"users={n}: {rows[-1]['requests']} requests, lambda={rows[-1]['lambda']:.2f}/s, "
                f"W={rows[-1]['w_s']:.3f}s, L={rows[-1]['L']:.2f}",
                flush=True,
            )
    finally:
        if server is not None:
            server.should_exit = True
    text = render(rows, base, a.duration)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}")
    return 1 if any(r["errors"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
