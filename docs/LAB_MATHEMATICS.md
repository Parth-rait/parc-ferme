# Simulation mathematics — executable baseline and deferred World equations

**Convention:** SI internally. Time in seconds, distance in metres, speed in m/s, acceleration in m/s², force in N, power in kW, usable battery energy in MJ. Convert only at input/output boundaries.

This document formalises the mathematical chain needed by the current build. The transient vehicle equations are documented here as the model boundary, but are not reimplemented in Python: they belong to the pinned World. The runnable Python code implements the rule functions, energy ledger, g-g-v interface, QSS solver, reduced pace model and strategy search.

## 1. Vehicle dynamics boundary (World only)

The full vehicle World advances a rigid-body state and its coupled subsystems at a fixed step. Its exact state update and tyre/suspension/aero equations must be documented from source in `WORLD_MODEL.md` once the fork is present. This package must not approximate those internals with an independently maintained Python car.

The project's reduced point-mass relation is useful for interpreting effective quantities and for analytic checks. Let

- \(\kappa\): path curvature (1/m),
- \(v\): ground speed (m/s),
- \(v_{air}\): air-relative speed (m/s),
- \(\theta\): road gradient,
- \(\kappa_D=(\rho/2)C_DA/m\), \(\kappa_L=(\rho/2)C_LA/m\),
- \(\mu\): effective grip, \(C_{rr}\): rolling coefficient,
- \(P_w(v)\): wheel power (W), \(m\): operating mass.

Lateral demand and its effective maximum are

\[
a_y=v^2\kappa,\qquad a_{y,max}=\mu(g+\kappa_Lv^2).
\]

The remaining friction-ellipse fraction is

\[
e=\sqrt{\max(0,1-(a_y/a_{y,max})^2)}.
\]

The frozen model's effective rear-axle traction limit is

\[
u_{max}=\frac{\mu_x e\left(gw_r+\kappa_Lr_av^2-C_{rr}gh/\ell+\kappa_Dv_{air}^2(h_D-h)/\ell\right)}
{1-\mu_x e h/\ell}.
\]

The longitudinal point-mass acceleration is

\[
a_x=\min\!\left(\frac{P_w(v)}{mv},u_{max}\right)-\kappa_Dv_{air}^2-C_{rr}g-g\sin\theta,
\]

with \(P_w(v)=\eta[P_{ICE}+\min(P_{deploy},P_{K,cap}(v,mode))]\). The traction term is essential near low speed; do not evaluate the power-over-speed term at zero.

These equations produce effective mass-normalised quantities \(P/m\), \(C_DA/m\), \(C_LA/m\), not separately identified absolute engine/aero parameters. Operating mass includes the fuel state and changes during the race. The reduced model is not the transient World model.

## 2. 2026 ERS-K caps (implemented)

Speed \(v\) in km/h; output in kW. Normal mode:

\[
P_{K,normal}(v)=\begin{cases}
350,&v<290,\\
1800-5v,&290\le v<340,\\
6900-20v,&340\le v<345,\\
0,&v\ge345.
\end{cases}
\]

Overtake mode:

\[
P_{K,overtake}(v)=\begin{cases}
350,&v<337.5,\\
7100-20v,&337.5\le v<355,\\
0,&v\ge355.
\end{cases}
\]

For specified restricted race sectors, the allowed limit is the minimum of the applicable curve and 250 kW. This preserves the normal taper above 310 km/h (where the normal curve is already at or below 250 kW). The cap is an upper bound; the controller may deploy less.

Implementation: `src/parc/lab/rules.py::ers_k_cap_kw`.

## 3. Battery energy ledger (implemented)

Let \(E_k\) be usable energy above minimum SoC, bounded by the 4 MJ window. For one non-overlapping integration interval \(\Delta t\):

\[
E_{k+1}=E_k+(P_{harvest}-P_{deploy})\frac{\Delta t}{1000},
\]

where power is in kW, time in seconds and energy in MJ. Clamp requested deployment by the minimum of request, C5.2.8 cap, 350 kW machine ceiling and dischargeable power \(1000E_k/\Delta t\). Clamp harvest by the machine ceiling, remaining store room and remaining per-lap recharge allowance.

