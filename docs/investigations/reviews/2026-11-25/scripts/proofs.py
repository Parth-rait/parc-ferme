"""Parc Ferme review, 24-25 Nov 2026: exact proofs of the identities used by MATHEMATICAL_MODEL.md and by
Mechanical Engineering Review Part 1 rev. 2.

SymPy does exact symbolic algebra; Z3 decides the real-arithmetic inequalities (an "unsat" negation is a proof).
Every PASS is an exact result, not a numeric spot check. These are not kernel-checked Lean proofs: the Lean 4
toolchain could not be downloaded in the review environment.

Run:   pip install sympy z3-solver   then   python proofs.py      (a few seconds)
P9 is proved for any two-point gap distribution; the general case is the standard length-biased sampling result."""
import sympy as sp
import z3
from pathlib import Path
RESULTS = Path(__file__).resolve().parent.parent / "results"  # outputs go next to the scripts, from any cwd
RESULTS.mkdir(exist_ok=True)


res = []
def ok(name, cond):
    res.append((name, bool(cond)))

k, f, a, r, b, o, d = sp.symbols('k f a r b o delta', real=True)
# P1 within-stint confounding: a + r constant
ok("P1 k*a+f*r == (k-f)*a + f*(a+r)", sp.expand(k*a + f*r - ((k - f)*a + f*(a + r))) == 0)
# P2 gauge: driver base + compound offset
ok("P2 (b+d)+(o-d) == b+o", sp.expand((b + d) + (o - d) - (b + o)) == 0)

# P3 discrete one-stop: stint cost n*o + k*(n*a0 + n(n-1)/2)
o1, o2, k1, k2, T, s, a0 = sp.symbols('o1 o2 k1 k2 T s a0', real=True)
cost = lambda S: o1*S + k1*(S*a0 + S*(S - 1)/2) + o2*(T - S) + k2*((T - S)*a0 + (T - S)*(T - S - 1)/2)
dC = sp.expand(cost(s + 1) - cost(s))
ok("P3 C(s+1)-C(s) == o1-o2 + k1(a0+s) - k2(a0+T-s-1)", sp.expand(dC - (o1 - o2 + k1*(a0 + s) - k2*(a0 + T - s - 1))) == 0)
thr = sp.solve(sp.Eq(dC, 0), s)[0]
ok("P3 threshold == (k2 T + do - k2 - (k1-k2) a0)/(k1+k2)", sp.simplify(thr - (k2*T + (o2 - o1) - k2 - (k1 - k2)*a0)/(k1 + k2)) == 0)
ok("P3 second difference == k1+k2 (convex)", sp.expand(cost(s + 2) - 2*cost(s + 1) + cost(s) - (k1 + k2)) == 0)
sstar = sp.solve(sp.diff(cost(s), s), s)[0]
ok("P3 continuous s* == threshold + 1/2 == MM 3.8 corrected formula",
   sp.simplify(sstar - (thr + sp.Rational(1, 2))) == 0 and
   sp.simplify(sstar - ((k2*T + o2 - o1)/(k1 + k2) + (k1 - k2)*(sp.Rational(1, 2) - a0)/(k1 + k2))) == 0)
