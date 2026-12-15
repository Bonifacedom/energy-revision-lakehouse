"""Silver layer: typed, validated, bitemporal observations.

`observation` has two time axes:
  * `year`                  - the year the statistic describes
  * `known_from`/`known_to` - the publication dates between which that value
                              was the current one (`known_to` NULL = still is)
"""

from pathlib import Path

import duckdb

from .config import METRICS, Vintage

DDL = """
CREATE TABLE IF NOT EXISTS observation (
    source VARCHAR NOT NULL, iso VARCHAR NOT NULL, year INTEGER NOT NULL,
    metric VARCHAR NOT NULL, value DOUBLE NOT NULL,
    known_from DATE NOT NULL, known_to DATE
);
CREATE TABLE IF NOT EXISTS country (iso VARCHAR PRIMARY KEY, name VARCHAR, named_at DATE);
CREATE TABLE IF NOT EXISTS quarantine (
    source VARCHAR, published DATE, iso VARCHAR, year VARCHAR, metric VARCHAR,
    raw_value VARCHAR, reason VARCHAR
);
CREATE TABLE IF NOT EXISTS load_log (
    source VARCHAR, published DATE, sha256 VARCHAR, bronze_rows BIGINT,
    aggregate_rows BIGINT, observations BIGINT, inserted BIGINT, changed BIGINT,
    withdrawn BIGINT, quarantined BIGINT, missing_metrics VARCHAR,
    PRIMARY KEY (source, published)
);
"""


class OutOfOrderVintage(ValueError):
    """Raised when a vintage older than the latest loaded one arrives."""


def connect(path: Path | str) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(path))
    con.execute(DDL)
    return con


def load(con, vintage: Vintage, parquet: Path, sha256: str) -> dict | None:
    """Merge one vintage in a single transaction. Returns None if already loaded."""
    source, day = vintage.source, vintage.published
    seen = con.execute(
        "SELECT sha256 FROM load_log WHERE source = ? AND published = ?", [source, day]
    ).fetchone()
    if seen:
        if seen[0] != sha256:
            raise ValueError(f"{source} {day} was loaded before with different contents")
        return None
    latest = con.execute(
        "SELECT max(published)::VARCHAR FROM load_log WHERE source = ?", [source]
    ).fetchone()[0]
    if latest and latest > day:
        raise OutOfOrderVintage(f"{source} {day} is older than loaded vintage {latest}")

    con.execute("BEGIN")
    try:
        stats = _merge(con, source, day, parquet, sha256)
        con.execute("COMMIT")
        return stats
    except Exception:
        con.execute("ROLLBACK")
        raise