The per-lap sum obeys

\[
\sum_k P_{harvest,k}\Delta t_k/1000\le E_{recharge,max},
\]

with 8.5 MJ as the base ceiling and 7 MJ where the event rule says the reduced ceiling applies. The selected-event/qualifying rule must be supplied in the event rules pack; do not silently hard-code 7 MJ for every event.

Implemented in `powertrain.py` and `energy_ocp.py`. Tests check energy conservation, store bounds, per-lap recharge and deployment caps.

## 4. Fuel energy-flow ceilings (implemented as a rule function)

The configured cap in MJ/h is the minimum of:

\[
3000,\quad 550N_{cyl},\quad 0.27N+165\;\;\text{when }N<10500,
\]

and the applicable partial-load restriction:

\[
\begin{cases}
380,&P_{ICE}\le-50\;\mathrm{kW},\\
9.78P_{ICE}+869,&P_{ICE}>-50\;\mathrm{kW}.
\end{cases}
\]

This function returns an energy-flow ceiling in MJ/h. Converting to fuel mass flow requires a configured fuel lower heating value; none is invented in this codebase.

## 5. World g-g-v envelope (implemented as a contract)

The World exports longitudinal limits from its transient physics. The Lab stores:

- speed knots \(v_j\),
- lateral fractions \(q_k\in[0,1]\),
- maximum lateral acceleration \(a_{y,max}(v_j)\),
- drive and braking surfaces \(a_{x,+}(v_j,q_k)\), \(a_{x,-}(v_j,q_k)\).

At an arbitrary speed, interpolate each row in lateral fraction, then interpolate across speed. A requested lateral acceleration \(a_y\) maps to \(q=|a_y|/a_{y,max}(v)\). Values with \(q>1\) are infeasible and must be speed-limited before longitudinal integration.

The matrices must be non-negative, finite, shape-consistent and non-increasing in available longitudinal acceleration as lateral demand increases. The export records `world_commit`, track and car hash. The package's included g-g-v sample is synthetic and is only for tests.

## 6. Fixed-line QSS lap solver (implemented)

Distance \(s\) is the independent variable. For a segment of length \(\Delta s_i\) and curvature \(\kappa_i\):

1. Find the corner speed ceiling from
   \[
   v_i^2|\kappa_i|\le a_{y,max}(v_i).
   \]
2. Forward pass applies the drive envelope and the state equation
   \[
   \frac{d(v^2)}{ds}=2a_x.
   \]
3. Backward pass applies the brake envelope and the reverse-distance equation with positive braking magnitude \(a_b\).
4. Iterate cyclically until the closed-lap profile stops changing.
5. Integrate time by
   \[
   \Delta t_i=\frac{2\Delta s_i}{v_i+v_{i+1}},\qquad T=\sum_i\Delta t_i.
   \]

The code uses Heun/RK2 in \(v^2\):

\[
w_{i+1}=w_i+\Delta s\,[a_i(w_i)+a_{i+1}(w_{pred})],\quad w=v^2,
\]

where the predictor is an Euler step and the second acceleration is evaluated at the predicted end state. This fixed-line QSS solution is the first ideal-driver stage. It is not yet a free-trajectory line optimiser; the World must track the resulting targets within tolerance.

Implemented in `qss.py`.

Correction, 25 November 2026: `qss.py` takes no Euler predictor. It solves the implicit trapezoidal step \(w_{i+1}-w_i\le\Delta s\,[a_i(w_i)+a_{i+1}(w_{i+1})]\) for the segment's end speed by bisection, and the demo track uses \(\Delta s\approx7.2\) m, not D09's 1 m. W0's hygiene task makes the code and this section agree, with a grid-convergence test (D44).

## 7. Ideal driver and energy allocation

The next Lab OCP stage is direct transcription on the World envelope. For a fixed line, a minimum-time formulation uses squared speed states \(w_i=v_i^2\), longitudinal controls \(a_i\), and constraints

\[
w_{i+1}-w_i=2a_i\Delta s_i,
\]

