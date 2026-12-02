"""Fixtures of the MCP contract suite: an independent client (the mcp SDK's own `Client`) that
spawns `python -m parc.mcp.server` as a subprocess over stdio, pointed at the synthetic strategy
clean root of tests/conftest.py. Each test opens its own client inside its own task (`async with
open_client(...)`), because anyio's cancel scopes do not survive an async fixture's task switch."""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

import pytest

from mcp import Client, StdioServerParameters

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RULES_ARGS = ["--index-factory", "mcp_fakes:make_index", "--llm-factory", "mcp_fakes:make_llm"]


def server_params(
    data_root, *args: str, env: dict[str, str] | None = None
) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "parc.mcp.server", "--data-root", str(data_root), *args],
        env={"PYTHONPATH": str(HERE), **(env or {})},
        cwd=ROOT,
    )


@contextlib.asynccontextmanager
async def open_client(data_root, *args: str, env: dict[str, str] | None = None):
    async with Client(server_params(data_root, *args, env=env), read_timeout_seconds=180) as c:
        yield c


@pytest.fixture
def connect(strategy_clean_root):
    """connect(*args, root=None, env=None): an async context manager yielding a client on a fresh
    server over the strategy clean root (or `root`)."""

    def make(*args: str, root=None, env=None):
        return open_client(root or strategy_clean_root, *args, env=env)

    return make


@pytest.fixture
def rules_args():
    return list(RULES_ARGS)


@pytest.fixture(scope="session")
def wet_race_id():
    return "2024_wet_fixture"


@pytest.fixture(scope="session")
def thin_data_race_id():
    return "2024_thin_fixture"
