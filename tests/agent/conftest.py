"""Fixtures of the A6 agent tests. tests/agent has no __init__.py on purpose, like tests/mcp.

`inproc_tools` serves the real tool bodies on the synthetic strategy clean root of tests/conftest.py
(see agent_fakes.InProcTools). The real MCP server over stdio is exercised in test_llm.py.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]

# The shared doubles load by file path under a unique name: the repository root is never put on
# sys.path (its data/, eval/ and scripts/ folders would shadow tests/data and others).
if "parc_agent_fakes" not in sys.modules:
    _spec = importlib.util.spec_from_file_location(
        "parc_agent_fakes", Path(__file__).with_name("agent_fakes.py")
    )
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules["parc_agent_fakes"] = _mod
    _spec.loader.exec_module(_mod)

from parc_agent_fakes import MONZA, SCOPE, InProcTools  # noqa: E402


@pytest.fixture(autouse=True)
def _restore_sys_path():
    """Importing litellm (test_llm's real-client test) appends the working directory, the repository
    root, to sys.path; its data/, eval/ and scripts/ folders would then shadow tests/data and others
    (tests/test_conftest_lazy.py). Put the path back after every test."""
    before = list(sys.path)
    yield
    sys.path[:] = before


@pytest.fixture(scope="session")
def inproc_tools(strategy_clean_root):
    sys.path.insert(0, str(ROOT / "tests" / "mcp"))
    try:
        import mcp_fakes
    finally:
        sys.path.remove(str(ROOT / "tests" / "mcp"))
    from parc.mcp.server import ServerConfig, Service

    config = ServerConfig(
        data_root=strategy_clean_root,
        index_factory=mcp_fakes.make_index,
        llm_factory=mcp_fakes.make_llm,
    )
    return InProcTools(Service(config))


@pytest.fixture
def tools(inproc_tools):
    inproc_tools.calls.clear()
    return inproc_tools


@pytest.fixture(scope="session")
def models_config():
    from parc.agent.llm import load_models_config

    return load_models_config(env={}).model_copy(update={"what_if_runs": 40})


@pytest.fixture
def run_ask(models_config) -> Callable[..., Any]:
    """run_ask(question, cut, *, tools, llm, race=SCOPE, race_id=MONZA, **kw) -> AskResult."""
    from parc.agent.ask import ask

    def run(question, cut, *, tools, llm, race=SCOPE, race_id=MONZA, **kw):
        return ask(
            question, race_id, cut, tools=tools, llm=llm, race=race, config=models_config, **kw
        )

    return run
