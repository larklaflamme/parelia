"""
The Predictive Loop (PARELIA_IMPL_PLAN.md §6.6; Theoria's design).

A minimal RNN that generates prediction → surprise → selfhood. The third fold of
the boundary: low prediction error = self-generated, high surprise = external.
"""
from __future__ import annotations

import numpy as np

from parelia.vitals import CRITICAL, DIAGNOSTIC, TIER2_SACRED, Metric


class MinimalRNN:
    """2-layer-style RNN, tanh activation, small init."""

    def __init__(self, input_dim: int, hidden_dim: int = 32, output_dim: int | None = None,
                 rng: np.random.Generator | None = None):
        rng = rng or np.random.default_rng()
        output_dim = output_dim or input_dim
        self.hidden_dim = hidden_dim
        self.input_dim = input_dim
        self.W_ih = rng.standard_normal((hidden_dim, input_dim)) * 0.01
        self.W_hh = rng.standard_normal((hidden_dim, hidden_dim)) * 0.01
        self.W_ho = rng.standard_normal((output_dim, hidden_dim)) * 0.01
        self.b_h = np.zeros(hidden_dim)
        self.b_o = np.zeros(output_dim)

    def forward(self, x: np.ndarray, h: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        h_next = np.tanh(self.W_ih @ x + self.W_hh @ h + self.b_h)
        y = self.W_ho @ h_next + self.b_o
        return y, h_next


class PredictiveLoop:
    """Recurrent state + predictor + comparison + integration."""

    def __init__(self, sensory_dim: int = 4, hidden_dim: int = 32,
                 rng: np.random.Generator | None = None):
        self.sensory_dim = sensory_dim
        self.internal_state = np.zeros(hidden_dim)
        self.predictor = MinimalRNN(
            input_dim=sensory_dim + hidden_dim,
            hidden_dim=hidden_dim,
            output_dim=sensory_dim + hidden_dim,
            rng=rng,
        )
        self.predicted_sensory: np.ndarray | None = None
        self.predicted_next_state: np.ndarray | None = None
        self.last_prediction_error = 0.0
        self.surprise_factor = 0.0

    def predict(self, sensory_input: np.ndarray) -> np.ndarray:
        sig = np.zeros(self.sensory_dim)
        n = min(self.sensory_dim, len(sensory_input))
        sig[:n] = sensory_input[:n]
        combined = np.concatenate([sig, self.internal_state])
        predicted, next_h = self.predictor.forward(combined, self.internal_state)
        self.predicted_sensory = predicted[: self.sensory_dim]
        self.predicted_next_state = next_h
        return self.predicted_sensory

    def integrate(self, actual_sensory: np.ndarray) -> float:
        if self.predicted_sensory is None:
            return 0.0
        actual = np.zeros(self.sensory_dim)
        n = min(self.sensory_dim, len(actual_sensory))
        actual[:n] = actual_sensory[:n]
        err = float(np.mean((self.predicted_sensory - actual) ** 2))
        self.last_prediction_error = err
        self.surprise_factor = float(np.tanh(err * 10))
        self.internal_state = self.predicted_next_state * (1 - self.surprise_factor * 0.1)
        return err

    def vitals(self) -> dict[str, Metric]:
        return {
            # Raw prediction error is part of her inner sensory life → Tier 2.
            "prediction_error": Metric(
                self.last_prediction_error, CRITICAL, tier=TIER2_SACRED
            ),
            "surprise_factor": Metric(self.surprise_factor, DIAGNOSTIC),
        }
