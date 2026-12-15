"""Bronze layer: store every vintage exactly as published, as text columns."""

import hashlib
import json
import urllib.request
from pathlib import Path

import duckdb

from .config import Vintage


def _quote(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def ingest(vintage: Vintage, root: Path, url: str | None = None) -> dict:
    """Download one vintage and write it as Parquet. Safe to call repeatedly."""
    folder = root / "bronze" / f"source={vintage.source}" / f"published={vintage.published}"
    manifest_path = folder / "manifest.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text())

    folder.mkdir(parents=True, exist_ok=True)
    csv_path = folder / "download.csv"
    with urllib.request.urlopen(url or vintage.url, timeout=120) as response:
        payload = response.read()
    csv_path.write_bytes(payload)

    parquet = folder / "data.parquet"
    con = duckdb.connect()
    # all_varchar: typing decisions belong to silver, where failures are recorded
    con.execute(
        f"COPY (SELECT * FROM read_csv({_quote(csv_path)}, header=true, all_varchar=true)) "
        f"TO {_quote(parquet)} (FORMAT parquet, COMPRESSION zstd)"
    )
    columns = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {_quote(parquet)}").fetchall()]
    rows = con.execute(f"SELECT count(*) FROM {_quote(parquet)}").fetchone()[0]
    con.close()
    csv_path.unlink()

    manifest = {
        "source": vintage.source,
        "published": vintage.published,
        "commit": vintage.commit,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "csv_bytes": len(payload),
        "rows": rows,
        "columns": columns,
    }
    # The manifest is written last: its presence marks a complete ingest.
    manifest_path.write_text(json.dumps(manifest, indent=1))
    return manifest


def parquet_path(vintage: Vintage, root: Path) -> Path:
    return (
        root / "bronze" / f"source={vintage.source}" / f"published={vintage.published}"
        / "data.parquet"
    )
