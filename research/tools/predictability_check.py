r"""How well can a trade's success be predicted from what the agent knows? (2026-11-08, the user's "probability" idea)

Out of sample (each half of the 4 years scored by a model fitted on the other half), with opposite_test.py's logistic
models: AUC (0.5 = a coin flip) and the Brier score against simply using the base rate, for
- a new v4 trade reaching its target (features: the reward's geometry, tier, a STRONG signal, squeeze fired), and
- an open trade reaching its target when an opposite trade fills (its R then, tier, hours open, side).
Plus the 4-year R a trade with and without each feature.

    .venv\Scripts\python -u research\tools\predictability_check.py
"""
from __future__ import annotations

import importlib.util
import statistics as st
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("opposite_test", HERE / "opposite_test.py")
ot = importlib.util.module_from_spec(spec)
sys.modules["opposite_test"] = ot
spec.loader.exec_module(ot)


def auc(y: list[float], p: list[float]) -> float:
    y_, p_ = np.asarray(y), np.asarray(p)
    pos, neg = p_[y_ == 1], p_[y_ == 0]
    order = np.argsort(np.r_[pos, neg])
    ranks = np.empty(len(order))
    ranks[order] = np.arange(1, len(order) + 1)
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def main() -> None:
    live = ot.ro(ot.LIVE)
    four = ot.sample_4y([dict(r) for r in live.execute("SELECT * FROM market_info")])
    pairs = ot.conflicts(four)
    m1, m2 = ot.train(four, pairs, 0, ot.SPLIT), ot.train(four, pairs, ot.SPLIT, ot.AUG)
    for label, model, a, b in (("2024-26 scored by the 2022-24 model", m1, ot.SPLIT, 10**15),
                               ("2022-24 scored by the 2024-26 model", m2, 0, ot.SPLIT)):
        news = [i for i in four.info.values() if a <= i.entry_time < b and i.status == "closed"]
        y = [float(i.exit_reason == "target") for i in news]
        p = [ot.predict(model.w_new, ot.x_new(i)) for i in news]
        geo = [ot.p_geo_new(i) for i in news]
        brier = float(np.mean((np.array(p) - np.array(y)) ** 2))
        base = float(np.mean((np.mean(y) - np.array(y)) ** 2))
        print(f"new trade, {label}: {len(y)} trades, target {np.mean(y):.1%}; AUC learned {auc(y, p):.3f},"
              f" geometry alone {auc(y, geo):.3f}; Brier {brier:.4f} vs base rate {base:.4f}")
        olds = [(o, m, t) for o, n, t, m in pairs if a <= t < b and o.status == "closed"]
        y = [float(o.exit_reason == "target") for o, _m, _t in olds]
        p = [ot.predict(model.w_old, ot.x_old(o, m, t)) for o, m, t in olds]
        geo = [ot.p_geo_old(o, m) for o, m, _t in olds]
        print(f"open trade at an opposite fill, {label}: {len(y)} pairs, target {np.mean(y):.1%}; AUC learned {auc(y, p):.3f},"
              f" geometry alone {auc(y, geo):.3f}")
    closed = [i for i in four.info.values() if i.status == "closed"]
    for name, f in (("tier A", lambda i: i.quality == "A"), ("STRONG signal", lambda i: i.strong), ("squeeze fired", lambda i: i.sqz)):
        w, wo = [i.r_net for i in closed if f(i)], [i.r_net for i in closed if not f(i)]
        print(f"   {name:14} with {len(w)} trades {st.mean(w):+.3f}R | without {len(wo)} {st.mean(wo):+.3f}R")


if __name__ == "__main__":
    main()
