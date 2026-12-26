from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.models.catalog import Dish, Restaurant
from app.schemas.catalog import DishSchema, RestaurantSchema

DatasetFormat = Literal["auto", "json", "csv"]


@dataclass
class EntityImportStats:
    source_file: str = ""
    records_read: int = 0
    inserted: int = 0
    skipped_existing: int = 0
    skipped_duplicate_in_source: int = 0
    skipped_invalid: int = 0
    total_in_db: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class SeedReport:
    dataset_dir: str
    format_used: str
    restaurants: EntityImportStats = field(default_factory=EntityImportStats)
    dishes: EntityImportStats = field(default_factory=EntityImportStats)

    def format_text(self) -> str:
        lines = [
            "=== Twiggy Genie Dataset Seed Report ===",
            f"Dataset dir : {self.dataset_dir}",
            f"Format used : {self.format_used}",
            "",
            "[Restaurants]",
            f"  Source file        : {self.restaurants.source_file}",
            f"  Records read       : {self.restaurants.records_read}",
            f"  Inserted           : {self.restaurants.inserted}",
            f"  Skipped (existing) : {self.restaurants.skipped_existing}",
            f"  Skipped (dup src)  : {self.restaurants.skipped_duplicate_in_source}",
            f"  Skipped (invalid)  : {self.restaurants.skipped_invalid}",
            f"  Total in DB        : {self.restaurants.total_in_db}",
            "",
            "[Dishes]",
            f"  Source file        : {self.dishes.source_file}",
            f"  Records read       : {self.dishes.records_read}",
            f"  Inserted           : {self.dishes.inserted}",
            f"  Skipped (existing) : {self.dishes.skipped_existing}",
            f"  Skipped (dup src)  : {self.dishes.skipped_duplicate_in_source}",
            f"  Skipped (invalid)  : {self.dishes.skipped_invalid}",
            f"  Total in DB        : {self.dishes.total_in_db}",
        ]
        all_errors = self.restaurants.errors + self.dishes.errors
        if all_errors:
            lines.append("")
            lines.append(f"[Warnings / Invalid Records] ({len(all_errors)} total, showing up to 10)")
            for err in all_errors[:10]:
                lines.append(f"  - {err}")
        lines.append("========================================")
        return "\n".join(lines)


def _load_records(file_path: Path) -> list[dict[str, Any]]:
    suffix = file_path.suffix.lower()
    if suffix == ".json":
        with file_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, list):
            raise ValueError(f"Expected a JSON array in {file_path}")
        return data
    if suffix == ".csv":
        with file_path.open("r", encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))
    raise ValueError(f"Unsupported dataset file format: {file_path.suffix}")


def _resolve_source_files(dataset_dir: Path, fmt: DatasetFormat) -> tuple[Path, Path, str]:
    if not dataset_dir.exists():
        raise FileNotFoundError(f"Dataset directory not found: {dataset_dir}")

    if fmt in ("auto", "json"):
        r_json = dataset_dir / "restaurants.json"
        d_json = dataset_dir / "dishes.json"
        if r_json.exists() and d_json.exists():
            return r_json, d_json, "json"
        if fmt == "json":
            raise FileNotFoundError(f"JSON dataset files missing in {dataset_dir}")

    r_csv = dataset_dir / "restaurants.csv"
    d_csv = dataset_dir / "dishes.csv"
    if r_csv.exists() and d_csv.exists():
        return r_csv, d_csv, "csv"

    raise FileNotFoundError(
        f"Expected restaurants.(json|csv) and dishes.(json|csv) in {dataset_dir}"
    )


def seed_database(
    db: Session,
    dataset_dir: Path | None = None,
    fmt: DatasetFormat = "auto",
) -> SeedReport:
    """Idempotently seed restaurants and dishes from JSON or CSV files.

    Running this function multiple times will not create duplicate records.
    Invalid rows and orphan dish references are safely skipped and recorded
    in the returned SeedReport.
    """
    target_dir = (dataset_dir or get_settings().resolved_dataset_dir).resolve()
    restaurants_file, dishes_file, format_used = _resolve_source_files(target_dir, fmt)

    report = SeedReport(dataset_dir=str(target_dir), format_used=format_used)
    report.restaurants.source_file = str(restaurants_file.name)
    report.dishes.source_file = str(dishes_file.name)

    # 1. Seed Restaurants
    raw_restaurants = _load_records(restaurants_file)
    report.restaurants.records_read = len(raw_restaurants)
    existing_restaurant_ids: set[str] = set(db.scalars(select(Restaurant.id)).all())
    seen_restaurant_ids: set[str] = set()

    for idx, row in enumerate(raw_restaurants):
        try:
            validated = RestaurantSchema.model_validate(row)
        except ValidationError as exc:
            report.restaurants.skipped_invalid += 1
            report.restaurants.errors.append(
                f"restaurants[{idx}] invalid: {exc.errors()[0]['loc']} - {exc.errors()[0]['msg']}"
            )
            continue

        if validated.id in seen_restaurant_ids:
            report.restaurants.skipped_duplicate_in_source += 1
            continue
        seen_restaurant_ids.add(validated.id)

        if validated.id in existing_restaurant_ids:
            report.restaurants.skipped_existing += 1
            continue

        db.add(Restaurant(**validated.model_dump()))
        existing_restaurant_ids.add(validated.id)
        report.restaurants.inserted += 1

    db.flush()

    # 2. Seed Dishes (preserving restaurant-dish FK relationship)
    raw_dishes = _load_records(dishes_file)
    report.dishes.records_read = len(raw_dishes)
    existing_dish_ids: set[str] = set(db.scalars(select(Dish.id)).all())
    seen_dish_ids: set[str] = set()

    for idx, row in enumerate(raw_dishes):
        try:
            validated = DishSchema.model_validate(row)
        except ValidationError as exc:
            report.dishes.skipped_invalid += 1
            report.dishes.errors.append(
                f"dishes[{idx}] invalid: {exc.errors()[0]['loc']} - {exc.errors()[0]['msg']}"
            )
            continue

        if validated.restaurant_id not in existing_restaurant_ids:
            report.dishes.skipped_invalid += 1
            report.dishes.errors.append(
                f"dishes[{idx}] id={validated.id!r} references missing restaurant_id={validated.restaurant_id!r}"
            )
            continue

        if validated.id in seen_dish_ids:
            report.dishes.skipped_duplicate_in_source += 1
            continue
        seen_dish_ids.add(validated.id)

        if validated.id in existing_dish_ids:
            report.dishes.skipped_existing += 1
            continue

        payload = validated.model_dump()
        payload["veg_type"] = validated.veg_type.value
        db.add(Dish(**payload))
        existing_dish_ids.add(validated.id)
        report.dishes.inserted += 1

    db.commit()

    report.restaurants.total_in_db = db.scalar(select(func.count()).select_from(Restaurant)) or 0
    report.dishes.total_in_db = db.scalar(select(func.count()).select_from(Dish)) or 0
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Twiggy Genie SQLite database from dataset files.")
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=None,
        help="Path to dataset directory (defaults to DATASET_DIR from config).",
    )
    parser.add_argument(
        "--format",
        dest="fmt",
        choices=["auto", "json", "csv"],
        default="auto",
        help="Input format to load (default: auto, prefers JSON).",
    )
    args = parser.parse_args()

    init_db()
    with SessionLocal() as db:
        report = seed_database(db, dataset_dir=args.dataset_dir, fmt=args.fmt)
    print(report.format_text())


if __name__ == "__main__":
    main()
