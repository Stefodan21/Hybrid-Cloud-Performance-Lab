#!/usr/bin/env python3
"""Turn the combined monitoring log into one simple relational CSV.

This version keeps only the useful time-series tools from monitoring.sh:
- vmstat
- mpstat
- iostat
- dstat

Output columns:
source_file,tool,sample_index,timestamp,dimension,metric,value
"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

SECTION_RE = re.compile(r"^=====\s*(.+?)\s*=====$")
NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
TIME_RE = re.compile(r"^\d{1,2}:\d{2}:\d{2}$")
VMSTAT_COLUMNS = [
    "r", "b", "swpd", "free", "buff", "cache",
    "si", "so", "bi", "bo", "in", "cs",
    "us", "sy", "id", "wa", "st",
]
OUTPUT_COLUMNS = [
    "source_file",
    "tool",
    "sample_index",
    "timestamp",
    "dimension",
    "metric",
    "value",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert combined monitoring logs into CSV.")
    parser.add_argument("--input", default="/var/log/stress-tests/combined-logs.txt")
    parser.add_argument("--output", default="metrics.csv")
    return parser.parse_args()


def is_number(value: str) -> bool:
    return bool(NUMBER_RE.fullmatch(value.strip()))


def split_sections(path: Path) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    current_name: str | None = None
    current_lines: list[str] = []

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for raw_line in handle:
            line = raw_line.rstrip("\n")
            match = SECTION_RE.match(line)
            if match:
                if current_name is not None:
                    sections.append((current_name, current_lines))
                current_name = match.group(1).strip()
                current_lines = []
                continue
            if current_name is not None:
                current_lines.append(line)

    if current_name is not None:
        sections.append((current_name, current_lines))
    return sections


def section_tool(name: str) -> str:
    lower = name.lower()
    if "vmstat.log" in lower:
        return "vmstat"
    if "mpstat.log" in lower:
        return "mpstat"
    if "iostat.log" in lower:
        return "iostat"
    if "dstat.csv" in lower:
        return "dstat"
    return "skip"


def parse_vmstat(source_file: str, lines: list[str]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    sample_index = -1
    for line in lines:
        parts = line.split()
        if len(parts) != len(VMSTAT_COLUMNS):
            continue
        if not all(is_number(part) for part in parts):
            continue
        sample_index += 1
        if sample_index == 0:
            continue  # vmstat prints a since-boot average first
        for metric, value in zip(VMSTAT_COLUMNS, parts):
            rows.append(
                {
                    "source_file": source_file,
                    "tool": "vmstat",
                    "sample_index": sample_index - 1,
                    "timestamp": "",
                    "dimension": "",
                    "metric": metric,
                    "value": float(value),
                }
            )
    return rows


def parse_mpstat(source_file: str, lines: list[str]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    headers: list[str] | None = None
    sample_index: dict[str, int] = {}

    for line in lines:
        tokens = [token for token in line.split() if token.upper() not in {"AM", "PM"}]
        if not tokens:
            continue
        if tokens[0].lower() == "linux":
            continue
        if "CPU" in tokens:
            headers = tokens[tokens.index("CPU") + 1:]
            continue
        if headers is None or not TIME_RE.fullmatch(tokens[0]):
            continue

        if len(tokens) != len(headers) + 2:
            continue
        timestamp = tokens[0]
        cpu = tokens[1]
        values = tokens[2:]
        if not all(is_number(v) for v in values):
            continue

        key = cpu
        sample_index[key] = sample_index.get(key, 0)
        for metric, value in zip(headers, values):
            rows.append(
                {
                    "source_file": source_file,
                    "tool": "mpstat",
                    "sample_index": sample_index[key],
                    "timestamp": timestamp,
                    "dimension": f"cpu={cpu}",
                    "metric": metric.lstrip("%"),
                    "value": float(value),
                }
            )
        sample_index[key] += 1

    return rows


def parse_iostat(source_file: str, lines: list[str]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    headers: list[str] | None = None
    sample_index: dict[str, int] = {}

    for line in lines:
        tokens = line.split()
        if not tokens:
            headers = None
            continue
        if tokens[0].lower() == "linux":
            continue
        if tokens[0] == "Device":
            headers = tokens[1:]
            continue
        if headers is None or len(tokens) != len(headers) + 1:
            continue

        device = tokens[0]
        values = tokens[1:]
        if not all(is_number(v) for v in values):
            continue

        sample_index[device] = sample_index.get(device, 0)
        for metric, value in zip(headers, values):
            rows.append(
                {
                    "source_file": source_file,
                    "tool": "iostat",
                    "sample_index": sample_index[device],
                    "timestamp": "",
                    "dimension": f"device={device}",
                    "metric": metric,
                    "value": float(value),
                }
            )
        sample_index[device] += 1

    return rows


def parse_dstat(source_file: str, lines: list[str]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    headers: list[str] | None = None
    sample_index = 0

    for cells in csv.reader(lines):
        cells = [cell.strip() for cell in cells]
        if not cells or not any(cells):
            continue
        joined = ",".join(cells).lower()
        if joined.startswith("\"dstat") or joined.startswith("dstat"):
            continue
        if headers is None and (cells[0] in {"time", "system"} or "usr" in cells):
            headers = [cell.lower().replace(" ", "_") for cell in cells]
            continue
        if headers is None or len(cells) != len(headers):
            continue

        row = dict(zip(headers, cells))
        timestamp = row.get("time", "")
        for metric, value in row.items():
            if metric in {"time", "date", "epoch", ""}:
                continue
            if not is_number(value):
                continue
            rows.append(
                {
                    "source_file": source_file,
                    "tool": "dstat",
                    "sample_index": sample_index,
                    "timestamp": timestamp,
                    "dimension": "",
                    "metric": metric,
                    "value": float(value),
                }
            )
        sample_index += 1

    return rows


def parse_section(source_file: str, tool: str, lines: list[str]) -> list[dict[str, object]]:
    if tool == "vmstat":
        return parse_vmstat(source_file, lines)
    if tool == "mpstat":
        return parse_mpstat(source_file, lines)
    if tool == "iostat":
        return parse_iostat(source_file, lines)
    if tool == "dstat":
        return parse_dstat(source_file, lines)
    return []


def main() -> int:
    args = parse_args()
    input_path = Path(args.input).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()

    if not input_path.exists():
        raise SystemExit(f"Input file not found: {input_path}")

    seen: set[tuple[object, ...]] = set()
    rows: list[dict[str, object]] = []

    for source_file, section_lines in split_sections(input_path):
        tool = section_tool(source_file)
        if tool == "skip":
            continue
        for row in parse_section(source_file, tool, section_lines):
            key = (
                row["source_file"],
                row["tool"],
                row["sample_index"],
                row["timestamp"],
                row["dimension"],
                row["metric"],
                row["value"],
            )
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} rows to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
