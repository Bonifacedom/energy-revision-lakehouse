"""Are statistics for African countries revised more than for other countries?

Small emitters have larger percentage revisions, and many African countries are
small emitters, so a raw comparison is confounded by size. The adjusted gap
compares countries within the same size quintile. Intervals come from a
bootstrap that resamples whole countries, because the years of one country are
revised together and are not independent.
"""

import numpy as np
import pandas as pd

from .gold import STUDY_METRICS

YEARS = (2000, 2020)
THRESHOLD = 0.05
QUINTILES = 5


def _country_table(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per country: share of its years revised by more than 5%."""
    table = frame.groupby("iso").agg(
        share=("relative_revision", lambda r: (r > THRESHOLD).mean()),
        size=("first_value", "median"),
        is_africa=("is_africa", "first"),
    )
    table["stratum"] = pd.qcut(table["size"].rank(method="first"), QUINTILES, labels=False)
    return table


def _gaps(share, africa, stratum) -> tuple[float, float]:
    """Raw gap, and size-adjusted gap weighted by African countries per stratum."""
    raw = share[africa].mean() - share[~africa].mean()
    total = weight = 0.0
    for s in range(QUINTILES):
        a, b = share[africa & (stratum == s)], share[~africa & (stratum == s)]
        if len(a) and len(b):
            total += len(a) * (a.mean() - b.mean())
            weight += len(a)
    return raw, total / weight if weight else np.nan


def revision_study(con, draws: int = 4000, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for source, metrics in STUDY_METRICS.items():
        for metric in metrics:
            frame = con.execute(
                "SELECT * FROM mart_revision WHERE source=? AND metric=? AND year BETWEEN ? AND ? "
                "ORDER BY iso, year", [source, metric, *YEARS]).df()
            if frame.empty:
                continue
            t = _country_table(frame)
            share, africa = t["share"].to_numpy(), t["is_africa"].to_numpy(dtype=bool)
            stratum = t["stratum"].to_numpy()
            raw, adjusted = _gaps(share, africa, stratum)
            boot = np.empty((draws, 2))
            for i in range(draws):
                pick = rng.integers(0, len(t), len(t))
                boot[i] = _gaps(share[pick], africa[pick], stratum[pick])
            lo, hi = np.nanpercentile(boot, [2.5, 97.5], axis=0)
            rows.append({
                "source": source, "metric": metric,
                "countries_africa": int(africa.sum()), "countries_other": int((~africa).sum()),
                "share_revised_africa": share[africa].mean(),
                "share_revised_other": share[~africa].mean(),
                "raw_gap": raw, "raw_lo": lo[0], "raw_hi": hi[0],
                "adjusted_gap": adjusted, "adjusted_lo": lo[1], "adjusted_hi": hi[1],
            })
    return pd.DataFrame(rows)
