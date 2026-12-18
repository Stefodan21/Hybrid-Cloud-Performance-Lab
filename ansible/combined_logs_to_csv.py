#!/usr/bin/env python3
"""Convert the combined monitoring log into relational CSV tables.

This script expects the combined text file written by `monitoring.sh` and
turns it into a small set of CSV files that can be loaded into a relational
database or a Grafana-friendly CSV pipeline later.

Output files:
- runs.csv
- sources.csv
- raw_lines.csv
- metric_samples.csv

Usage:
    python3 combined_logs_to_csv.py \
        --input /var/log/stress-tests/combined-logs.txt \
        --output-dir ./parsed_csv
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

SECTION_RE = re.compile(r"^=====\s*(.+?)\s*=====$")
NUMERIC_RE = re.compile(r"^-?\d+(?:\.\d+)?$")

VMSTAT_COLUMNS = [
    "r",
    "b",
    "swpd",
    "free",
    "buff",
    "cache",
    "si",
    "so",
    "bi",
    "bo",
    "in",
    "cs",
    "us",
    "sy",
    "id",
    "wa",
    "st",
]

SKIP_METRIC_NAMES = {"time", "date", "timestamp"}


@dataclass(frozen=True)
class Section:
    label: str
    lines: list[str]


@dataclass(frozen=True)
class SourceKind:
    name: str
    kind: str


@dataclass
class ParsedSource:
    source_id: int
    file_name: str
    kind: str
    line_count: int
    sample_count: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert combined monitoring logs into relational CSV tables."
    )
    parser.add_argument(
        "--input",
        default="/var/log/stress-tests/combined-logs.txt",
        help="Combined log file created by monitoring.sh.",
    )
    parser.add_argument(
        "--output-dir",
        default="parsed_csv",
        help="Directory where the output CSV files will be written.",
    )
    parser.add_argument(
        "--run-name",
        default=None,
        help="Optional name for the capture run.",
    )
    return parser.parse_args()


def normalize_text(value: str) -> str:
    return value.rstrip("\n").rstrip("\r")


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def parse_combined_log(path: Path) -> list[Section]:
    sections: list[Section] = []
    current_label: str | None = None
    current_lines: list[str] = []

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for raw_line in handle:
            line = raw_line.rstrip("\n")
            match = SECTION_RE.match(line)
            if match:
                if current_label is not None:
                    sections.append(Section(current_label, current_lines))
                current_label = match.group(1).strip()
                current_lines = []
                continue
            if current_label is not None:
                current_lines.append(raw_line)

    if current_label is not None:
        sections.append(Section(current_label, current_lines))

    return sections


def infer_kind(label: str) -> str:
    lower = label.lower()
    if "hexdump" in lower or "xxd" in lower:
        return "binary_dump"
    if "dstat.csv" in lower:
        return "dstat"
    if "vmstat.log" in lower:
        return "vmstat"
    if "mpstat.log" in lower:
        return "mpstat"
    if "iostat.log" in lower:
        return "iostat"
    if "perf-stat.log" in lower:
        return "perf_stat"
    if "perf-report.txt" in lower:
        return "perf_report"
    if "perf-sched-latency.txt" in lower:
        return "perf_sched_latency"
    if "network-path-stats.log" in lower:
        return "mtr"
    return "text_log"


def is_numeric(value: str) -> bool:
    return bool(NUMERIC_RE.match(value.strip()))


def parse_number(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    if text.startswith(("<", ">")):
        text = text[1:]
    if text.endswith("%"):
        text = text[:-1]
    if not is_numeric(text):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def ensure_output_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def write_csv(path: Path, headers: list[str], rows: Iterable[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def parse_vmstat_lines(lines: list[str], start_time: datetime) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    raw_rows: list[dict[str, object]] = []
    samples: list[dict[str, object]] = []
    sample_index = -1

    for line_no, raw_line in enumerate(lines, start=1):
        line = normalize_text(raw_line)
        if not line:
            continue
        parts = line.split()
        if len(parts) != len(VMSTAT_COLUMNS):
            continue
        if not all(is_numeric(part) for part in parts):
            continue

        sample_index += 1
        if sample_index == 0:
            # vmstat prints the since-boot average row first; skip it for samples.
            continue

        sample_time = (start_time + timedelta(seconds=sample_index - 1)).isoformat()
        raw_rows.append(
            {
                "line_no": line_no,
                "content": line,
                "content_hash": sha256_text(f"vmstat:{line}"),
            }
        )

        for metric_name, raw_value in zip(VMSTAT_COLUMNS, parts):
            number = parse_number(raw_value)
            if number is None:
                continue
            samples.append(
                {
                    "sample_index": sample_index - 1,
                    "sample_time": sample_time,
                    "metric": metric_name,
                    "value": number,
                    "unit": "count",
                    "dimension": "",
                    "raw_row": line,
                }
            )

    return raw_rows, samples


def parse_dstat_lines(lines: list[str], start_time: datetime) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    raw_rows: list[dict[str, object]] = []
    samples: list[dict[str, object]] = []

    header: list[str] | None = None
    sample_index = 0

    for line_no, raw_line in enumerate(lines, start=1):
        line = normalize_text(raw_line)
        if not line:
            continue
        if line.startswith("#"):
            continue

        try:
            row = next(csv.reader([line]))
        except csv.Error:
            continue
        row = [cell.strip() for cell in row]
        if not row:
            continue

        if header is None:
            header = row
            continue

        if row == header or len(row) != len(header):
            continue

        row_map = dict(zip(header, row))
        raw_rows.append(
            {
                "line_no": line_no,
                "content": line,
                "content_hash": sha256_text(f"dstat:{line}"),
            }
        )

        epoch_value = row_map.get("epoch", "")
        sample_time = None
        if epoch_value and parse_number(epoch_value) is not None:
            sample_time = datetime.fromtimestamp(float(epoch_value), tz=timezone.utc).isoformat()
        else:
            sample_time = (start_time + timedelta(seconds=sample_index)).isoformat()

        dimension_bits: list[str] = []
        if "time" in row_map:
            dimension_bits.append(f"time={row_map['time']}")
        if "epoch" in row_map:
            dimension_bits.append(f"epoch={row_map['epoch']}")
        dimension = ";".join(dimension_bits)

        for metric_name, raw_value in row_map.items():
            metric = metric_name.strip().lower().replace(" ", "_")
            if metric in SKIP_METRIC_NAMES:
                continue
            number = parse_number(raw_value)
            if number is None:
                continue
            samples.append(
                {
                    "sample_index": sample_index,
                    "sample_time": sample_time,
                    "metric": metric,
                    "value": number,
                    "unit": "count",
                    "dimension": dimension,
                    "raw_row": line,
                }
            )

        sample_index += 1

    return raw_rows, samples


def ingest_sections(sections: list[Section], run_name: str, input_name: str) -> tuple[list[dict[str, object]], list[dict[str, object]], list[dict[str, object]], list[dict[str, object]]]:
    captured_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    runs_rows = [
        {
            "run_name": run_name,
            "input_file": input_name,
            "captured_at": captured_at,
        }
    ]

    sources_rows: list[dict[str, object]] = []
    raw_lines_rows: list[dict[str, object]] = []
    sample_rows: list[dict[str, object]] = []

    seen_raw: set[tuple[str, str]] = set()
    source_id = 0
    section_start = datetime.now(timezone.utc).replace(microsecond=0)

    for section in sections:
        source_id += 1
        kind = infer_kind(section.label)
        sources_rows.append(
            {
                "source_id": source_id,
                "run_name": run_name,
                "file_name": section.label,
                "kind": kind,
                "line_count": len(section.lines),
                "sample_count": 0,
            }
        )

        source_start = section_start + timedelta(seconds=source_id - 1)
        section_raw_rows: list[dict[str, object]] = []
        section_samples: list[dict[str, object]] = []

        if kind == "vmstat":
            section_raw_rows, section_samples = parse_vmstat_lines(section.lines, source_start)
        elif kind == "dstat":
            section_raw_rows, section_samples = parse_dstat_lines(section.lines, source_start)
        else:
            for line_no, raw_line in enumerate(section.lines, start=1):
                line = normalize_text(raw_line)
                if not line:
                    continue
                section_raw_rows.append(
                    {
                        "line_no": line_no,
                        "content": line,
                        "content_hash": sha256_text(f"{section.label}:{line}"),
                    }
                )

        for row in section_raw_rows:
            key = (section.label, str(row["content_hash"]))
            if key in seen_raw:
                continue
            seen_raw.add(key)
            raw_lines_rows.append(
                {
                    "source_id": source_id,
                    "file_name": section.label,
                    "line_no": row["line_no"],
                    "content_hash": row["content_hash"],
                    "content": row["content"],
                }
            )

        for sample in section_samples:
            sample_rows.append(
                {
                    "source_id": source_id,
                    "file_name": section.label,
                    **sample,
                }
            )

        sources_rows[-1]["sample_count"] = len(section_samples)

    return runs_rows, sources_rows, raw_lines_rows, sample_rows


def main() -> int:
    args = parse_args()
    input_path = Path(args.input).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()

    if not input_path.exists():
        raise SystemExit(f"Input file not found: {input_path}")

    ensure_output_dir(output_dir)

    sections = parse_combined_log(input_path)
    if not sections:
        raise SystemExit("No sections found in the combined log file.")

    run_name = args.run_name or f"{input_path.stem}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    runs_rows, sources_rows, raw_lines_rows, sample_rows = ingest_sections(
        sections, run_name=run_name, input_name=input_path.name
    )

    write_csv(output_dir / "runs.csv", ["run_name", "input_file", "captured_at"], runs_rows)
    write_csv(
        output_dir / "sources.csv",
        ["source_id", "run_name", "file_name", "kind", "line_count", "sample_count"],
        sources_rows,
    )
    write_csv(
        output_dir / "raw_lines.csv",
        ["source_id", "file_name", "line_no", "content_hash", "content"],
        raw_lines_rows,
    )
    write_csv(
        output_dir / "metric_samples.csv",
        [
            "source_id",
            "file_name",
            "sample_index",
            "sample_time",
            "metric",
            "value",
            "unit",
            "dimension",
            "raw_row",
        ],
        sample_rows,
    )

    print(f"Wrote CSV tables to {output_dir}")
    print("Created: runs.csv, sources.csv, raw_lines.csv, metric_samples.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
