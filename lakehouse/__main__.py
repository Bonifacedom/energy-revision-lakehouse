"""Command line: python -m lakehouse {run,verify,asof}"""

import argparse
from pathlib import Path

from . import bronze, gold, report, silver
from .config import VINTAGES


def run(args) -> None:
    con = silver.connect(args.data / "lake.duckdb")
    for vintage in sorted(VINTAGES, key=lambda v: (v.published, v.source)):
        manifest = bronze.ingest(vintage, args.data)
        stats = silver.load(con, vintage, bronze.parquet_path(vintage, args.data),
                            manifest["sha256"])
        label = f"{vintage.source:>6} {vintage.published}"
        if stats is None:
            print(f"{label}  already loaded")
        else:
            print(f"{label}  +{stats['inserted']:,} new  ~{stats['changed']:,} changed  "
                  f"-{stats['withdrawn']:,} withdrawn  {stats['quarantined']:,} quarantined")
    gold.build(con)
    report.write(con, args.results)
    print(f"results written to {args.results}/")


def verify(args) -> None:
    """Rebuild every vintage from history and compare it with the raw file."""
    con = silver.connect(args.data / "lake.duckdb")
    total = 0
    for vintage in VINTAGES:
        n = silver.verify_reconstruction(con, vintage, bronze.parquet_path(vintage, args.data))
        total += n
        print(f"{vintage.source:>6} {vintage.published}  {n} differences")
    raise SystemExit(1 if total else 0)


def asof(args) -> None:
    con = silver.connect(args.data / "lake.duckdb")
    view = silver.as_of(con, args.source, args.date)
    print(view.filter(f"iso = '{args.iso.upper()[:3]}' AND metric = '{args.metric}'")
          .order("year DESC").limit(10))


def main() -> None:
    parser = argparse.ArgumentParser(prog="lakehouse")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--results", type=Path, default=Path("results"))
    sub = parser.add_subparsers(required=True)
    sub.add_parser("run", help="ingest, merge, build and report").set_defaults(func=run)
    sub.add_parser("verify", help="check history is lossless").set_defaults(func=verify)
    p = sub.add_parser("asof", help="show a series as it was known on a date")
    p.add_argument("source", choices=["energy", "co2"])
    p.add_argument("iso")
    p.add_argument("metric")
    p.add_argument("date")
    p.set_defaults(func=asof)
    args = parser.parse_args()
    args.data.mkdir(parents=True, exist_ok=True)
    args.func(args)


if __name__ == "__main__":
    main()