# P4 regret of moving the stop: exactly quadratic
D = sp.symbols('Dl', real=True)
ok("P4 C(s*+D)-C(s*) == (k1+k2) D^2/2", sp.simplify(cost(sstar + D) - cost(sstar) - (k1 + k2)*D**2/2) == 0)
# P5 SC window (Z3): with K>0, 0<rho<1, L>0: K*D^2/2 < (1-rho)L  <=>  D^2 < 2(1-rho)L/K
K, rho, L, Dz = z3.Reals('K rho L Dz')
sol = z3.Solver()
sol.add(K > 0, rho > 0, rho < 1, L > 0)
sol.add(z3.Not((K*Dz*Dz/2 < (1 - rho)*L) == (Dz*Dz < 2*(1 - rho)*L/K)))
ok("P5 SC window equivalence (Z3: negation unsat)", sol.check() == z3.unsat)
# P6 n stops in equal stints: wear k*T^2/(2(n+1)) - k*T/2; the -kT/2 term does not move the argmin
n, Lp, kk, TT = sp.symbols('n L_pit k T', positive=True)
Sx = TT/(n + 1)
total = (n + 1)*kk*Sx*(Sx - 1)/2 + n*Lp
ok("P6 discrete-sum wear == kT^2/(2(n+1)) - kT/2", sp.simplify(total - (kk*TT**2/(2*(n + 1)) - kk*TT/2 + n*Lp)) == 0)
nstar = sp.solve(sp.diff(total, n), n)
ok("P6 n*+1 == T*sqrt(k/(2 L_pit))", any(sp.simplify(x + 1 - TT*sp.sqrt(kk/(2*Lp))) == 0 for x in nstar))
# P7 prior influence before any stop: df/df0 = tk^2/(n tf^2 + tk^2)
fh, f0, tk, tf, nn, Ssum = sp.symbols('fh f0 tau_k tau_f n S', positive=True)
foc = nn*fh/tk**2 + Ssum/tk**2 + (fh - f0)/tf**2          # d/df of the MAP objective, S = sum(d_c - k0_c)
fsol = sp.solve(sp.Eq(foc, 0), fh)[0]
ok("P7 d fhat/d f0 == tk^2/(n tf^2 + tk^2)", sp.simplify(sp.diff(fsol, f0) - tk**2/(nn*tf**2 + tk**2)) == 0)
# P8 apex bias: cusp and smooth, uniform phase
u, aa, ab, dt, vdd = sp.symbols('u a_a a_b dt vdd', positive=True)
ustar = aa/(aa + ab)
cusp_mean = dt*(sp.integrate(ab*u, (u, 0, ustar)) + sp.integrate(aa*(1 - u), (u, ustar, 1)))
ok("P8 cusp mean bias == (dt/2) a_a a_b/(a_a+a_b)", sp.simplify(cusp_mean - dt/2*aa*ab/(aa + ab)) == 0)
ok("P8 cusp max bias == dt a_a a_b/(a_a+a_b)", sp.simplify(ab*ustar*dt - dt*aa*ab/(aa + ab)) == 0)
smooth_mean = sp.integrate(vdd*u**2/2, (u, -dt/2, dt/2))/dt
ok("P8 smooth mean bias == vdd dt^2/24, max vdd dt^2/8", sp.simplify(smooth_mean - vdd*dt**2/24) == 0 and sp.simplify(vdd*(dt/2)**2/2 - vdd*dt**2/8) == 0)
# P9 length-biased gap (two-point gap distribution, symbolic): mean bias = (E[G^2]/E[G]/2) * H
g1, g2, p, H = sp.symbols('g1 g2 p H', positive=True)
EG, EG2 = p*g1 + (1 - p)*g2, p*g1**2 + (1 - p)*g2**2
bias_lb = (p*g1*(g1/2*H) + (1 - p)*g2*(g2/2*H))/EG       # gap containing a random time ~ x f(x)/E[G]
ok("P9 renewal-weighted bias == (E[G^2]/E[G])/2 * H", sp.simplify(bias_lb - EG2/EG/2*H) == 0)
ok("P9 E[G^2]/E[G] >= E[G] (so the mean gap understates)", sp.simplify(EG2/EG - EG - p*(1 - p)*(g1 - g2)**2/EG) == 0)
# P10 lift-to-drag: mass and mu cancel
mu, g, kL, kD = sp.symbols('mu g kappa_L kappa_D', positive=True)
c0, c1 = mu*g, mu*kL
ok("P10 (c1/kD)(g/c0) == kL/kD", sp.simplify(c1/kD*g/c0 - kL/kD) == 0)
# P11 load sensitivity (linear, the Magic Formula form): slope of a_y in v^2 is marginal grip, not mu
mu0, mu1, v2 = sp.symbols('mu0 mu1 v2', positive=True)
X = g + kL*v2                                             # vertical load per unit mass; Fz/Fz0 = X/g
ay = (mu0 - mu1*X/g)*X
Fz = sp.symbols('Fz', positive=True)
marg = sp.diff((mu0 - mu1*Fz)*Fz, Fz).subs(Fz, X/g)       # d(mu Fz)/dFz in normalised load
ok("P11 d a_y/d v^2 == kappa_L * (mu + Fz dmu/dFz)", sp.simplify(sp.diff(ay, v2) - kL*marg) == 0)
# P12 mass drift over a race: P/m, CdA/m, ClA/m all scale with 1/m; mu*g and gradient do not; their ratios are mass-free
m0, m1, P, CdA, ClA, rh = sp.symbols('m0 m1 P CdA ClA rho_air', positive=True)
drift = lambda q: sp.simplify((q/m1)/(q/m0))
ok("P12 P/m, CdA/m, ClA/m drift by the same factor m0/m1", drift(P) == m0/m1 and drift(CdA) == m0/m1 and drift(ClA) == m0/m1)
ok("P12 L/D and P/CdA are mass-free", sp.simplify((ClA/m1)/(CdA/m1) - ClA/CdA) == 0 and sp.simplify((P/m1)/(CdA/m1) - P/CdA) == 0)
# P13 traction with longitudinal load transfer: a(1 - mu_x h/l) = mu_x(g w_r + kL r_a v^2)
mux, h, l, wr, ra, ax = sp.symbols('mu_x h l w_r r_a a_x', positive=True)
axLT = sp.solve(sp.Eq(ax, mux*(g*wr + kL*ra*v2 + ax*h/l)), ax)[0]
ok("P13 a_x,LT == mu_x(g w_r + kL r_a v^2)/(1 - mu_x h/l)", sp.simplify(axLT - mux*(g*wr + kL*ra*v2)/(1 - mux*h/l)) == 0)
z_mu, z_h, z_l, z_base = z3.Reals('z_mu z_h z_l z_base')
sol = z3.Solver()
sol.add(z_mu > 0, z_h > 0, z_l > 0, z_mu*z_h < z_l, z_base > 0)
sol.add(z3.Not(z_mu*z_base/(1 - z_mu*z_h/z_l) > z_mu*z_base))
ok("P13 load-transfer limit > MM 4.1 limit whenever 0 < mu h/l < 1 (Z3)", sol.check() == z3.unsat)
# P14 Part 1 S9: start-fuel error shifts the offset, not the slope; burn-rate error moves the slope
c, sk, F0, bu, nlap, dF, db = sp.symbols('c s_k F0 b nlap dF db', real=True)
t = lambda F, B, N: c + sk*(F - B*(N - 1))
ok("P14 slope independent of start fuel", sp.expand((t(F0 + dF, bu, nlap + 1) - t(F0 + dF, bu, nlap)) - (t(F0, bu, nlap + 1) - t(F0, bu, nlap))) == 0)
ok("P14 burn-rate error changes slope by -s*db", sp.expand((t(F0, bu + db, nlap + 1) - t(F0, bu + db, nlap)) - (t(F0, bu, nlap + 1) - t(F0, bu, nlap)) + sk*db) == 0)
# P15 Prais-Winsten: P^T P == Sigma^{-1} for AR(1) with innovation variance 1 (n = 5, symbolic rho)
rr = sp.symbols('r', real=True)
N = 5
Sig = sp.Matrix(N, N, lambda i, j: rr**abs(i - j))/(1 - rr**2)   # covariance in innovation units
Pm = sp.zeros(N, N)
Pm[0, 0] = sp.sqrt(1 - rr**2)
for i in range(1, N):
    Pm[i, i] = 1; Pm[i, i - 1] = -rr
