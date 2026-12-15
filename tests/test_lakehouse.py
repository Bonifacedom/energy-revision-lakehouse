import pytest

from lakehouse import bronze, gold, silver
from lakehouse.config import Vintage

HEADER = "country,year,iso_code,population,co2"


def publish(tmp_path, con, day, rows, header=HEADER):
    """Run one small CSV through bronze and silver, as a real vintage would be."""
    vintage = Vintage("co2", day, "test")
    csv = tmp_path / f"{day}.csv"
    csv.write_text("\n".join([header, *rows]) + "\n")
    manifest = bronze.ingest(vintage, tmp_path / "lake", url=csv.as_uri())
    parquet = bronze.parquet_path(vintage, tmp_path / "lake")
    return vintage, parquet, silver.load(con, vintage, parquet, manifest["sha256"])


@pytest.fixture
def con():
    return silver.connect(":memory:")


def test_history_is_lossless_across_insert_change_and_withdrawal(tmp_path, con):
    loads = [
        publish(tmp_path, con, "2022-01-01",
                ["Nigeria,2000,NGA,100,10", "Ghana,2000,GHA,50,5", "World,2000,,999,99"]),
        publish(tmp_path, con, "2023-01-01", ["Nigeria,2000,NGA,100,12", "Kenya,2000,KEN,40,4"]),
        publish(tmp_path, con, "2024-01-01", ["Nigeria,2000,NGA,100,10", "Ghana,2000,GHA,50,5"]),
    ]
    assert loads[1][2]["changed"] == 1
    assert loads[1][2]["withdrawn"] == 2  # Ghana's two metrics
    assert loads[0][2]["aggregate_rows"] == 1
    for vintage, parquet, _ in loads:
        assert silver.verify_reconstruction(con, vintage, parquet) == 0


def test_verification_detects_corrupted_history(tmp_path, con):
    vintage, parquet, _ = publish(tmp_path, con, "2022-01-01", ["Nigeria,2000,NGA,100,10"])
    con.execute("UPDATE observation SET value = value + 1 WHERE metric = 'co2'")
    assert silver.verify_reconstruction(con, vintage, parquet) == 2


def test_loading_twice_changes_nothing(tmp_path, con):
    rows = ["Nigeria,2000,NGA,100,10"]
    publish(tmp_path, con, "2022-01-01", rows)
    before = con.execute("SELECT * FROM observation ORDER BY ALL").fetchall()
    assert publish(tmp_path, con, "2022-01-01", rows)[2] is None
    assert con.execute("SELECT * FROM observation ORDER BY ALL").fetchall() == before


def test_bad_values_are_quarantined_with_a_reason(tmp_path, con):
    vintage, parquet, stats = publish(tmp_path, con, "2022-01-01", [
        "Nigeria,2000,NGA,100,-3",
        "Nigeria,2001,NGA,abc,11",
        "Nigeria,2050,NGA,100,12",
        "Ghana,2000,GHA,50,5",
        "Ghana,2000,GHA,50,6",
    ])
    reasons = dict(con.execute("SELECT reason, count(*) FROM quarantine GROUP BY 1").fetchall())
    assert reasons == {"below allowed minimum": 1, "value is not a number": 1,
                       "year is after publication": 2, "duplicate key": 4}
    assert stats["observations"] == 2
    assert silver.verify_reconstruction(con, vintage, parquet) == 0


def test_older_vintage_is_refused(tmp_path, con):
    publish(tmp_path, con, "2023-01-01", ["Nigeria,2000,NGA,100,10"])
    with pytest.raises(silver.OutOfOrderVintage):
        publish(tmp_path, con, "2022-01-01", ["Nigeria,2000,NGA,100,9"])


def test_failed_load_rolls_back(tmp_path, con, monkeypatch):
    publish(tmp_path, con, "2022-01-01", ["Nigeria,2000,NGA,100,10"])
    merge = silver._merge

    def crash_after_merge(*args):
        merge(*args)
        raise RuntimeError("simulated crash")

    monkeypatch.setattr(silver, "_merge", crash_after_merge)
    with pytest.raises(RuntimeError):
        publish(tmp_path, con, "2023-01-01", ["Nigeria,2000,NGA,100,20"])
    assert con.execute("SELECT value, known_to FROM observation WHERE metric='co2'").fetchall() \
        == [(10.0, None)]
    assert con.execute("SELECT count(*) FROM load_log").fetchone()[0] == 1


def test_schema_drift_is_tolerated_and_logged(tmp_path, con):
    stats = publish(tmp_path, con, "2022-01-01", ["2000,NGA,extra,10,Nigeria"],
                    header="year,iso_code,new_column,co2,country")[2]
    assert stats["observations"] == 1
    assert "population" in stats["missing_metrics"]


def test_gold_compares_first_and_current_values(tmp_path, con):
    publish(tmp_path, con, "2022-01-01", ["Nigeria,2000,NGA,100,10"])
    publish(tmp_path, con, "2023-01-01", ["Nigeria,2000,NGA,100,12", "Kenya,2000,KEN,40,4"])
    gold.build(con)
    rows = con.execute(
        "SELECT iso, relative_revision, versions, is_africa FROM mart_revision "
        "WHERE metric='co2'").fetchall()
    assert rows == [("NGA", pytest.approx(0.2), 2, True)]  # Kenya had no first-vintage value
