"""THE WIZARD: hidden Markov model correctness and no look-ahead in regime forecasts."""
import numpy as np
import pandas as pd
import pytest

from app.wizard import engine as W
from app.wizard.hmm import GaussianHMM


def _chain(seed=1, n=1500):
    rng = np.random.default_rng(seed)
    A = np.array([[0.95, 0.05], [0.10, 0.90]])
    s = [0]
    for _ in range(n - 1):
        s.append(rng.choice(2, p=A[s[-1]]))
    s = np.array(s)
    X = np.c_[np.where(s == 0, -1.0, 1.5) + rng.normal(0, 0.7, n), np.where(s == 0, 0.0, 0.5) + rng.normal(0, 0.5, n),
              rng.normal(0, 1, n)]
    return X, s, A


def test_hmm_recovers_a_known_chain():
    X, s, A = _chain()
    h = GaussianHMM(2).fit(X)
    f = h.filter(X)
    acc = max(((f[:, 1] > 0.5) == s).mean(), ((f[:, 0] > 0.5) == s).mean())
    assert acc > 0.95
    assert np.allclose(sorted(np.diag(h.A)), sorted(np.diag(A)), atol=0.03)
    p = h.predict(f[-1])
    assert p.sum() == pytest.approx(1.0) and np.allclose(h.A.sum(axis=1), 1.0)


def test_filtering_never_uses_the_future():
    X, _, _ = _chain(2, 400)
    h = GaussianHMM(2).fit(X[:300])
    a = h.filter(X)[:250]
    X2 = X.copy()
    X2[250:] += 50.0                                   # wildly different future
    assert np.allclose(a, h.filter(X2)[:250])


def test_regime_forecasts_ignore_later_sessions():
    rng = np.random.default_rng(3)
    idx = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2024-01-01", periods=360)]
    obs = pd.DataFrame({"er": rng.uniform(0, 1, 360), "ac5": rng.normal(0, 0.2, 360), "vol": rng.normal(0, 0.3, 360)}, index=idx)
    f1 = W.forecasts(obs, "2024-08-01")
    obs2 = obs.copy()
    obs2.iloc[-40:] = obs2.iloc[-40:] * 5 + 3          # change only the last two months
    f2 = W.forecasts(obs2, "2024-08-01")
    early = [d for d in f1.index if d < obs.index[-40][:7] + "-01"]
    assert early and np.allclose(f1.loc[early, "p_TREND"], f2.loc[early, "p_TREND"])
    assert set(f1["regime"]) <= set(W.LABELS)
