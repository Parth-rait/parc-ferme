"""Lazy initialisation in `Service` is built once under concurrent tool calls (the MCP SDK runs sync
tools on worker threads, and the API's /ask runs outside its lock): the rules index, the model, the
strategy settings, a race's store and the backend are each built exactly once."""

from __future__ import annotations

import threading
import time

import pytest

from parc.mcp.server import ServerConfig, Service

N_THREADS = 16


def hammer(fn):
    """Call `fn` from N_THREADS threads released together; return (results, errors)."""
    barrier = threading.Barrier(N_THREADS)
    results, errors = [], []

    def run():
        barrier.wait()
        try:
            results.append(fn())
        except Exception as exc:  # noqa: BLE001 - reported by the test
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(N_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    return results, errors


def counting_factory(box: list):
    def factory():
        box.append(1)
        time.sleep(0.2)  # wide window for a second builder to slip in
        return object()

    return factory


def test_the_rules_index_is_built_once_under_concurrent_calls(tmp_path):
    builds: list[int] = []
    service = Service(ServerConfig(data_root=tmp_path, index_factory=counting_factory(builds)))
    results, errors = hammer(service.index)
    assert not errors
    assert len(builds) == 1
    assert len({id(r) for r in results}) == 1


def test_the_model_is_built_once_under_concurrent_calls(tmp_path):
    builds: list[int] = []
    service = Service(ServerConfig(data_root=tmp_path, llm_factory=counting_factory(builds)))
    results, errors = hammer(service.llm)
    assert not errors
    assert len(builds) == 1
    assert len({id(r) for r in results}) == 1


def test_the_strategy_store_and_backend_are_built_once(strategy_clean_root, monkeypatch):
    import parc.mcp.server as server

    loads, backends = [], []
    real_load, real_backend = server.load_strategy_config, server.BaselineBackend

    def slow_load(path):
        loads.append(1)
        time.sleep(0.1)
        return real_load(path)

    class SlowBackend(real_backend):
        def __init__(self, *a, **k):
            backends.append(1)
            time.sleep(0.1)
            super().__init__(*a, **k)

    monkeypatch.setattr(server, "load_strategy_config", slow_load)
    monkeypatch.setattr(server, "BaselineBackend", SlowBackend)
    service = Service(ServerConfig(data_root=strategy_clean_root))
    race_id = service.supported_races()[0]

    def build():
        store = service.store(race_id)
        return store, service.backend(store)

    results, errors = hammer(build)
    assert not errors
    assert len(loads) == 1
    assert len(backends) == 1
    assert len({id(s) for s, _ in results}) == 1
    assert len({id(b) for _, b in results}) == 1


@pytest.mark.parametrize("which", ["index", "llm"])
def test_a_failed_build_is_not_cached(tmp_path, which):
    calls: list[int] = []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("first build fails")
        return object()

    cfg = ServerConfig(
        data_root=tmp_path,
        index_factory=flaky if which == "index" else None,
        llm_factory=flaky if which == "llm" else None,
    )
    service = Service(cfg)
    with pytest.raises((OSError, Exception)):
        getattr(service, which)()
    assert getattr(service, which)() is not None
    assert len(calls) == 2
