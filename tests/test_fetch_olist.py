"""Unit tests for scripts/fetch_olist.py validation and download behavior."""

from __future__ import annotations

import hashlib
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


def test_is_valid_csv_rejects_lfs_html_corrupt_bytes_and_wrong_cols(tmp_path: Path) -> None:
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

    corrupt_bytes = tmp_path / "corrupt.csv"
    corrupt_bytes.write_bytes(b"\xff\xfe\x00\x80\x81not-utf8\n")
    assert not fetch_olist.is_valid_csv(corrupt_bytes, spec)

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


def test_download_table_falls_back_with_pinned_sha256(tmp_path: Path) -> None:
    payload = b"product_category_name,product_category_name_english\nbeleza,health_beauty\n"
    expected_sha = hashlib.sha256(payload).hexdigest()
    spec = fetch_olist.TableSpec(
        filename="product_category_name_translation.csv",
        required_columns=("product_category_name", "product_category_name_english"),
        expected_sha256=expected_sha,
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


def test_download_table_falls_back_on_corrupt_utf8_bytes(tmp_path: Path) -> None:
    good_payload = b"col_a,col_b\n1,2\n"
    spec = fetch_olist.TableSpec(
        filename="sample.csv",
        required_columns=("col_a", "col_b"),
        expected_sha256=hashlib.sha256(good_payload).hexdigest(),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "mirror1.example" in str(request.url):
            return httpx.Response(200, content=b"\xff\xfe\x80\x81\x00corrupt-binary")
        return httpx.Response(200, content=good_payload)

    dest = tmp_path / spec.filename
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        used_url = fetch_olist.download_table(
            client,
            spec,
            dest,
            mirrors=("https://mirror1.example/data", "https://mirror2.example/data"),
        )

    assert "mirror2.example" in used_url
    assert dest.read_bytes() == good_payload


def test_download_table_rejects_checksum_mismatch_and_cleans_up(tmp_path: Path) -> None:
    good_payload = b"col_a,col_b\n1,2\n"
    reformatted_payload = b'"col_a","col_b"\n"1","2"\n'
    spec = fetch_olist.TableSpec(
        filename="sample.csv",
        required_columns=("col_a", "col_b"),
        expected_sha256=hashlib.sha256(good_payload).hexdigest(),
    )

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=reformatted_payload)

    dest = tmp_path / spec.filename
    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(RuntimeError, match="SHA-256 mismatch"),
    ):
        fetch_olist.download_table(
            client,
            spec,
            dest,
            mirrors=("https://mirror1.example/data",),
        )

    assert not dest.exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_verify_only_raises_on_missing_files(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="Invalid or missing"):
        fetch_olist.fetch_olist(data_dir=tmp_path, verify_only=True)


def test_cli_force_and_verify_only_are_mutually_exclusive() -> None:
    with pytest.raises(SystemExit) as exc_info:
        fetch_olist.main(["--force", "--verify-only"])
    assert exc_info.value.code == 2
