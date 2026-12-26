"""Initialize database tables and seed from the supplied dataset."""

from pathlib import Path
import argparse

from app.database import SessionLocal, init_db
from app.seed.seed_db import DatasetFormat, seed_database


def initialize_and_seed(dataset_dir: Path | None = None, fmt: DatasetFormat = "auto") -> None:
    init_db()
    with SessionLocal() as db:
        report = seed_database(db, dataset_dir=dataset_dir, fmt=fmt)
    print(report.format_text())


def main() -> None:
    parser = argparse.ArgumentParser(description="Create tables and seed Twiggy Genie database.")
    parser.add_argument("--dataset-dir", type=Path, default=None)
    parser.add_argument("--format", dest="fmt", choices=["auto", "json", "csv"], default="auto")
    args = parser.parse_args()
    initialize_and_seed(dataset_dir=args.dataset_dir, fmt=args.fmt)


if __name__ == "__main__":
    main()
