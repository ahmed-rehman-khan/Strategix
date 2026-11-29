from typing import Any

import numpy as np


def fit_report(x: list[float], y: list[float], degree: int, grid: int = 80) -> dict[str, Any]:
    """Polynomial least-squares fit with R-squared and leave-one-out cross-validation error.

    x is centred and scaled first so high degrees stay numerically stable. Training R-squared never
    falls as the degree rises, but the cross-validation error eventually does: that is overfitting.
    """
    xs, ys = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    mu, sd = float(xs.mean()), float(xs.std()) or 1.0
    z = (xs - mu) / sd
    coef = np.polyfit(z, ys, degree)
    ss_res = float(np.sum((ys - np.polyval(coef, z)) ** 2))
    ss_tot = float(np.sum((ys - ys.mean()) ** 2)) or 1.0
    errors = []
    for i in range(len(z)):
        keep = np.arange(len(z)) != i
        c = np.polyfit(z[keep], ys[keep], degree)
        errors.append(float((np.polyval(c, z[i]) - ys[i]) ** 2))
    fit: list[dict[str, float]] = []
    if grid:
        gx = np.linspace(xs.min(), xs.max(), grid)
        fit = [{"x": round(float(a), 4), "y": round(float(b), 4)} for a, b in zip(gx, np.polyval(coef, (gx - mu) / sd))]
    return {
        "degree": degree,
        "r2": round(1 - ss_res / ss_tot, 4),
        "loo_rmse": round(float(np.sqrt(np.mean(errors))), 4),
        "fit": fit,
    }
