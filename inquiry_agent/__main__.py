from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from inquiry_agent.models import CLI_OUTPUT_FIELDS, InquiryResult, cli_output_from_result
from inquiry_agent.pipeline import process_inquiry, read_email_body_from_file


def load_environment() -> None:
    load_dotenv(Path.cwd() / ".env", override=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="問い合わせ本文を一次対応判断します。")
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--text", help="問い合わせメール本文")
    input_group.add_argument(
        "--file",
        type=Path,
        help="問い合わせメール本文を含むUTF-8テキストファイル",
    )
    return parser


def load_email_body(args: argparse.Namespace) -> str:
    if args.text is not None:
        body = args.text
    else:
        try:
            body = read_email_body_from_file(args.file)
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError(f"問い合わせ本文ファイルを読み込めません: {args.file}") from exc

    if not body.strip():
        raise ValueError("問い合わせ本文が空です。")
    return body


def format_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def format_cli_output(result: InquiryResult) -> str:
    output = cli_output_from_result(result)
    data = output.model_dump(mode="json")
    return "\n".join(f"{field}: {format_value(data[field])}" for field in CLI_OUTPUT_FIELDS)


async def async_main(argv: list[str] | None = None) -> int:
    load_environment()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        email_body = load_email_body(args)
    except Exception as exc:  # noqa: BLE001
        parser.error(str(exc))

    result = await process_inquiry(email_body)
    print(format_cli_output(result))
    return 1 if result.processing_error else 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(async_main(argv))


if __name__ == "__main__":
    sys.exit(main())