ok("P15 Prais-Winsten P'P == Sigma^-1 (Sigma in innovation-variance units)", sp.simplify(Pm.T*Pm*Sig - sp.eye(N)) == sp.zeros(N, N))
# P16 Part 1 S4 load transfer: Fo - Fi = 2 m a_y h / t
Fo, Fi, mm, ayy, tw = sp.symbols('Fo Fi m a_y t', positive=True)
ok("P16 moment balance m a_y h = (Fo-Fi) t/2", sp.simplify(sp.solve(sp.Eq(mm*ayy*h, (Fo - Fi)*tw/2), Fo)[0] - Fi - 2*mm*ayy*h/tw) == 0)
# P17 MM 5 step 5: under constant acceleration over a step, dt = 2 ds / (v_i + v_{i+1}) exactly
vi, ac, dss, sv = sp.symbols('v_i a ds s', positive=True)
t_exact = sp.integrate(1/sp.sqrt(vi**2 + 2*ac*sv), (sv, 0, dss))
ok("P17 dt == 2 ds/(v_i + v_i+1) under constant acceleration", sp.simplify(t_exact - 2*dss/(vi + sp.sqrt(vi**2 + 2*ac*dss))) == 0)
# P18 lateral load transfer: wheel loads F/2 +- d with d = mu h F / t give sum Fz^2 = F^2/2 (1 + (2 mu h/t)^2),
# so the load-sensitivity loss (mu1/Fz0) sum Fz^2 grows by that factor over equal loads
FF, mul, hh, tt = sp.symbols('F mu h t', positive=True)
dd = mul*hh*FF/tt
ok("P18 sum Fz^2 == F^2/2 (1 + (2 mu h/t)^2)", sp.simplify((FF/2 + dd)**2 + (FF/2 - dd)**2 - FF**2/2*(1 + (2*mul*hh/tt)**2)) == 0)

