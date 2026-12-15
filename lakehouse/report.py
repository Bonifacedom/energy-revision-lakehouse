"""Write result tables and figures from the gold layer."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .study import revision_study

BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e7e7e7"
RAMP = ["#b6d5f8", "#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96"]
NAMES = {
    "co2": "CO₂ emissions", "oil_co2": "CO₂ from oil",
    "consumption_co2": "Consumption-based CO₂",
    "primary_energy_consumption": "Primary energy use",
    "electricity_generation": "Electricity generation",
    "electricity_demand": "Electricity demand",
}


def _style(ax):
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#c2c2c2")
    ax.tick_params(colors=MUTED, length=0)
    ax.set_axisbelow(True)


def write(con, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    study = revision_study(con)
    study.round(4).to_csv(out / "revision_study.csv", index=False)
    log = con.execute("SELECT * FROM load_log ORDER BY source, published").df()
    log.to_csv(out / "load_log.csv", index=False)
    stored = con.execute("SELECT count(*) FROM observation").fetchone()[0]
    summary = {
        "vintages": len(log),
        "observations_across_vintages": int(log["observations"].sum()),
        "rows_stored_in_history": stored,
        "storage_ratio": round(float(log["observations"].sum()) / stored, 2),
        "quarantined": int(log["quarantined"].sum()),
        "countries": con.execute("SELECT count(*) FROM country").fetchone()[0],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    _gap_figure(study, out / "revision_gap.png")
    _vintage_figure(con, out / "nigeria_vintages.png")


def _gap_figure(study, path):
    s = study.iloc[::-1].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    for off, key, color, label in [(0.14, "raw", MUTED, "Raw gap"),
                                   (-0.14, "adjusted", BLUE, "Adjusted for country size")]:
        y = s.index + off
        ax.hlines(y, s[f"{key}_lo"] * 100, s[f"{key}_hi"] * 100, color=color, lw=2)
        ax.plot(s[f"{key}_gap"] * 100, y, "o", ms=8, color=color, mec="white", mew=1.5,
                label=label)
    ax.axvline(0, color="#c2c2c2", lw=1)
    ax.set_yticks(s.index, [NAMES[m] for m in s["metric"]], color=INK)
    ax.set_xlabel("Extra share of years revised by more than 5%, Africa minus other countries "
                  "(percentage points)", color=MUTED, fontsize=9)
    ax.grid(axis="x", color=GRID, lw=0.8)
    _style(ax)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.4, 1.13), ncol=2,
              labelcolor=MUTED)
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def _vintage_figure(con, path, iso="NGA"):
    days = [r[0] for r in con.execute(
        "SELECT published::VARCHAR FROM load_log WHERE source='co2' ORDER BY 1").fetchall()]
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    days = days[-len(RAMP):]
    for color, day in zip(RAMP[-len(days):], days, strict=True):
        d = con.execute(
            "SELECT year, value FROM observation WHERE source='co2' AND metric='co2' AND iso=? "
            "AND year >= 2000 AND known_from <= ?::DATE AND (known_to IS NULL OR known_to > "
            "?::DATE) ORDER BY year", [iso, day, day]).df()
        ax.plot(d["year"], d["value"], color=color, lw=2, label=day[:7])
    ax.set_ylabel("Million tonnes of CO₂", color=MUTED)
    ax.set_ylim(0)
    ax.grid(axis="y", color=GRID, lw=0.8)
    _style(ax)
    ax.legend(title="Published", frameon=False, loc="lower right", ncol=2, labelcolor=MUTED)
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)
