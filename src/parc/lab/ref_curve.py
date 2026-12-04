"""A self-consistent reference curve for the Lab's racing-line solvers (W5 spline line).

The old loaders smoothed only the CURVATURE of the raw centre line (a 60 m moving average) while the path that was
re-built from an optimised offset still sat on the raw positions. A solver then optimised on one track and every
independent re-evaluation measured another. Here the POSITIONS are smoothed (Gaussian low-pass of the closed centre
line, in the Fourier domain, so the loop stays closed), and curvature, its derivative, normals and arc length all come
analytically from that same smooth curve. Corridor bounds are the signed lateral distance from the smooth reference to
the RAW road edges, so a path that is legal on the reference is legal on the raw track.

All numbers (sigma) are ASSUMED processing choices; nothing is fitted. Lab frame: X, Y right-handed, curvature and
offsets positive LEFT of travel.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from parc.lab.track_io import LoadedTrack, load_tumftm_csv, load_world_track_data


@dataclass(frozen=True)
class ReferenceCurve:
    sigma_m: float
    length_m: float  # arc length of the smooth reference
    raw_length_m: float
    s_m: np.ndarray  # arc length at each fine point (strictly increasing, s[0] = 0)
    xy: np.ndarray  # (n, 2) smooth reference positions at the fine points
    kappa: np.ndarray  # 1/m, + left
    dkappa_ds: np.ndarray  # 1/m^2
    left_avail_m: np.ndarray  # distance reference -> raw LEFT road edge along the reference normal (conservative)
    right_avail_m: np.ndarray
    raw_xy: np.ndarray  # raw centre line at the same fine indices
    raw_left_w_m: np.ndarray
    raw_right_w_m: np.ndarray
    name: str = "reference"

    @property
    def max_abs_curvature(self) -> float:
        return float(np.max(np.abs(self.kappa)))

    def normal(self) -> np.ndarray:
        d = np.roll(self.xy, -1, axis=0) - np.roll(self.xy, 1, axis=0)
        t = d / np.hypot(d[:, 0], d[:, 1])[:, None]
        return np.column_stack([-t[:, 1], t[:, 0]])

    def at(self, s_m: np.ndarray, values: np.ndarray) -> np.ndarray:
        """Periodic linear interpolation of a fine-grid quantity at arc lengths ``s_m`` (fine grid is about 1 m)."""
        return np.interp(np.mod(s_m, self.length_m), self.s_m, values)


def _fourier_derivatives(z: np.ndarray, period: float, orders: tuple[int, ...]) -> list[np.ndarray]:
    n = len(z)
    k = 2.0 * np.pi * np.fft.fftfreq(n, d=period / n)
    f = np.fft.fft(z)
    return [np.fft.ifft((1j * k) ** o * f).real for o in orders]


def from_loaded(raw: LoadedTrack, *, sigma_m: float, name: str = "reference") -> ReferenceCurve:
    """Build the reference from a loader's fine (about 1 m) raw centre line."""
    xy_raw = raw.centreline_xy
    n = len(xy_raw)
    raw_len = raw.corridor.length_m
    du = raw_len / n  # parameter u: raw arc length
    k = 2.0 * np.pi * np.fft.fftfreq(n, d=du)
    gain = np.exp(-0.5 * (k * sigma_m) ** 2)
    xy = np.column_stack([np.fft.ifft(np.fft.fft(xy_raw[:, i]) * gain).real for i in range(2)])
    der = [_fourier_derivatives(xy[:, i], raw_len, (1, 2, 3)) for i in range(2)]
    d1 = np.column_stack([der[0][0], der[1][0]])
    d2 = np.column_stack([der[0][1], der[1][1]])
    d3 = np.column_stack([der[0][2], der[1][2]])
    sp = np.hypot(d1[:, 0], d1[:, 1])
    cross = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    kappa = cross / sp**3
    # d(kappa)/du with kappa = cross / sp^3; cross' = x'y''' - y'x''', sp' = (x'x'' + y'y'') / sp
    cross_p = d1[:, 0] * d3[:, 1] - d1[:, 1] * d3[:, 0]
    sp_p = (d1[:, 0] * d2[:, 0] + d1[:, 1] * d2[:, 1]) / sp
    dkappa_du = cross_p / sp**3 - 3.0 * cross * sp_p / sp**4
    dkappa_ds = dkappa_du / sp
    s = np.concatenate([[0.0], np.cumsum(0.5 * (sp[1:] + sp[:-1]) * du)])
    length = float(s[-1] + 0.5 * (sp[-1] + sp[0]) * du)
    # distance from the smooth reference to the raw edges: the raw width minus (plus) the reference's own displacement
    # from the raw centre line, measured along the raw normal at the nearest raw point, times cos(angle between normals)
    t = d1 / sp[:, None]
    nrm = np.column_stack([-t[:, 1], t[:, 0]])
    raw_n = raw.left_normal_xy
    lw, rw = raw.corridor.left_width_m, raw.corridor.right_width_m
    left = np.empty(n)
    right = np.empty(n)
    window = int(round(3.0 * sigma_m / du)) + 5
    offsets = np.arange(-window, window + 1)
    for i in range(n):
        idx = (i + offsets) % n
        j = idx[int(np.argmin(np.sum((xy_raw[idx] - xy[i]) ** 2, axis=1)))]
        disp = float(np.dot(xy[i] - xy_raw[j], raw_n[j]))
        cosphi = min(float(np.dot(nrm[i], raw_n[j])), 1.0)
        left[i] = (lw[j] - disp) * cosphi
        right[i] = (rw[j] + disp) * cosphi
    return ReferenceCurve(
        sigma_m=float(sigma_m),
        length_m=length,
        raw_length_m=float(raw_len),
        s_m=s,
        xy=xy,
        kappa=kappa,
        dkappa_ds=dkappa_ds,
        left_avail_m=left,
        right_avail_m=right,
        raw_xy=xy_raw,
        raw_left_w_m=lw,
        raw_right_w_m=rw,
        name=name,
    )


def load_reference(source: str, *, kind: str, sigma_m: float, fine_ds_m: float = 1.0) -> ReferenceCurve:
    """``kind``: "world_track_data" (a pack's track_data.json: positions p, road width w, both halves w/2) or "tumftm_csv"."""
    loader = {"world_track_data": load_world_track_data, "tumftm_csv": load_tumftm_csv}[kind]
    raw = loader(source, ds_m=fine_ds_m, curvature_window_m=0.0)
    return from_loaded(raw, sigma_m=sigma_m, name=raw.corridor.name)