# ---------------------------------------------------------------- third pass (proposed revision)
# P19 SC laps: within a stint, effective age a_i = a0 + sum_{j<i} omega_j and fuel burnt u_i = u0 + sum_{j<i} phi_j.
# With an intercept, the columns are collinear iff omega_j = c phi_j for every lap j of the stint. Shown for a
# 5-lap stint: rank of [1, a, u] is 2 exactly when the increments are proportional.
w1, w2, w3, w4, p1, p2, p3, p4, a0s, u0s = sp.symbols('w1 w2 w3 w4 p1 p2 p3 p4 a0 u0', real=True)
a_col = [a0s, a0s + w1, a0s + w1 + w2, a0s + w1 + w2 + w3, a0s + w1 + w2 + w3 + w4]
u_col = [u0s, u0s + p1, u0s + p1 + p2, u0s + p1 + p2 + p3, u0s + p1 + p2 + p3 + p4]
M = sp.Matrix([[1, a_col[i], u_col[i]] for i in range(5)])
cc = sp.symbols('c', real=True)
M_prop = M.subs({w1: cc*p1, w2: cc*p2, w3: cc*p3, w4: cc*p4})
ok("P19 proportional increments -> rank 2 (collinear)", M_prop.rank(simplify=True) == 2)
M_one = M.subs({w1: 1, w2: sp.Rational(3, 10), w3: 1, w4: 1, p1: 1, p2: sp.Rational(1, 2), p3: 1, p4: 1})
ok("P19 an SC lap with omega/phi != 1 -> rank 3 (separable)", M_one.rank() == 3)
M_cnt = M.subs({w1: 1, w2: 1, w3: 1, w4: 1, p1: 1, p2: 1, p3: 1, p4: 1})
ok("P19 MM counting (all increments 1) -> rank 2", M_cnt.rank() == 2)
# P20 Student-t as a scale mixture: e | lam ~ N(0, s2/lam), lam ~ Gamma(nu/2, rate nu/2)
#     => E[lam | e] = (nu + 1)/(nu + e^2/s2), the IRLS/EM weight of MM 3.1
lam, e_, s2_, nu_ = sp.symbols('lambda e s2 nu', positive=True)
kern = lam**(nu_/2 - 1)*sp.exp(-nu_*lam/2) * sp.sqrt(lam)*sp.exp(-lam*e_**2/(2*s2_))
num = sp.integrate(lam*kern, (lam, 0, sp.oo), conds='none'); den = sp.integrate(kern, (lam, 0, sp.oo), conds='none')
ok("P20 E[lambda | e] == (nu+1)/(nu + e^2/s2)", sp.simplify(sp.expand_func(sp.simplify(sp.gammasimp(num/den))) - (nu_ + 1)/(nu_ + e_**2/s2_)) == 0)
# P21 ideal brake balance: if both axles reach their limit, longitudinal load transfer cancels:
#     front mu(g wf + kLf v^2 + a h/l) + rear mu(g wr + kLr v^2 - a h/l) = mu(g + kL v^2)
gg, wf_, kLf, kLr, vv, aa_, hh2, ll2, muu = sp.symbols('g w_f kLf kLr v a h l mu', positive=True)
front = muu*(gg*wf_ + kLf*vv**2 + aa_*hh2/ll2); rear = muu*(gg*(1 - wf_) + kLr*vv**2 - aa_*hh2/ll2)
ok("P21 ideal balance: total braking grip == mu(g + kL v^2)", sp.simplify(front + rear - muu*(gg + (kLf + kLr)*vv**2)) == 0)
# P22 fixed brake balance beta (front share): front-limited b solves beta b = mu(g wf + kLf v^2 + b h/l)
bb_, beta_ = sp.symbols('b beta', positive=True)
bf = sp.solve(sp.Eq(beta_*bb_, muu*(gg*wf_ + kLf*vv**2 + bb_*hh2/ll2)), bb_)[0]
br = sp.solve(sp.Eq((1 - beta_)*bb_, muu*(gg*(1 - wf_) + kLr*vv**2 - bb_*hh2/ll2)), bb_)[0]
ok("P22 front-limited b == mu(g wf + kLf v^2)/(beta - mu h/l)", sp.simplify(bf - muu*(gg*wf_ + kLf*vv**2)/(beta_ - muu*hh2/ll2)) == 0)
ok("P22 rear-limited b == mu(g wr + kLr v^2)/(1 - beta + mu h/l)", sp.simplify(br - muu*(gg*(1 - wf_) + kLr*vv**2)/(1 - beta_ + muu*hh2/ll2)) == 0)
beta_star = sp.solve(sp.Eq(bf, br), beta_)[0]
ok("P22 at the ideal beta both limits equal mu(g + kL v^2)", sp.simplify(bf.subs(beta_, beta_star) - muu*(gg + (kLf + kLr)*vv**2)) == 0)
# P23 reference mass: with P, CdA, ClA fixed, per-kg values at mass m are (value at m_ref) * m_ref/m;
#     mu*g is unchanged, so the cornering intercept is mass-free and the slope scales by m_ref/m
mr, mm2, ClA_, rho_ = sp.symbols('m_ref m ClA rho', positive=True)
kL_m = rho_*ClA_/(2*mm2); kL_ref = rho_*ClA_/(2*mr)
ok("P23 kappa_L(m) == kappa_L(m_ref) m_ref/m", sp.simplify(kL_m - kL_ref*mr/mm2) == 0)
# P24 apex with whole-km/h speed: each recorded sample >= v(t_i) - q >= v_min - q, so the recorded minimum
#     is >= v_min - q (q = half a km/h); the sampling part alone is >= 0. Z3: no counterexample.
vmin_, vi_, ri_, q_ = z3.Reals('vmin vi ri q')
sol = z3.Solver()
sol.add(q_ > 0, vi_ >= vmin_, ri_ >= vi_ - q_, ri_ <= vi_ + q_)
sol.add(z3.Not(ri_ >= vmin_ - q_))
ok("P24 recorded sample >= v_min - q (Z3)", sol.check() == z3.unsat)
sol2 = z3.Solver(); sol2.add(q_ > 0, vi_ >= vmin_, ri_ >= vi_ - q_, ri_ <= vi_ + q_, ri_ < vmin_)
ok("P24 a recorded minimum below the true one is possible (Z3: sat)", sol2.check() == z3.sat)
# P25 C5.2.5 partial-load limit: continuous at -50 kW, meets the C5.2.3 cap at (3000 - 869)/9.78 kW
Pe = sp.symbols('P_e', real=True)
ok("P25 9.78(-50) + 869 == 380 (continuity)", sp.nsimplify(sp.Rational(978, 100)*(-50) + 869) == 380)
ok("P25 crossing with 3000 MJ/h at P_e = 217.9 kW", abs(float(sp.solve(sp.Eq(sp.Rational(978, 100)*Pe + 869, 3000), Pe)[0]) - 217.9) < 0.05)
# P26 fuel term written causally: f r_i = f (T - lap_i) = -f (lap_i - 1) + f (T - 1); the constant joins b_d
TT2, lap_, ff_ = sp.symbols('T lap f', real=True)
ok("P26 f(T - lap) == -f(lap - 1) + f(T - 1)", sp.expand(ff_*(TT2 - lap_) - (-ff_*(lap_ - 1) + ff_*(TT2 - 1))) == 0)

