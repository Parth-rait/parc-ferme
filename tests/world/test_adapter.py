"""WorldEngineAdapter: allowlist, no shell, hosted content off, timeout, logs, one real smoke run."""

import dataclasses
import os
import subprocess
import sys
from pathlib import Path

import pytest

from parc.world.adapter import (
    InvalidArgumentError,
    UnknownCommandError,
    WorldEngineAdapter,
    WorldRunResult,
)

GOOD = {
    "track": "rwanda_official_short",
    "car": "f12026-car",
    "laps": 1,
    "cars": 1,
    "seed": 1,
    "damage": "off",
}


class _Fake:
    """Stands in for Popen and records how it was called."""

    calls: list = []

    def __init__(self, argv, **kwargs):
        type(self).calls.append((argv, kwargs))
        self.pid = 0
        self.returncode = 0

    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0


@pytest.fixture
def fake_popen(monkeypatch):
    _Fake.calls = []
    monkeypatch.setattr(subprocess, "Popen", _Fake)
    return _Fake


@pytest.fixture
def no_process(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a process was started")

    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(os, "system", boom)


def test_unknown_command_rejected(no_process, tmp_path):
    with pytest.raises(UnknownCommandError):
        WorldEngineAdapter().run("rm_everything", {}, tmp_path, 5)


@pytest.mark.parametrize(
    "override",
    [
        {"track": "suzuka"},
        {"track": "rwanda_official; ls"},
        {"track": "a b"},
        {"track": "$(id)"},
        {"track": 3},
        {"car": "lc26"},
        {"car": "f12026-car --laps 9999"},
        {"cars": 0},
        {"cars": 13},
        {"cars": True},
        {"laps": 0},
        {"laps": True},
        {"laps": "5"},
        {"laps": 5.0},
        {"laps": 10**6},
        {"seed": -1},
        {"seed": False},
        {"seed": "1"},
        {"damage": "extreme"},
        {"damage": "off; ls"},
        {"learn": True},
        {"no-learn": False},
        {"weather": "rain"},
    ],
)
def test_bad_arguments_rejected_without_process(no_process, tmp_path, override):
    with pytest.raises(InvalidArgumentError):
        WorldEngineAdapter().run("race_headless", {**GOOD, **override}, tmp_path, 5)
    assert not (tmp_path / "logs").exists()


def test_missing_argument_rejected(no_process, tmp_path):
    args = {k: v for k, v in GOOD.items() if k != "seed"}
    with pytest.raises(InvalidArgumentError):
        WorldEngineAdapter().run("race_headless", args, tmp_path, 5)


def test_non_mapping_args_and_bad_timeout_rejected(no_process, tmp_path):
    with pytest.raises(InvalidArgumentError):
        WorldEngineAdapter().run("race_headless", ["--track", "x"], tmp_path, 5)  # type: ignore[arg-type]
    with pytest.raises(InvalidArgumentError):
        WorldEngineAdapter().run("race_headless", GOOD, tmp_path, 0)


def test_argv_no_shell_and_always_no_learn(fake_popen, tmp_path):
    result = WorldEngineAdapter().run("race_headless", GOOD, tmp_path, 5)
    ((argv, kwargs),) = fake_popen.calls
    assert isinstance(argv, list)
    assert kwargs.get("shell", False) is False
    assert "--no-learn" in argv
    assert "--learn" not in argv
    assert Path(argv[0]).name == "node"
    assert argv[1:5] == [
        "--disable-warning=THREE_CJS_DEPRECATED",
        "--import",
        "tsx",
        "scripts/race-headless.ts",
    ]
    for flag, value in [
        ("--track", "rwanda_official_short"),
        ("--car", "f12026-car"),
        ("--laps", "1"),
        ("--cars", "1"),
        ("--seed", "1"),
        ("--damage", "off"),
    ]:
        assert argv[argv.index(flag) + 1] == value
    assert not any(a in {"npm", "sh", "bash", "zsh", "-c"} for a in argv)
    assert Path(kwargs["cwd"]).name == "world"
    assert (Path(kwargs["cwd"]) / "scripts" / "race-headless.ts").is_file()
    assert result.argv == tuple(argv)


def test_environment_disables_hosted_content(fake_popen, tmp_path):
    WorldEngineAdapter().run("race_headless", GOOD, tmp_path, 5)
    env = fake_popen.calls[0][1]["env"]
    assert env["NEXT_PUBLIC_HOSTED_CONTENT"] != "1"
    assert "NEXT_PUBLIC_HOSTED_CONTENT" in env
    assert {"PATH", "HOME"} <= set(env)
    assert set(env) <= {"PATH", "HOME", "NEXT_PUBLIC_HOSTED_CONTENT", "TMPDIR", "LANG"}


def test_environment_not_inherited_from_caller(fake_popen, tmp_path, monkeypatch):
    monkeypatch.setenv("NEXT_PUBLIC_HOSTED_CONTENT", "1")
    monkeypatch.setenv("NODE_OPTIONS", "--require=/evil.js")
    WorldEngineAdapter().run("race_headless", GOOD, tmp_path, 5)
    env = fake_popen.calls[0][1]["env"]
    assert env["NEXT_PUBLIC_HOSTED_CONTENT"] != "1"
    assert "NODE_OPTIONS" not in env


def _py(code: str):
    return lambda _args, _run_dir: [sys.executable, "-c", code]


def test_timeout_kills_child_and_keeps_logs(tmp_path):
    pidfile = tmp_path / "pid"
    code = (
        "import os, sys, time\n"
        f"open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
        "print('started', flush=True)\n"
        "print('err-started', file=sys.stderr, flush=True)\n"
        "time.sleep(5)\n"
    )
    adapter = WorldEngineAdapter(commands={"sleeper": _py(code)})
    run_dir = tmp_path / "run"
    result = adapter.run("sleeper", {}, run_dir, 1.5)
    assert isinstance(result, WorldRunResult)
    assert result.status == "timed_out"
    assert result.wall_time_s < 4.5
    assert "started" in result.stdout_path.read_text()
    assert "err-started" in result.stderr_path.read_text()
    assert result.stdout_path == run_dir / "logs" / "stdout.log"
    assert result.stderr_path == run_dir / "logs" / "stderr.log"
    pid = int(pidfile.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_nonzero_exit_is_failed_with_logs(tmp_path):
    code = "import sys; print('out'); print('boom', file=sys.stderr); sys.exit(3)"
    adapter = WorldEngineAdapter(commands={"bad": _py(code)})
    result = adapter.run("bad", {}, tmp_path, 20)
    assert result.status == "failed"
    assert result.exit_code == 3
    assert "out" in result.stdout_path.read_text()
    assert "boom" in result.stderr_path.read_text()


def test_zero_exit_succeeds(tmp_path):
    adapter = WorldEngineAdapter(commands={"ok": _py("print('hi')")})
    result = adapter.run("ok", {}, tmp_path, 20)
    assert result.status == "succeeded"
    assert result.exit_code == 0


def test_result_is_frozen(tmp_path):
    adapter = WorldEngineAdapter(commands={"ok": _py("pass")})
    result = adapter.run("ok", {}, tmp_path, 20)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.status = "failed"  # type: ignore[misc]


def test_real_smoke_run(tmp_path):
    result = WorldEngineAdapter().run("race_headless", GOOD, tmp_path, 120)
    stderr = result.stderr_path.read_text()
    assert result.status == "succeeded", stderr
    assert result.exit_code == 0
    out = result.stdout_path.read_text()
    assert "rwanda_official_short" in out
    assert "learning off" in out
    assert "laps" in out


# ---- no network (PLAN.md W0): a preload traps every network call and records it

NO_NETWORK = Path(__file__).parent / "fixtures" / "no_network.mjs"


def _with_preload(inner, netlog: Path):
    """Wrap an argv builder: preload the trap before the script and pass the record path."""

    def build(args, run_dir):
        argv = inner(args, run_dir)
        i = argv.index("scripts/race-headless.ts")
        return [*argv[:i], "--import", str(NO_NETWORK), *argv[i:], "--netlog", str(netlog)]

    return build


def test_headless_race_makes_no_network_request(tmp_path):
    netlog = tmp_path / "net.log"
    real = WorldEngineAdapter()._commands["race_headless"]
    adapter = WorldEngineAdapter(commands={"race_headless": _with_preload(real, netlog)})
    result = adapter.run("race_headless", GOOD, tmp_path / "run", 120)
    assert result.status == "succeeded", result.stderr_path.read_text()
    assert str(NO_NETWORK) in result.argv
    assert "rwanda_official_short" in result.stdout_path.read_text()
    assert not netlog.exists() or netlog.read_text() == "", netlog.read_text()


@pytest.mark.parametrize(
    "call",
    [
        "fetch('http://127.0.0.1:9/')",
        "require('node:net').connect(9, '127.0.0.1')",
        "require('node:http').get('http://127.0.0.1:9/')",
        "require('node:dns').lookup('example.com', () => {})",
        "new WebSocket('ws://127.0.0.1:9/')",
    ],
)
def test_network_trap_records_a_call(tmp_path, call):
    netlog = tmp_path / "net.log"
    node = WorldEngineAdapter()._commands["race_headless"](GOOD, tmp_path)[0]
    code = f"try {{ {call} }} catch (e) {{}}"

    def build(_args, _run_dir):
        return [node, "--import", str(NO_NETWORK), "-e", code, "--", "--netlog", str(netlog)]

    result = WorldEngineAdapter(commands={"probe": build}).run("probe", {}, tmp_path / "run", 30)
    assert result.status == "succeeded", result.stderr_path.read_text()
    assert netlog.exists() and netlog.read_text().strip() != ""


# ---- race_canonical: same six arguments, outputs chosen by the adapter

SCRIPT_SRC = (
    Path(__file__).resolve().parents[2] / "world/scripts/parc/race-canonical.ts"
).read_text()
CANONICAL_HAS_AUDIT = "audit-out" in SCRIPT_SRC


def test_race_canonical_in_default_table():
    assert set(WorldEngineAdapter().command_ids) == {
        "race_headless",
        "race_canonical",
        "race_export",
    }


def test_race_canonical_argv_exact(fake_popen, tmp_path):
    result = WorldEngineAdapter().run("race_canonical", GOOD, tmp_path, 5)
    ((argv, kwargs),) = fake_popen.calls
    assert kwargs.get("shell", False) is False
    assert Path(argv[0]).name == "node"
    assert argv[1:] == [
        "--disable-warning=THREE_CJS_DEPRECATED",
        "--import",
        "tsx",
        "scripts/parc/race-canonical.ts",
        "--track",
        "rwanda_official_short",
        "--car",
        "f12026-car",
        "--laps",
        "1",
        "--cars",
        "1",
        "--seed",
        "1",
        "--damage",
        "off",
        "--out",
        str(tmp_path.resolve() / "outputs" / "race.json"),
        "--audit-out",
        str(tmp_path.resolve() / "outputs" / "race_audit.json"),
    ]
    assert "--no-learn" not in argv
    assert (tmp_path / "outputs").is_dir()
    assert Path(kwargs["cwd"]).name == "world"
    assert result.argv == tuple(argv)


@pytest.mark.parametrize(
    "extra",
    [
        {"out": "/tmp/evil.json"},
        {"audit-out": "/tmp/evil.json"},
        {"audit_out": "x"},
        {"no-learn": True},
        {"learn": True},
        {"track": "rwanda_official_short; ls"},
        {"cars": 13},
        {"laps": True},
    ],
)
def test_race_canonical_rejects_caller_paths_and_bad_args(no_process, tmp_path, extra):
    with pytest.raises(InvalidArgumentError):
        WorldEngineAdapter().run("race_canonical", {**GOOD, **extra}, tmp_path, 5)
    assert not (tmp_path / "outputs").exists()
    assert not (tmp_path / "logs").exists()


def test_race_canonical_missing_argument_rejected(no_process, tmp_path):
    args = {k: v for k, v in GOOD.items() if k != "damage"}
    with pytest.raises(InvalidArgumentError):
        WorldEngineAdapter().run("race_canonical", args, tmp_path, 5)


@pytest.mark.skipif(
    not CANONICAL_HAS_AUDIT,
    reason="world/scripts/parc/race-canonical.ts has no --audit-out yet (another builder is adding it)",
)
def test_race_canonical_makes_no_network_request(tmp_path):
    real = WorldEngineAdapter()._commands["race_canonical"]

    def build(args, run_dir):
        argv = real(args, run_dir)
        i = argv.index("scripts/parc/race-canonical.ts")
        return [*argv[:i], "--import", str(NO_NETWORK), *argv[i:]]

    # race-canonical refuses unknown flags, so the preload records to "<--out path>.netlog"
    adapter = WorldEngineAdapter(commands={"race_canonical": build})
    result = adapter.run("race_canonical", GOOD, tmp_path / "run", 120)
    assert result.status == "succeeded", result.stderr_path.read_text()
    assert (tmp_path / "run" / "outputs" / "race.json").is_file()
    assert (tmp_path / "run" / "outputs" / "race_audit.json").is_file()
    netlog = tmp_path / "run" / "outputs" / "race.json.netlog"
    assert not netlog.exists() or netlog.read_text() == "", netlog.read_text()
