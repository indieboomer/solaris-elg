"""Copied from SOLARIS scientific/generators/base.py (rev 761754f), Series only; see PROVENANCE.md.

Common data format for all time series in SOLARIS (synthetic and, later, real).

A ``Series`` is a uniformly or irregularly sampled scalar observable with optional
per-point uncertainties and quality flags, plus provenance metadata. Synthetic series are
always marked ``synthetic=True`` and can never be placed on the sky map.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Series:
    t: np.ndarray
    x: np.ndarray
    err: np.ndarray | None = None
    quality: np.ndarray | None = None          # 0 = good, >0 = flagged
    name: str = ""
    process_class: str = ""                      # A/B/C/D for synthetic, 'real' otherwise
    params: dict = field(default_factory=dict)
    seed: int | None = None
    synthetic: bool = True
    events: list = field(default_factory=list)   # known perturbations: {"t":..., "kind":..., ...}
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.t = np.asarray(self.t, dtype=float)
        self.x = np.asarray(self.x, dtype=float)
        if self.err is not None:
            self.err = np.asarray(self.err, dtype=float)
        if self.quality is not None:
            self.quality = np.asarray(self.quality, dtype=np.int32)

    def __len__(self):
        return len(self.x)

    @property
    def dt(self) -> float:
        d = np.diff(self.t)
        return float(np.median(d)) if len(d) else float("nan")

    def copy(self, **changes) -> "Series":
        kw = dict(t=self.t.copy(), x=self.x.copy(),
                  err=None if self.err is None else self.err.copy(),
                  quality=None if self.quality is None else self.quality.copy(),
                  name=self.name, process_class=self.process_class, params=dict(self.params),
                  seed=self.seed, synthetic=self.synthetic, events=list(self.events), meta=dict(self.meta))
        kw.update(changes)
        return Series(**kw)

    def to_dict(self, max_points: int | None = None) -> dict:
        idx = np.arange(len(self.x))
        if max_points and len(idx) > max_points:
            idx = np.linspace(0, len(idx) - 1, max_points).astype(int)

        def clean(a):
            a = np.asarray(a)[idx].astype(float)
            return [None if not np.isfinite(v) else float(v) for v in a]

        return {
            "name": self.name, "process_class": self.process_class, "params": self.params,
            "seed": self.seed, "synthetic": self.synthetic, "events": self.events, "meta": self.meta,
            "n": int(len(self.x)), "t": clean(self.t), "x": clean(self.x),
            "err": None if self.err is None else clean(self.err),
            "quality": None if self.quality is None else [int(q) for q in np.asarray(self.quality)[idx]],
        }