# ---------------------------------------------------------------- fourth pass
# P27 longitudinal load transfer from a full pitch-moment balance about the CG (x forward, z up). Tyre force Fx and
# rolling resistance Frr act at the ground, drag FD at height hD, gravity at the CG on a slope theta; no pitch
# acceleration. Rear transfer = ((Fx - Frr) h + FD (hD - h)) / l: the TYRE force, not m * a_net.
m7, g7, h7, hD7, l7, b7 = sp.symbols('m g h h_D l b', positive=True)
Fx7, FD7, Frr7, th7, Fzf7, Fzr7, an7 = sp.symbols('F_x F_D F_rr theta F_zf F_zr a_net', real=True)
s7 = sp.solve([sp.Eq(m7*an7, Fx7 - Frr7 - FD7 - m7*g7*sp.sin(th7)), sp.Eq(Fzf7 + Fzr7, m7*g7*sp.cos(th7)),
               sp.Eq(-b7*Fzf7 + (l7 - b7)*Fzr7 - h7*Fx7 + h7*Frr7 - (hD7 - h7)*FD7, 0)], [an7, Fzf7, Fzr7], dict=True)[0]
tr7 = sp.simplify(s7[Fzr7] - m7*g7*sp.cos(th7)*b7/l7)
ok("P27 rear transfer == ((Fx - Frr) h + FD (hD - h))/l", sp.simplify(tr7 - ((Fx7 - Frr7)*h7 + FD7*(hD7 - h7))/l7) == 0)
ok("P27 at constant speed on the flat, drag at CG height: transfer == FD h / l, not 0 (m a_net h / l = 0)",
   sp.simplify(tr7.subs({hD7: h7, Frr7: 0, th7: 0, Fx7: FD7}) - FD7*h7/l7) == 0 and sp.simplify(s7[an7].subs({Frr7: 0, th7: 0, Fx7: FD7})) == 0)
