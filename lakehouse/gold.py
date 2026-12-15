"""Gold layer: analysis-ready tables built from the bitemporal observations."""

from .config import AFRICA

# Metrics compared in the revision study. Greenhouse-gas totals and methane are
# left out: their upstream source was replaced, so changes there are mostly a
# change of definition. Carbon intensity has too few early observations.
STUDY_METRICS = {
    "co2": ["co2", "oil_co2", "consumption_co2"],
    "energy": ["primary_energy_consumption", "electricity_generation", "electricity_demand"],
}


def build(con) -> None:
    con.execute("CREATE OR REPLACE TABLE africa AS SELECT unnest(?::VARCHAR[]) AS iso", [AFRICA])
    con.execute("""
        CREATE OR REPLACE TABLE fact_country_year AS
        SELECT iso, c.name AS country, iso IN (SELECT iso FROM africa) AS is_africa, year,
            max(value) FILTER (source='co2' AND metric='co2') AS co2_mt,
            max(value) FILTER (source='co2' AND metric='co2_per_capita') AS co2_t_per_capita,
            max(value) FILTER (source='energy' AND metric='electricity_generation') AS elec_twh,
            max(value) FILTER (source='energy' AND metric='solar_electricity') AS solar_twh,
            max(value) FILTER (source='energy' AND metric='hydro_electricity') AS hydro_twh,
            max(value) FILTER (source='energy' AND metric='fossil_electricity') AS fossil_twh,
            max(value) FILTER (source='energy' AND metric='renewables_share_elec')
                AS renewables_share_pct,
            max(value) FILTER (source='energy' AND metric='population') AS population
        FROM observation JOIN country c USING (iso)
        WHERE known_to IS NULL GROUP BY ALL
    """)
    # First-published versus current value, for keys present in the first vintage.
    con.execute("""
        CREATE OR REPLACE TABLE mart_revision AS
        WITH first_load AS (
            SELECT source, min(published) AS day FROM load_log GROUP BY 1
        ), versions AS (
            SELECT source, iso, year, metric, count(*) AS versions
            FROM observation GROUP BY ALL
        )
        SELECT f.source, f.metric, f.iso, f.year, f.value AS first_value,
               l.value AS current_value, v.versions,
               abs(l.value - f.value) / abs(f.value) AS relative_revision,
               f.iso IN (SELECT iso FROM africa) AS is_africa
        FROM observation f
        JOIN first_load fl ON fl.source = f.source AND fl.day = f.known_from
        JOIN observation l ON l.source = f.source AND l.iso = f.iso AND l.year = f.year
             AND l.metric = f.metric AND l.known_to IS NULL
        JOIN versions v ON v.source = f.source AND v.iso = f.iso AND v.year = f.year
             AND v.metric = f.metric
        WHERE f.value <> 0
    """)
