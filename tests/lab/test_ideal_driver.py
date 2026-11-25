import pytest

from parc.lab.ideal_driver import solve_fixed_line_min_time_ocp
from parc.lab.qss import solve_qss


def test_ipopt_fixed_line_driver_agrees_with_qss_oracle(envelope, test_track):
    qss = solve_qss(test_track, envelope)
    ocp = solve_fixed_line_min_time_ocp(test_track, envelope)
    assert ocp.solver_status == "Solve_Succeeded"
    assert ocp.lap_time_s == pytest.approx(qss.lap_time_s, abs=0.10)
    assert ocp.max_lateral_utilisation <= 1.0 + 1e-6
    assert ocp.dynamics_residual_max_m2ps2 < 1e-7
    assert len(ocp.speed_mps) == len(test_track.ds_m)