# P28 traction limit with the ellipse factor e on the transferred load too:
#     u = mu e (A + ((u - c_rr g) h + kD v^2 (hD - h)) / l)  =>  u = mu e (A - c_rr g h/l + kD v^2 (hD - h)/l) / (1 - mu e h/l)
u8, mu8, e8, A8, crr8, kD8, v8 = sp.symbols('u mu e A c_rr kappa_D v', positive=True)
u8s = sp.solve(sp.Eq(u8, mu8*e8*(A8 + ((u8 - crr8*g7)*h7 + kD8*v8**2*(hD7 - h7))/l7)), u8)[0]
ok("P28 traction limit == mu e (A - crr g h/l + kD v^2 (hD-h)/l)/(1 - mu e h/l)",
   sp.simplify(u8s - mu8*e8*(A8 - crr8*g7*h7/l7 + kD8*v8**2*(hD7 - h7)/l7)/(1 - mu8*e8*h7/l7)) == 0)
# P29 Student-t: sigma^2 is a scale; Var = nu/(nu - 2) sigma^2 for nu > 2 (scale mixture: E[sigma^2/lambda])
lam9, nu9, s9 = sp.symbols('lambda nu s2', positive=True)
gam = (nu9/2)**(nu9/2)/sp.gamma(nu9/2)*lam9**(nu9/2 - 1)*sp.exp(-nu9*lam9/2)       # Gamma(nu/2, rate nu/2) density
E_inv = sp.integrate(gam/lam9, (lam9, 0, sp.oo), conds='none')
ok("P29 Var(t_nu with scale^2 s2) == nu/(nu-2) s2", sp.simplify(sp.gammasimp(s9*E_inv) - s9*nu9/(nu9 - 2)) == 0)
# P30 stationary AR(1) with heavy-tailed innovations: excess kurtosis = innovation excess * (1 - rho^2)/(1 + rho^2)
#     (cumulants: k4 sums with rho^4j, variance with rho^2j), so the first lap is not a scaled copy of the innovation law
#     (needs nu > 4 for a finite kurtosis; the cumulant sums are the geometric series below)
r0, K4, s20 = sp.symbols('rho kappa4 sigma2', positive=True)
jj = sp.symbols('j', integer=True, nonnegative=True)
r0v = sp.Rational(1, 2)                                  # the series are summed symbolically at rho = 1/2 and 7/10
ok_series = all(sp.simplify(sp.summation(rv**(2*jj), (jj, 0, sp.oo)) - 1/(1 - rv**2)) == 0 and
                sp.simplify(sp.summation(rv**(4*jj), (jj, 0, sp.oo)) - 1/(1 - rv**4)) == 0 for rv in (r0v, sp.Rational(7, 10)))
