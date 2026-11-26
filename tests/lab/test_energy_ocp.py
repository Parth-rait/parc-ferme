import numpy as np
import pytest

from parc.lab.energy_ocp import solve_deployment_ocp


def test_ipopt_allocates_energy_to_higher_value_segment(rules):
    schedule = solve_deployment_ocp(
        speed_kph=np.array([250.0, 250.0]),
        dt_s=np.array([1.0, 1.0]),
        benefit_s_per_mj=np.array([10.0, 0.1]),
        initial_energy_mj=0.5,
        terminal_energy_mj=0.0,
        smoothness_weight=1e-8,
        rules=rules,
    )
    assert schedule.solver_status == "Solve_Succeeded"
    assert schedule.deployed_kw[0] > schedule.deployed_kw[1]
    assert np.all(schedule.soc_mj >= -1e-8)
    assert np.all(schedule.soc_mj <= 4.0 + 1e-8)
    assert schedule.soc_mj[0] == pytest.approx(0.5)
    assert schedule.soc_mj[-1] == pytest.approx(0.0, abs=1e-7)


def test_energy_ocp_rejects_over_recharge_schedule(rules):
    with pytest.raises(ValueError, match="recharge"):
        solve_deployment_ocp(
            speed_kph=np.array([100.0, 100.0]),
            dt_s=np.ones(2),
            benefit_s_per_mj=np.ones(2),
            initial_energy_mj=1.0,
            harvest_mj=np.array([5.0, 5.0]),
            rules=rules,
        )
