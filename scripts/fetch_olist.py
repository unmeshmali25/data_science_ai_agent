"""Reproducible downloader for the 9 Olist Brazilian E-Commerce CSVs into data/raw/."""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data" / "raw"

OLIST_COMMIT_SHA = "d9e49802f3e92d09ee94ab9ccc5e457f207a8959"
DEFAULT_MIRRORS: tuple[str, ...] = (
    f"https://raw.githubusercontent.com/olist/work-at-olist-data/{OLIST_COMMIT_SHA}/datasets",
)

LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/v1"


@dataclass(frozen=True)
class TableSpec:
    filename: str
    required_columns: tuple[str, ...]
    expected_sha256: str | None = None


OLIST_TABLES: tuple[TableSpec, ...] = (
    TableSpec(
        filename="olist_customers_dataset.csv",
        required_columns=(
            "customer_id",
            "customer_unique_id",
            "customer_zip_code_prefix",
            "customer_city",
            "customer_state",
        ),
        expected_sha256="c26c17f59f3027a6a0dbeb8f1fa373c38f3323ecc84f225a8f4820e5bb288df8",
    ),
    TableSpec(
        filename="olist_geolocation_dataset.csv",
        required_columns=(
            "geolocation_zip_code_prefix",
            "geolocation_lat",
            "geolocation_lng",
            "geolocation_city",
            "geolocation_state",
        ),
        expected_sha256="b514f6fc991b9566aeba02aa5d67e2c3630f034b60a0e05aa0d082a3b66d88d6",
    ),
    TableSpec(
        filename="olist_order_items_dataset.csv",
        required_columns=(
            "order_id",
            "order_item_id",
            "product_id",
            "seller_id",
            "shipping_limit_date",
            "price",
            "freight_value",
        ),
        expected_sha256="4f6abdbbc94036d0df4a76fa0520c072e31a40119d70f7f370fba1e2285d2bcb",
    ),
    TableSpec(
        filename="olist_order_payments_dataset.csv",
        required_columns=(
            "order_id",
            "payment_sequential",
            "payment_type",
            "payment_installments",
            "payment_value",
        ),
        expected_sha256="61674868ed7b872aac3dcd95bf774448a88f6426b183f21be55f75af021ffdec",
    ),
    TableSpec(
        filename="olist_order_reviews_dataset.csv",
        required_columns=(
            "review_id",
            "order_id",
            "review_score",
            "review_comment_title",
            "review_comment_message",
            "review_creation_date",
            "review_answer_timestamp",
        ),
        expected_sha256="012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7",
    ),
    TableSpec(
        filename="olist_orders_dataset.csv",
        required_columns=(
            "order_id",
            "customer_id",
            "order_status",
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ),
        expected_sha256="8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf",
    ),
    TableSpec(
        filename="olist_products_dataset.csv",
        required_columns=(
            "product_id",
            "product_category_name",
            "product_weight_g",
            "product_length_cm",
            "product_height_cm",
            "product_width_cm",
        ),
        expected_sha256="3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc",
    ),
    TableSpec(
        filename="olist_sellers_dataset.csv",
        required_columns=(
            "seller_id",
            "seller_zip_code_prefix",
            "seller_city",
            "seller_state",
        ),
        expected_sha256="31eb9bd50d684526a78f2389413ce61841e97692de7b828fe7d956b534586312",
    ),
    TableSpec(
        filename="product_category_name_translation.csv",
        required_columns=(
            "product_category_name",
            "product_category_name_english",
        ),
        expected_sha256="a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278",
    ),
)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_header(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
    return [col.strip() for col in header]


def count_csv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        next(reader, None)  # skip header
        return sum(1 for _ in reader)


def is_valid_csv(path: Path, spec: TableSpec) -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False
    with path.open("rb") as fh:
        head = fh.read(len(LFS_POINTER_PREFIX) + 16)
    if head.startswith(LFS_POINTER_PREFIX) or head.lstrip().startswith(b"<"):
        return False
    try:
        header = parse_header(path)
    except (UnicodeDecodeError, csv.Error, OSError):
        return False
    if not set(spec.required_columns).issubset(set(header)):
        return False
    return spec.expected_sha256 is None or file_sha256(path) == spec.expected_sha256


def format_report(status: str, path: Path) -> str:
    size_bytes = path.stat().st_size
    size_mb = size_bytes / (1024 * 1024)
    rows = count_csv_rows(path)
    return (
        f"[{status}] {path.name:<40} "
        f"{rows:>10,} rows  {size_mb:>6.2f} MB  sha256={file_sha256(path)[:16]}..."
    )


def _download_from_url(client: httpx.Client, url: str, dest: Path, spec: TableSpec) -> None:
    with client.stream("GET", url) as resp:
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from {url}")

        chunks = resp.iter_bytes(chunk_size=1024 * 64)
        first = next(chunks, b"")
        if not first:
            raise RuntimeError(f"Empty response from {url}")
        if first.startswith(LFS_POINTER_PREFIX):
            raise RuntimeError(f"Received Git LFS pointer instead of CSV from {url}")
        if first.lstrip().startswith(b"<"):
            raise RuntimeError(f"Received HTML/XML payload instead of CSV from {url}")

        fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(first)
                for chunk in chunks:
                    fh.write(chunk)

            try:
                actual_header = parse_header(tmp_path)
            except (UnicodeDecodeError, csv.Error) as exc:
                raise RuntimeError(
                    f"Corrupt or unreadable CSV for {dest.name} from {url}: {exc}"
                ) from exc

            if not set(spec.required_columns).issubset(set(actual_header)):
                raise RuntimeError(
                    f"Downloaded {dest.name} from {url} has unexpected header "
                    f"(got={actual_header[:6]}, expected subset={spec.required_columns[:4]})"
                )

            if spec.expected_sha256 is not None:
                actual_sha256 = file_sha256(tmp_path)
                if actual_sha256 != spec.expected_sha256:
                    raise RuntimeError(
                        f"SHA-256 mismatch for {dest.name} from {url}: "
                        f"expected {spec.expected_sha256}, got {actual_sha256}"
                    )

            os.replace(tmp_path, dest)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise


def download_table(
    client: httpx.Client,
    spec: TableSpec,
    dest: Path,
    mirrors: tuple[str, ...] = DEFAULT_MIRRORS,
) -> str:
    errors: list[str] = []
    for base in mirrors:
        url = f"{base.rstrip('/')}/{spec.filename}"
        try:
            _download_from_url(client, url, dest, spec)
            return url
        except (httpx.HTTPError, OSError, RuntimeError, UnicodeDecodeError, csv.Error) as exc:
            errors.append(f"{base}: {exc}")
    joined = "; ".join(errors)
    raise RuntimeError(f"All mirrors failed for {spec.filename}: {joined}")


def fetch_olist(
    data_dir: Path = DATA_DIR,
    *,
    force: bool = False,
    mirrors: tuple[str, ...] = DEFAULT_MIRRORS,
    verify_only: bool = False,
) -> dict[str, str]:
    """Download and verify all 9 Olist CSV files, returning {filename: sha256}."""
    data_dir.mkdir(parents=True, exist_ok=True)
    checksums: dict[str, str] = {}

    if verify_only:
        missing_or_bad: list[str] = []
        for spec in OLIST_TABLES:
            dest = data_dir / spec.filename
            if is_valid_csv(dest, spec):
                checksums[spec.filename] = file_sha256(dest)
                print(format_report("ok", dest))
            else:
                missing_or_bad.append(spec.filename)
                print(f"[invalid] {spec.filename}")
        if missing_or_bad:
            raise RuntimeError(f"Invalid or missing Olist CSVs: {', '.join(missing_or_bad)}")
        return checksums

    headers = {"User-Agent": "data-science-ai-agent/0.1 (olist-fetch)"}
    with httpx.Client(follow_redirects=True, timeout=120.0, headers=headers) as client:
        for spec in OLIST_TABLES:
            dest = data_dir / spec.filename
            if not force and is_valid_csv(dest, spec):
                checksums[spec.filename] = file_sha256(dest)
                print(format_report("skipped", dest))
                continue
            source_url = download_table(client, spec, dest, mirrors=mirrors)
            checksums[spec.filename] = file_sha256(dest)
            print(f"{format_report('downloaded', dest)}  ({source_url.split('/')[2]})")

    return checksums


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--force",
        action="store_true",
        help="Re-download CSVs even if valid files already exist.",
    )
    mode.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify existing local CSVs without downloading.",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default=None,
        help="Optional single base URL override containing all 9 Olist CSV files.",
    )
    args = parser.parse_args(argv)

    mirrors = (args.base_url,) if args.base_url else DEFAULT_MIRRORS
    try:
        fetch_olist(force=args.force, mirrors=mirrors, verify_only=args.verify_only)
    except (httpx.HTTPError, OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