\[
|\kappa_i|w_i\le a_{y,max}(\sqrt{w_i}),\qquad
-a_{x,brake}(v_i,a_{y,i})\le a_i\le a_{x,drive}(v_i,a_{y,i}).
\]

A continuous objective is

\[
\min\sum_i\frac{2\Delta s_i}{\sqrt{w_i}+\sqrt{w_{i+1}}}.
\]

A future free-trajectory formulation adds lateral position/line choice, track-boundary constraints, and 2D/3D geometry. Tyre-thermal multi-lap control adds tyre temperature and wear states from the World, not an independent Python tyre model. IPOPT returns local optima; the World replay is the acceptance test.

The implemented deployment OCP solves a separate energy allocation subproblem. For segment \(i\), supplied sensitivity \(b_i\) (seconds saved per MJ) is computed from World perturbation runs. The Lab chooses deployment \(p_i\):

\[
\max_{p_i}\;\sum_i b_i\,p_i\Delta t_i/1000
-\lambda\sum_i(p_i-p_{i-1})^2,
\]

subject to rule power caps, \(0\le E_i\le4\), energy dynamics and per-lap harvest ceilings. This optimiser does **not** estimate \(b_i\); the gain must come from World data. Its output is a candidate schedule for full-physics replay.

Implemented in `energy_ocp.py` with CasADi/IPOPT.

The lap's closing energy is an input (`terminal_energy_mj`, 0 MJ by default), which suits a qualifying lap. A race-pace lap is charge-sustaining, \(E_N=E_0\), or follows a stint budget; W0 adds that option (D44).

## 8. Reduced tyre/fuel pace model (implemented)

For driver \(d\), compound \(c\), equivalent tyre age \(a\), and equivalent fuel remaining \(r\):

\[
t_{lap}=b_d+o_c+k_ca+q_ca^2+fr+\epsilon.
\]

The medium offset is the reference zero in a fitted version. For a clean all-green race stint, age advances by one per lap and fuel remaining falls by one equivalent lap. During VSC/SC, age and fuel use separate weights \(\omega\) and \(\phi\); those weights are assumptions until fitted from the World. The model's per-compound constants in `config/model_assumptions.yaml` are illustrative only.

A single uninterrupted stint identifies only \(k-f\), not wear and fuel separately. Stops and variation across stints/compounds or an explicit prior are required to identify their split. A model report must surface prior dominance rather than implying a well-identified estimate.

## 9. One-stop analytic oracle (implemented)

For a linear-wear two-stint race, wear slopes \(k_1,k_2\), total laps \(T\), second-compound offset relative to first \(\Delta o\), and first-set starting age \(a_0\), the frozen project's closed-form optimum is:

\[
s^*=\frac{k_2T+\Delta o}{k_1+k_2}
+\frac{(k_1-k_2)(1/2-a_0)}{k_1+k_2}.
\]

The loss from stopping \(\Delta s\) laps away from the optimum is

\[
L=(k_1+k_2)\frac{(\Delta s)^2}{2}.
\]

This is an oracle for a toy problem. It intentionally omits track position, traffic, SC/VSC, compound allocation and nonlinear wear.

## 10. Race Monte Carlo and uncertainty (baseline implemented)

Candidate strategies share the same sampled neutralisation/noise scenarios (common random numbers). For candidate A and B, compare paired race outcomes \(D_r=P_{A,r}-P_{B,r}\), not independent samples. The estimated standard error is

\[
SE(\bar D)=\frac{sd(D_r)}{\sqrt N}.
\]

The reduced evaluator supports green/VSC/SC pacing, pit-loss multipliers, compound stints, basic two-compound legality, inventory limits and one-stop enumeration. It does not yet implement overtaking, blue flags, contact, damage, full FIA legality or red flags. The World remains the authority for executable legality and final candidate ranking.

## 11. Evidence discipline

The project's evidence ladder is preserved:

`Hypothesis → Derived → Checked (toy) → Recovered (synthetic) → Calibrated → Validated (held-out) → Validated (physical)`.

A test on a synthetic envelope is a toy check. It is not calibration or physical validation. Public plausibility bands are sanity checks, not ground truth. World outputs are modelled data: internally consistent by construction, but still a simulated world.
