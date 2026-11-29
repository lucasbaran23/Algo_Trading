"""Gaussian hidden Markov model (diagonal covariance) in NumPy: Baum-Welch fitting, forward filtering, one-step prediction.

Only `filter` (forward pass) and `predict` are used for trading decisions; they use observations up to t and never
look ahead. Smoothed (forward-backward) probabilities are used inside fitting only.
"""
from __future__ import annotations

import numpy as np


class GaussianHMM:
    def __init__(self, k: int = 3, iters: int = 60, tol: float = 1e-4, var_floor: float = 1e-3, seed: int = 0):
        self.k, self.iters, self.tol, self.var_floor, self.seed = k, iters, tol, var_floor, seed
        self.pi = self.A = self.mu = self.var = None

    # ------------------------------------------------------------------ emissions
    def _logb(self, X: np.ndarray) -> np.ndarray:
        """log N(x_t | mu_j, diag var_j) for every t, j -> (T, k)."""
        d = X[:, None, :] - self.mu[None, :, :]
        return -0.5 * (np.log(2 * np.pi * self.var)[None, :, :] + d * d / self.var[None, :, :]).sum(axis=2)

    def _init(self, X: np.ndarray) -> None:
        T, D = X.shape
        # deterministic start: split by quantiles of the first feature so state order is stable between refits
        q = np.quantile(X[:, 0], np.linspace(0, 1, self.k + 1))
        lab = np.clip(np.searchsorted(q[1:-1], X[:, 0]), 0, self.k - 1)
        self.mu = np.array([X[lab == j].mean(axis=0) if (lab == j).any() else X.mean(axis=0) for j in range(self.k)])
        self.var = np.array([np.maximum(X[lab == j].var(axis=0), self.var_floor) if (lab == j).sum() > 1 else X.var(axis=0) + self.var_floor
                             for j in range(self.k)])
        self.A = np.full((self.k, self.k), 0.1 / max(1, self.k - 1))
        np.fill_diagonal(self.A, 0.9)
        self.pi = np.full(self.k, 1.0 / self.k)

    # ------------------------------------------------------------------ inference
    def _forward(self, logb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        T = len(logb)
        alpha = np.zeros((T, self.k))
        c = np.zeros(T)
        m = logb.max(axis=1, keepdims=True)
        b = np.exp(logb - m)
        a = self.pi * b[0]
        c[0] = a.sum()
        alpha[0] = a / c[0]
        for t in range(1, T):
            a = (alpha[t - 1] @ self.A) * b[t]
            c[t] = a.sum()
            alpha[t] = a / c[t]
        return alpha, np.log(c) + m[:, 0]

    def fit(self, X: np.ndarray) -> "GaussianHMM":
        X = np.asarray(X, float)
        self._init(X)
        prev = -np.inf
        for _ in range(self.iters):
            logb = self._logb(X)
            alpha, logc = self._forward(logb)
            m = logb.max(axis=1, keepdims=True)
            b = np.exp(logb - m)
            T = len(X)
            beta = np.ones((T, self.k))
            c = np.exp(logc - m[:, 0])
            for t in range(T - 2, -1, -1):
                beta[t] = (self.A @ (b[t + 1] * beta[t + 1])) / c[t + 1]
            gamma = alpha * beta
            gamma /= gamma.sum(axis=1, keepdims=True)
            xi = np.zeros((self.k, self.k))
            for t in range(T - 1):
                x = alpha[t][:, None] * self.A * (b[t + 1] * beta[t + 1])[None, :] / c[t + 1]
                xi += x / x.sum()
            self.pi = gamma[0] / gamma[0].sum()
            self.A = xi / xi.sum(axis=1, keepdims=True)
            w = gamma.sum(axis=0)[:, None]
            self.mu = (gamma.T @ X) / w
            self.var = np.maximum((gamma.T @ (X * X)) / w - self.mu ** 2, self.var_floor)
            ll = float(logc.sum())
            if ll - prev < self.tol:
                break
            prev = ll
        self.loglik = prev
        return self

    def filter(self, X: np.ndarray) -> np.ndarray:
        """P(state_t | x_1..x_t) for every t (no look-ahead)."""
        alpha, _ = self._forward(self._logb(np.asarray(X, float)))
        return alpha

    def predict(self, filtered_last: np.ndarray) -> np.ndarray:
        """Markov step: P(state_{t+1} | x_1..x_t)."""
        return filtered_last @ self.A