def _merge(con, source, day, parquet, sha256) -> dict:
    file = "'" + str(parquet).replace("'", "''") + "'"
    available = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {file}").fetchall()}
    missing_keys = {"iso_code", "country", "year"} - available
    if missing_keys:
        raise ValueError(f"{source} {day} lacks key columns {sorted(missing_keys)}")
    rules = METRICS[source]
    metrics = [m for m in rules if m in available]
    missing = [m for m in rules if m not in available]
    if not metrics:
        raise ValueError(f"{source} {day} has none of the tracked metrics")

    bronze_rows = con.execute(f"SELECT count(*) FROM {file}").fetchone()[0]
    # World, regions and income groups have no ISO alpha-3 code.
    is_country = "regexp_full_match(coalesce(iso_code, ''), '[A-Z]{3}')"
    aggregates = con.execute(
        f"SELECT count(*) FROM {file} WHERE NOT {is_country}"
    ).fetchone()[0]

    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE long AS
        SELECT iso_code AS iso, year AS raw_year, metric, raw_value
        FROM (SELECT iso_code, year, {", ".join(metrics)} FROM {file} WHERE {is_country})
        UNPIVOT (raw_value FOR metric IN ({", ".join(metrics)}))
    """)
    con.execute("CREATE OR REPLACE TEMP TABLE rule (metric VARCHAR, lo DOUBLE, hi DOUBLE)")
    con.executemany("INSERT INTO rule VALUES (?, ?, ?)", [(m, *rules[m]) for m in metrics])
    con.execute("""
        CREATE OR REPLACE TEMP TABLE checked AS
        WITH typed AS (
            SELECT l.*, try_cast(raw_year AS INTEGER) AS year,
                   try_cast(raw_value AS DOUBLE) AS value, lo, hi,
                   count(*) OVER (PARTITION BY iso, raw_year, l.metric) AS copies
            FROM long l JOIN rule USING (metric)
        )
        SELECT iso, raw_year, year, metric, raw_value, value,
            CASE
                WHEN year IS NULL THEN 'year is not an integer'
                WHEN year > year(?::DATE) THEN 'year is after publication'
                WHEN value IS NULL OR NOT isfinite(value) THEN 'value is not a number'
                WHEN copies > 1 THEN 'duplicate key'
                WHEN value < lo THEN 'below allowed minimum'
                WHEN value > hi THEN 'above allowed maximum'
            END AS reason
        FROM typed
    """, [day])
    con.execute("""
        INSERT INTO quarantine
        SELECT ?, ?::DATE, iso, raw_year, metric, raw_value, reason
        FROM checked WHERE reason IS NOT NULL
    """, [source, day])
    con.execute("""
        CREATE OR REPLACE TEMP TABLE diff AS
        SELECT coalesce(n.iso, o.iso) AS iso, coalesce(n.year, o.year) AS year,
               coalesce(n.metric, o.metric) AS metric, n.value AS new_value,
               CASE WHEN o.iso IS NULL THEN 'inserted'
                    WHEN n.iso IS NULL THEN 'withdrawn'
                    WHEN n.value <> o.value THEN 'changed' END AS action
        FROM (SELECT iso, year, metric, value FROM checked WHERE reason IS NULL) n
        FULL JOIN (
            SELECT iso, year, metric, value FROM observation
            WHERE source = ? AND known_to IS NULL
        ) o ON n.iso = o.iso AND n.year = o.year AND n.metric = o.metric
    """, [source])
    con.execute("""
        UPDATE observation SET known_to = ?::DATE
        FROM diff d
        WHERE observation.source = ? AND observation.known_to IS NULL
          AND observation.iso = d.iso AND observation.year = d.year
          AND observation.metric = d.metric AND d.action IN ('changed', 'withdrawn')
    """, [day, source])
    con.execute("""
        INSERT INTO observation
        SELECT ?, iso, year, metric, new_value, ?::DATE, NULL
        FROM diff WHERE action IN ('changed', 'inserted')
    """, [source, day])
    con.execute(f"""
        INSERT INTO country
        SELECT iso_code, min(country), ?::DATE FROM {file} WHERE {is_country} GROUP BY 1
        ON CONFLICT (iso) DO UPDATE SET name = excluded.name, named_at = excluded.named_at
        WHERE excluded.named_at >= country.named_at
    """, [day])

    actions = dict(con.execute(
        "SELECT action, count(*) FROM diff WHERE action IS NOT NULL GROUP BY 1").fetchall())
    good, bad = con.execute(
        "SELECT count(*) FILTER (reason IS NULL), count(*) FILTER (reason IS NOT NULL) "
        "FROM checked").fetchone()
    row = [source, day, sha256, bronze_rows, aggregates, good, actions.get("inserted", 0),
           actions.get("changed", 0), actions.get("withdrawn", 0), bad, ",".join(missing)]
    con.execute("INSERT INTO load_log VALUES (?,?,?,?,?,?,?,?,?,?,?)", row)
    return dict(zip(["source", "published", "sha256", "bronze_rows", "aggregate_rows",
                     "observations", "inserted", "changed", "withdrawn", "quarantined",
                     "missing_metrics"], row, strict=True))


def as_of(con, source: str, day: str):
    """The dataset exactly as a reader would have seen it on `day`."""
    return con.sql(
        "SELECT iso, year, metric, value FROM observation WHERE source = $s "
        "AND known_from <= $d::DATE AND (known_to IS NULL OR known_to > $d::DATE)",
        params={"s": source, "d": day},
    )


def verify_reconstruction(con, vintage: Vintage, parquet: Path) -> int:
    """Count differences between a vintage rebuilt from history and its raw file.

    Only quarantined values may differ, and those are excluded explicitly.
    """
    rules = METRICS[vintage.source]
    file = "'" + str(parquet).replace("'", "''") + "'"
    available = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {file}").fetchall()}
    metrics = ", ".join(m for m in rules if m in available)
    as_of(con, vintage.source, vintage.published).create_view("rebuilt", replace=True)
    raw = f"""
        SELECT l.iso, l.year, l.metric, l.value FROM (
            SELECT iso_code AS iso, try_cast(year AS INTEGER) AS year, year AS raw_year,
                   metric, try_cast(raw_value AS DOUBLE) AS value
            FROM (SELECT iso_code, year, {metrics} FROM {file}
                  WHERE regexp_full_match(coalesce(iso_code, ''), '[A-Z]{{3}}'))
            UNPIVOT (raw_value FOR metric IN ({metrics}))
        ) l ANTI JOIN (
            SELECT * FROM quarantine WHERE source = '{vintage.source}'
            AND published = DATE '{vintage.published}'
        ) q ON q.iso = l.iso AND q.year = l.raw_year AND q.metric = l.metric
    """
    return con.execute(f"""
        SELECT (SELECT count(*) FROM (({raw}) EXCEPT ALL (SELECT * FROM rebuilt)))
             + (SELECT count(*) FROM ((SELECT * FROM rebuilt) EXCEPT ALL ({raw})))
    """).fetchone()[0]