ok("P30 cumulant sums: sum rho^2j = 1/(1-rho^2), sum rho^4j = 1/(1-rho^4)", ok_series)
var_x = s20/(1 - r0**2); k4_x = K4/(1 - r0**4)
ok("P30 stationary excess kurtosis == innovation excess * (1-rho^2)/(1+rho^2)",
   sp.simplify(k4_x/var_x**2 - (K4/s20**2)*(1 - r0**2)/(1 + r0**2)) == 0)
rz = z3.Real('rz'); sol30 = z3.Solver(); sol30.add(rz > 0, rz < 1, z3.Not((1 - rz*rz)/(1 + rz*rz) < 1))
ok("P30 the factor is < 1 for 0 < rho < 1, so the laws differ (Z3)", sol30.check() == z3.unsat)
# P31 per-wheel load-sensitivity loss, general axle loads Ff, Fr and transfers dF, dR (loads Ff/2 +- dF, Fr/2 +- dR):
#     sum Fz^2 = (Ff^2 + Fr^2)/2 + 2 (dF^2 + dR^2). Relative to four equal loads F/4 the ratio is
#     4[(Ff^2+Fr^2)/2 + 2(dF^2+dR^2)]/F^2; it reduces to 1 + (2 mu h/t)^2 only for Ff = Fr = F/2 and dF = dR = mu h F/(2t)
Ff1, Fr1, dF1, dR1, F1, mu1_, h1_, t1_ = sp.symbols('F_f F_r d_F d_R F mu h t', positive=True)
S31 = sum(x**2 for x in (Ff1/2 + dF1, Ff1/2 - dF1, Fr1/2 + dR1, Fr1/2 - dR1))
ok("P31 sum Fz^2 == (Ff^2+Fr^2)/2 + 2(dF^2+dR^2)", sp.expand(S31 - ((Ff1**2 + Fr1**2)/2 + 2*(dF1**2 + dR1**2))) == 0)
R31 = 4*S31/(Ff1 + Fr1)**2
ok("P31 ratio reduces to 1 + (2 mu h/t)^2 at Ff = Fr, dF = dR = mu h F/(2t)",
   sp.simplify(R31.subs({Ff1: F1/2, Fr1: F1/2, dF1: mu1_*h1_*F1/(2*t1_), dR1: mu1_*h1_*F1/(2*t1_)}) - (1 + (2*mu1_*h1_/t1_)**2)) == 0)
ok("P31 an unequal axle split changes it (Ff = 0.45F, Fr = 0.55F, no transfer: ratio 1.01, not 1)",
   sp.nsimplify(R31.subs({Ff1: sp.Rational(45, 100)*F1, Fr1: sp.Rational(55, 100)*F1, dF1: 0, dR1: 0})) == sp.Rational(101, 100))
# P32 fixed brake balance with the per-axle ellipse, rolling resistance and drag height. Forward transfer per unit mass
#     = ((b + crr g) h + kD v^2 (h - hD)) / l, b the tyre braking force per unit mass (P27 with F_x = -m b).
b2, beta2, ef2, er2, wf2, kLf2, kLr2 = sp.symbols('b beta e_f e_r w_f kLf kLr', positive=True)
tr2 = ((b2 + crr8*g7)*h7 + kD8*v8**2*(h7 - hD7))/l7
bf2 = sp.solve(sp.Eq(beta2*b2, mu8*ef2*(g7*wf2 + kLf2*v8**2 + tr2)), b2)[0]
br2 = sp.solve(sp.Eq((1 - beta2)*b2, mu8*er2*(g7*(1 - wf2) + kLr2*v8**2 - tr2)), b2)[0]
ok("P32 front-limited b == mu e_f (g w_f + kLf v^2 + crr g h/l + kD v^2 (h-hD)/l)/(beta - mu e_f h/l)",
   sp.simplify(bf2 - mu8*ef2*(g7*wf2 + kLf2*v8**2 + crr8*g7*h7/l7 + kD8*v8**2*(h7 - hD7)/l7)/(beta2 - mu8*ef2*h7/l7)) == 0)
