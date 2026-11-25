"""Pitch-moment balance for longitudinal load transfer, exact, to test the fourth review's claim B."""
import sympy as sp
m, g, h, hD, l, b = sp.symbols('m g h h_D l b', positive=True)      # b: CG to front axle distance
Fx, FD, Frr, th, Fzf, Fzr, anet = sp.symbols('F_x F_D F_rr theta F_zf F_zr a_net', real=True)
# Car on a slope theta (x up the slope). Forces: tyre force Fx at the ground (rear), rolling resistance Frr at the
# ground, drag FD at height hD, gravity at the CG (height h). Newton along x, and moment balance about the CG.
newton = sp.Eq(m*anet, Fx - Frr - FD - m*g*sp.sin(th))
normal = sp.Eq(Fzf + Fzr, m*g*sp.cos(th))
# moments about the CG, y component of r x F (x forward, z up; positive = nose down). No pitch acceleration and
# gravity acts at the CG, so the sum is zero. Front contact at (b, -h), rear at (-(l - b), -h), drag at height hD.
moment = sp.Eq(-b*Fzf + (l - b)*Fzr + (-h)*Fx + (-h)*(-Frr) + (hD - h)*(-FD), 0)
sol = sp.solve([newton, normal, moment], [anet, Fzf, Fzr], dict=True)[0]
static_r = m*g*sp.cos(th)*b/l
transfer_r = sp.simplify(sol[Fzr] - static_r)
print("rear load transfer =", transfer_r)
expected = ((Fx - Frr)*h + FD*(hD - h))/l
print("equals ((Fx - Frr) h + FD (hD - h))/l:", sp.simplify(transfer_r - expected) == 0)
review = m*sol[anet]*h/l
print("review's m*a_net*h/l equals it only if:", sp.solve(sp.Eq(transfer_r, review), FD))
# top-speed check: a_net = 0 on the flat with drag at the CG height: transfer = FD h / l, not zero
print("at a_net = 0, theta = 0, hD = h, Frr = 0:", sp.simplify(transfer_r.subs({hD: h, Frr: 0, th: 0}).subs(Fx, FD)))
