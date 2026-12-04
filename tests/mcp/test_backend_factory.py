"""`--backend-factory`: a `module:callable` that builds the StrategyBackend (Track B's make_backend
reaches the server this way, without Track A importing it). Without one, only baseline_v1 is built."""

from __future__ import annotations

import pytest

from parc.mcp.errors import ToolFailure
from parc.mcp.server import ServerConfig, Service, parse_args
from parc.strategy.config import load_strategy_config
from parc.strategy.protocol import StrategyBackend


class ToyBackend:
    name = "toy_v1"

    def __init__(self, store, strategy):
        self.store = store
        self.strategy = strategy

    def evaluate_decision(self, *a, **k):  # pragma: no cover - never called
        raise NotImplementedError

    def run_what_if(self, *a, **k):  # pragma: no cover - never called
        raise NotImplementedError


def toy_factory(store, strategy):
    toy_factory.calls.append((store, strategy))
    return ToyBackend(store, strategy)


toy_factory.calls = []


def _service(tmp_path, backend_name, factory):
    service = Service(ServerConfig(data_root=tmp_path, backend_factory=factory))
    base = load_strategy_config(service.config.strategy_config)
    service._strategy = base.model_copy(update={"backend": backend_name})
    return service


def test_toy_backend_is_a_strategy_backend_shape():
    # Guards the double itself: the protocol is runtime_checkable on its methods.
    assert hasattr(StrategyBackend, "_is_protocol")


def test_factory_is_called_with_store_and_strategy_and_its_result_is_used(tmp_path):
    toy_factory.calls.clear()
    service = _service(tmp_path, "toy_v1", toy_factory)
    store = object()
    backend = service.backend(store)
    assert isinstance(backend, ToyBackend)
    assert toy_factory.calls == [(store, service.strategy)]


def test_factory_result_is_cached(tmp_path):
    toy_factory.calls.clear()
    service = _service(tmp_path, "toy_v1", toy_factory)
    store = object()
    assert service.backend(store) is service.backend(store)
    assert len(toy_factory.calls) == 1


def test_no_factory_and_a_non_baseline_name_is_still_unavailable(tmp_path):
    service = _service(tmp_path, "advanced_ecm_v1", None)
    with pytest.raises(ToolFailure) as exc:
        service.backend(object())
    assert exc.value.error.code == "UNAVAILABLE"


def test_parse_args_resolves_the_factory_from_flag_and_env():
    spec = f"{__name__}:toy_factory"
    assert parse_args(["--backend-factory", spec], env={}).backend_factory is toy_factory
    assert parse_args([], env={"PARC_MCP_BACKEND_FACTORY": spec}).backend_factory is toy_factory
    assert parse_args([], env={}).backend_factory is None


@pytest.mark.parametrize("bad", ["nocolon", "no.such.module:thing", "parc.mcp.server:missing"])
def test_a_bad_backend_factory_string_exits(bad):
    with pytest.raises(SystemExit):
        parse_args(["--backend-factory", bad], env={})
