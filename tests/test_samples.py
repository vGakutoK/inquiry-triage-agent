from __future__ import annotations

from pathlib import Path

import pytest

from inquiry_agent.__main__ import build_parser, load_email_body

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"
EXPECTED_SAMPLE_FILES = (
    "repair_request.txt",
    "sales_email.txt",
    "ec_order_notification.txt",
)
EXPECTED_PHRASES = {
    "repair_request.txt": "修理をお願いしたいです",
    "sales_email.txt": "製造業向けの新規顧客開拓支援サービス",
    "ec_order_notification.txt": "ECサイトで注文が完了しました",
}


@pytest.mark.parametrize("file_name", EXPECTED_SAMPLE_FILES)
def test_representative_sample_file_exists_and_is_non_blank(file_name: str) -> None:
    sample_path = SAMPLES_DIR / file_name

    body = sample_path.read_text(encoding="utf-8")

    assert sample_path.is_file()
    assert body.strip()
    assert EXPECTED_PHRASES[file_name] in body


@pytest.mark.parametrize("file_name", EXPECTED_SAMPLE_FILES)
def test_representative_sample_file_can_be_loaded_by_cli_boundary(file_name: str) -> None:
    sample_path = SAMPLES_DIR / file_name
    args = build_parser().parse_args(["--file", str(sample_path)])

    body = load_email_body(args)

    assert body == sample_path.read_text(encoding="utf-8")
