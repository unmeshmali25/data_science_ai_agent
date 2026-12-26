"""Unit tests for scripts/fetch_olist.py validation and download behavior."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "fetch_olist.py"
SPEC = importlib.util.spec_from_file_location("fetch_olist", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
fetch_olist = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = fetch_olist
SPEC.loader.exec_module(fetch_olist)


def test_is_valid_csv_rejects_lfs_pointer_and_html(tmp_path: Path) -> None:
    spec = fetch_olist.TableSpec(
        filename="sample.csv",
        required_columns=("col_a", "col_b"),
    )

    lfs_file = tmp_path / "lfs.csv"
    lfs_file.write_text(
        "version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 123\n",
        encoding="utf-8",
    )
    assert not fetch_olist.is_valid_csv(lfs_file, spec)

    html_file = tmp_path / "err.csv"
    html_file.write_text("<html><body>404 Not Found</body></html>", encoding="utf-8")
    assert not fetch_olist.is_valid_csv(html_file, spec)

    wrong_cols = tmp_path / "wrong.csv"
    wrong_cols.write_text("col_a,col_wrong\n1,2\n", encoding="utf-8")
    assert not fetch_olist.is_valid_csv(wrong_cols, spec)

    good_file = tmp_path / "good.csv"
    good_file.write_text("col_a,col_b\n1,2\n3,4\n", encoding="utf-8")
    assert fetch_olist.is_valid_csv(good_file, spec)
    assert fetch_olist.count_csv_rows(good_file) == 2


def test_is_valid_csv_enforces_sha256(tmp_path: Path) -> None:
    path = tmp_path / "data.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    digest = fetch_olist.file_sha256(path)

    good_spec = fetch_olist.TableSpec("data.csv", ("a", "b"), expected_sha256=digest)
    bad_spec = fetch_olist.TableSpec("data.csv", ("a", "b"), expected_sha256="0" * 64)

    assert fetch_olist.is_valid_csv(path, good_spec)
    assert not fetch_olist.is_valid_csv(path, bad_spec)


def test_download_table_falls_back_to_second_mirror(tmp_path: Path) -> None:
    payload = b"product_category_name,product_category_name_english\nbeleza,health_beauty\n"
    spec = fetch_olist.TableSpec(
        filename="product_category_name_translation.csv",
        required_columns=("product_category_name", "product_category_name_english"),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "mirror1.example" in str(request.url):
            return httpx.Response(
                200,
                content=b"version https://git-lfs.github.com/spec/v1\noid sha256:123\nsize 10\n",
            )
        return httpx.Response(200, content=payload)

    dest = tmp_path / spec.filename
    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        used_url = fetch_olist.download_table(
            client,
            spec,
            dest,
            mirrors=("https://mirror1.example/data", "https://mirror2.example/data"),
        )

    assert "mirror2.example" in used_url
    assert dest.read_bytes() == payload


def test_verify_only_raises_on_missing_files(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="Invalid or missing"):
        fetch_olist.fetch_olist(data_dir=tmp_path, verify_only=True)