ok("P32 rear-limited b == mu e_r (g w_r + kLr v^2 - crr g h/l - kD v^2 (h-hD)/l)/(1 - beta + mu e_r h/l)",
   sp.simplify(br2 - mu8*er2*(g7*(1 - wf2) + kLr2*v8**2 - crr8*g7*h7/l7 - kD8*v8**2*(h7 - hD7)/l7)/(1 - beta2 + mu8*er2*h7/l7)) == 0)
ok("P32 reduces to P22 at e = 1, crr = 0, hD = h", sp.simplify(bf2.subs({ef2: 1, crr8: 0, hD7: h7}) - mu8*(g7*wf2 + kLf2*v8**2)/(beta2 - mu8*h7/l7)) == 0)
# P24b truncation to whole km/h: recorded >= v - 2q >= v_min - 2q (Z3), and the bound is reachable
sol24 = z3.Solver(); sol24.add(q_ > 0, vi_ >= vmin_, ri_ >= vi_ - 2*q_, ri_ <= vi_)
sol24.add(z3.Not(ri_ >= vmin_ - 2*q_))
ok("P24b truncation: recorded sample >= v_min - 2q (Z3)", sol24.check() == z3.unsat)

# ---------------------------------------------------------------- freeze, 25 November
# P33 expected (Fisher) information for the location of a Student-t with scale sigma: (nu + 1)/((nu + 3) sigma^2).
#     It is the per-row C in the 3.6 normal approximation; checked exactly at nu = 4 and nu = 7.
xx, sg = sp.symbols('x sigma', positive=True)
def t_info(nu):
    # substitute e = sigma sqrt(nu) x, so f(e) de = c sqrt(nu) (1 + x^2)^(-(nu+1)/2) dx and the score is
    # (nu + 1) e/(nu sigma^2 + e^2) = (nu + 1) x/(sqrt(nu) sigma (1 + x^2))
    c = sp.gamma(sp.Rational(nu + 1, 2))/(sp.gamma(sp.Rational(nu, 2))*sp.sqrt(nu*sp.pi))
    integrand = (nu + 1)**2*xx**2/(nu*sg**2*(1 + xx**2)**2)*c*sp.sqrt(nu)*(1 + xx**2)**(-sp.Rational(nu + 1, 2))
    return sp.simplify(2*sp.integrate(integrand, (xx, 0, sp.oo)))
ok("P33 Student-t location information == (nu+1)/((nu+3) sigma^2) at nu = 4 and 7",
   all(sp.simplify(t_info(nu) - sp.Rational(nu + 1, nu + 3)/sg**2) == 0 for nu in (4, 7)))
# P34 lap number against fuel burnt: rank of [1, lap, u] over a 6-lap stint is 2 on an all-green race (exactly
#     collinear) and 3 when one lap is neutralised with fuel weight phi = 1/2 (separable through that lap only)
laps = list(range(1, 7))
def u_col(phi_sc, sc_lap):
    u, out = 0, []
    for L in laps:
        out.append(u); u += (phi_sc if L == sc_lap else 1)
    return out
M_green = sp.Matrix([[1, L, x] for L, x in zip(laps, u_col(1, 3))])
M_sc = sp.Matrix([[1, L, x] for L, x in zip(laps, u_col(sp.Rational(1, 2), 3))])
ok("P34 all-green: rank [1, lap, u] == 2; one SC lap at phi = 1/2: rank 3", M_green.rank() == 2 and M_sc.rank() == 3)

lines = [("PASS " if passed else "FAIL ") + name for name, passed in res]
lines.append(f"\n{sum(p for _, p in res)}/{len(res)} passed")
print("\n".join(lines))
(RESULTS / "proofs_output.txt").write_text("\n".join(lines) + "\n")
