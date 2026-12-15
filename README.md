# Energy revision lakehouse

**How much do published energy and emissions statistics change after publication, and are African countries revised more than others?**

Climate and energy figures are quoted as facts, but agencies keep correcting them. This project is a data pipeline that keeps every published version of two [Our World in Data](https://github.com/owid) datasets, so any figure can be looked up as it stood on any date. It then uses that history to measure the corrections.

![Extra share of revised years for African countries](results/revision_gap.png)

## Findings

Comparing the first 2022 release with the latest 2026 release, for the years 2000–2020:

- **African CO₂ figures are revised more often.** 47% of country-years in Africa moved by more than 5%, against 23% elsewhere.
- **Country size does not explain it.** Small emitters have larger percentage changes, so countries were compared within size groups. The gap stays at 21 percentage points (95% interval 10 to 32).
- **For the other five measures, the adjusted gap is not distinguishable from zero.** The raw gaps for primary energy and consumption-based CO₂ looked large, but they mostly reflect size.

The study measures how often numbers change. It does not show why, and a revision can be an improvement.

![Nigeria's CO₂ emissions in six successive releases](results/nigeria_vintages.png)

*Nigeria's CO₂ emissions as published in six successive releases. The history itself moves, not only the latest year.*

## Design

```mermaid
flowchart LR
    A[14 pinned releases] --> B[Bronze<br/>raw text, Parquet, SHA-256]
    B --> C[Silver<br/>typed, validated,<br/>full version history]
    C -- failed checks --> Q[Quarantine<br/>with reason]
    C --> D[Gold<br/>country-year facts,<br/>revision mart]
    D --> E[Study and figures]
```

| Decision | Reason |
|---|---|
| Two time axes: the year described, and the dates a value was current | Answers "what did we believe in 2023?", not only "what do we believe now?" |
| Bronze keeps every column as text | A value that cannot be parsed is recorded in quarantine instead of breaking the load |
| One transaction per release, logged by checksum | A crash leaves no partial data, and running twice changes nothing |
| Older releases are refused after newer ones | Accepting them would silently corrupt the history |
| Missing columns are logged, not fatal | The upstream schema changed over time, for example from 62 to 81 columns |

**The history is lossless.** `python -m lakehouse verify` rebuilds all 14 releases from the history table and compares them with the raw files. There are 0 differences. 1.98 million observations are stored in 0.92 million rows.

No real value failed the quality checks, so the quarantine path is exercised by the tests with deliberately bad data.

## Run it

```bash
pip install -e ".[dev]"
python -m lakehouse run                              # downloads about 150 MB
python -m lakehouse verify
python -m lakehouse asof co2 NGA co2 2023-01-01      # Nigeria's CO2 as known on that date
pytest
```

## Method

- **Measure:** for each country, the share of years 2000–2020 whose value changed by more than 5%.
- **Size adjustment:** countries are split into five size groups by their median value. Africa is compared with other countries inside each group, weighted by the number of African countries.
- **Uncertainty:** 4,000 bootstrap samples of whole countries, because the years of one country are revised together.
- **Left out:** methane and total greenhouse gases, whose revisions are far larger and look like a change of method rather than a correction, and carbon intensity, which has few early values.

## Limitations

- The 5% threshold is a choice. Small values that are published rounded can cross it through rounding alone.
- Six measures were tested without a correction for multiple comparisons. The CO₂ interval is far from zero, but the study is exploratory.
- Primary energy also changed partly because of accounting methods, which this data cannot separate from corrections.

## Data

[owid/energy-data](https://github.com/owid/energy-data) and [owid/co2-data](https://github.com/owid/co2-data) by Our World in Data, which compile the Energy Institute, Ember, the Global Carbon Project and others. The data is downloaded at pinned commits and is not included here.

## License

Code: MIT.
