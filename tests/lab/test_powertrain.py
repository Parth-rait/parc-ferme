import pytest

from parc.lab.powertrain import EnergyState, start_new_lap, step_powertrain


def test_deployment_is_limited_by_store_energy(rules):
    result = step_powertrain(
        EnergyState(energy_mj=0.2),
        speed_kph=250,
        dt_s=1.0,
        requested_deploy_kw=350,
        rules=rules,
    )
    assert result.deployed_kw == pytest.approx(200.0)
    assert result.state.energy_mj == pytest.approx(0.0)
    assert result.energy_delta_mj == pytest.approx(-0.2)


def test_deployment_obeys_speed_cap(rules):
    result = step_powertrain(
        EnergyState(energy_mj=4.0),
        speed_kph=340,
        dt_s=1.0,
        requested_deploy_kw=350,
        rules=rules,
    )
    assert result.deployed_kw == pytest.approx(100.0)


def test_harvest_obeys_store_and_per_lap_limits(rules):
    result = step_powertrain(
        EnergyState(energy_mj=3.0, harvested_this_lap_mj=8.45),
        speed_kph=100,
        dt_s=1.0,
        requested_harvest_kw=350,
        rules=rules,
    )
    assert result.harvested_kw == pytest.approx(50.0)
    assert result.state.energy_mj == pytest.approx(3.05)
    assert result.state.harvested_this_lap_mj == pytest.approx(8.5)


def test_energy_conservation_identity(rules):
    initial = EnergyState(energy_mj=1.5)
    result = step_powertrain(
        initial,
        speed_kph=250,
        dt_s=2.0,
        requested_harvest_kw=100,
        rules=rules,
    )
    assert result.state.energy_mj - initial.energy_mj == pytest.approx(
        result.harvested_kw * 2 / 1000
    )


def test_harvest_counter_resets_only_at_new_lap():
    state = EnergyState(energy_mj=2.0, harvested_this_lap_mj=8.0, lap_number=4)
    next_state = start_new_lap(state)
    assert next_state.energy_mj == state.energy_mj
    assert next_state.harvested_this_lap_mj == 0.0
    assert next_state.lap_number == 5


def test_simultaneous_deploy_and_harvest_is_rejected(rules):
    with pytest.raises(ValueError):
        step_powertrain(
            EnergyState(2.0),
            speed_kph=200,
            dt_s=1,
            requested_deploy_kw=100,
            requested_harvest_kw=100,
            rules=rules,
        )


def test_invalid_initial_lap_harvest_state_is_rejected(rules):
    with pytest.raises(ValueError, match="per-lap"):
        step_powertrain(
            EnergyState(energy_mj=1.0, harvested_this_lap_mj=8.6),
            speed_kph=100,
            dt_s=1.0,
            requested_harvest_kw=1.0,
            rules=rules,
        )
