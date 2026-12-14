#!/usr/bin/env python3
"""Compare matched supplier quotes at baseline volume. Python 3.10+, no dependencies."""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, DecimalException, Inexact, localcontext
from pathlib import Path


IDENTITY = ("supplier_id", "item_id")
TERMS = ("delivery_terms", "delivery_location", "tax_basis", "price_basis")
COMMON_FIELDS = (*IDENTITY, "quote_period", "currency", "unit_price", "price_unit", *TERMS)
BASELINE_FIELDS = ("baseline_volume", "volume_unit")
UNKNOWN = {"", "-", "?", "n/a", "na", "unknown", "tbd", "unspecified", "待確認", "不適用"}
AMOUNT = re.compile(r"[0-9]+(?:\.[0-9]{1,12})?", re.ASCII)
CURRENCY = re.compile(r"[A-Z]{3}", re.ASCII)
KG = {"kg", "kilogram", "kilograms"}
MT = {"mt", "t", "tonne", "tonnes", "metric ton", "metric tons", "metric tonne",
      "metric tonnes", "metric-ton", "metric-tons"}


class InputError(ValueError):
    """A structural CSV problem prevents a trustworthy report."""


@dataclass(frozen=True)
class Row:
    side: str
    file: str
    line: int
    end_line: int
    fields: dict[str, str]

    def ref(self) -> dict:
        out = {"side": self.side, "file": self.file,
               "line": self.line, "end_line": self.end_line}
        if self.fields.get("source_ref"):
            out["source_ref"] = self.fields["source_ref"]
        return out


def read_csv(path: Path, side: str) -> list[Row]:
    required = set(COMMON_FIELDS + (BASELINE_FIELDS if side == "baseline" else ()))
    reader = None
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            header = [field.strip() for field in next(reader, [])]
            if not header or "" in header or len(set(header)) != len(header):
                raise InputError(f"{side} {path.name}: header is empty or has blank/duplicate names")
            missing = sorted(required.difference(header))
            if missing:
                raise InputError(f"{side} {path.name}: missing columns: {', '.join(missing)}")
            rows = []
            while True:
                start_line = reader.line_num + 1
                record = next(reader, None)
                if record is None:
                    return rows
                if not record:  # a physical blank line is not a data record
                    continue
                if len(record) != len(header):
                    raise InputError(f"{side} {path.name}:{start_line}: expected {len(header)} columns, "
                                     f"got {len(record)}")
                fields = {key: value.strip() for key, value in zip(header, record)}
                rows.append(Row(side, path.name, start_line, reader.line_num, fields))
    except csv.Error as exc:
        line = reader.line_num if reader is not None else 1
        raise InputError(f"{side} {path.name}:{line}: invalid CSV: {exc}") from exc
    except UnicodeError as exc:
        raise InputError(f"{side} {path.name}: expected UTF-8 CSV") from exc
    except OSError as exc:
        raise InputError(f"{side} {path.name}: {exc.strerror or exc.__class__.__name__}") from exc


def known(value: str) -> bool:
    return value.casefold() not in UNKNOWN


def parse_amount(value: str) -> Decimal | None:
    if not AMOUNT.fullmatch(value) or len(value.replace(".", "")) > 30:
        return None
    return Decimal(value)


def mass_unit(value: str) -> str | None:
    value = value.casefold()
    if value in KG:
        return "kg"
    if value in MT:
        return "mt"
    return None


def issue(code: str, *, row: Row | None = None, **context: object) -> dict:
    out = {"code": code, **context}
    if row is not None:
        out["row"] = row.ref()
    return out


def validate_row(row: Row, expected_period: str) -> tuple[dict, list[dict]]:
    f = row.fields
    issues = []
    for field in (*IDENTITY, *TERMS):
        if not known(f[field]):
            issues.append(issue("missing_explicit_field", row=row, field=field))
    if f["quote_period"] != expected_period:
        issues.append(issue("unexpected_quote_period", row=row,
                            expected=expected_period, observed=f["quote_period"]))
    currency = f["currency"].upper()
    if not CURRENCY.fullmatch(currency) or currency in {"XXX", "XTS"}:
        issues.append(issue("invalid_currency", row=row))
    price = parse_amount(f["unit_price"])
    if price is None:
        issues.append(issue("invalid_unit_price", row=row))
    price_unit = mass_unit(f["price_unit"])
    if price_unit is None:
        issues.append(issue("unsupported_price_unit", row=row, observed=f["price_unit"]))
    normalized = {"currency": currency}
    if price is not None and price_unit is not None:
        normalized["price_per_mt"] = price * 1000 if price_unit == "kg" else price
    if row.side == "baseline":
        volume = parse_amount(f["baseline_volume"])
        if volume is None:
            issues.append(issue("invalid_baseline_volume", row=row))
        unit = mass_unit(f["volume_unit"])
        if unit is None:
            issues.append(issue("unsupported_volume_unit", row=row, observed=f["volume_unit"]))
        if volume is not None and unit is not None:
            normalized["baseline_volume_mt"] = volume / 1000 if unit == "kg" else volume
    return normalized, issues


def decimal_text(value: Decimal) -> str:
    if not value:
        return "0"
    formatted = format(value, "f")
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted


def comparison(baseline: list[Row], current: list[Row], periods: dict[str, str]) -> dict:
    rows = {"baseline": baseline, "current": current}
    groups: dict[tuple[str, str], dict[str, list[Row]]] = defaultdict(
        lambda: {"baseline": [], "current": []})
    keyless = []
    for side, entries in rows.items():
        for row in entries:
            if all(known(row.fields[field]) for field in IDENTITY):
                groups[(row.fields["supplier_id"], row.fields["item_id"])][side].append(row)
            else:
                keyless.append(row)

    records = []
    totals: dict[str, Decimal] = defaultdict(Decimal)
    currency_pairs: Counter[str] = Counter()
    # Inputs are bounded to 30 digits; the kg/mt scale is a power of 10.
    # Keep a large margin and trap inexact arithmetic rather than silently rounding.
    with localcontext() as ctx:
        ctx.prec = 128
        ctx.traps[Inexact] = True
        for (supplier, item), group in sorted(groups.items()):
            issues = []
            normalized = {}
            for side, entries in group.items():
                if not entries:
                    issues.append(issue(f"missing_{side}"))
                elif len(entries) > 1:
                    issues.append(issue(f"duplicate_{side}", count=len(entries)))
                for row in entries:
                    parsed, row_issues = validate_row(row, periods[side])
                    issues.extend(row_issues)
                    if len(entries) == 1:
                        normalized[side] = parsed

            if all(len(entries) == 1 for entries in group.values()):
                base, latest = group["baseline"][0], group["current"][0]
                old_currency = normalized["baseline"]["currency"]
                new_currency = normalized["current"]["currency"]
                if old_currency != new_currency:
                    issues.append(issue("currency_mismatch", baseline=old_currency,
                                        current=new_currency))
                for field in TERMS:
                    old, new = base.fields[field], latest.fields[field]
                    if known(old) and known(new) and old != new:
                        issues.append(issue("terms_mismatch", field=field, baseline=old, current=new))

            row_refs = {side: [entry.ref() for entry in entries] for side, entries in group.items()}
            record = {"supplier_id": supplier, "item_id": item, "rows": row_refs}
            if issues:
                record.update(status="review", issues=issues)
            else:
                old_price = normalized["baseline"]["price_per_mt"]
                new_price = normalized["current"]["price_per_mt"]
                volume = normalized["baseline"]["baseline_volume_mt"]
                currency = normalized["baseline"]["currency"]
                delta = new_price - old_price
                impact = delta * volume
                totals[currency] += impact
                currency_pairs[currency] += 1
                record.update(
                    status="matched", currency=currency, mass_unit="metric_ton",
                    baseline_quote_period=periods["baseline"], current_quote_period=periods["current"],
                    terms={field: group["baseline"][0].fields[field] for field in TERMS},
                    baseline_unit_price=decimal_text(old_price), current_unit_price=decimal_text(new_price),
                    unit_price_delta=decimal_text(delta), baseline_volume=decimal_text(volume),
                    price_only_impact=decimal_text(impact),
                )
            records.append(record)

        for row in keyless:
            _, issues = validate_row(row, periods[row.side])
            records.append({
                **{field: row.fields[field] if known(row.fields[field]) else None for field in IDENTITY},
                "status": "review",
                "rows": {side: [row.ref()] if side == row.side else [] for side in rows},
                "issues": issues,
            })

    reason_counts: Counter[str] = Counter()
    for record in records:
        reason_counts.update({row_issue["code"] for row_issue in record.get("issues", [])})
    matched = sum(currency_pairs.values())
    return {
        "schema_version": 1,
        "method": "(current_unit_price_per_metric_ton - baseline_unit_price_per_metric_ton)"
                  " * baseline_volume_metric_tons",
        "expected_quote_periods": periods,
        "input_rows": {side: len(entries) for side, entries in rows.items()},
        "input_warnings": [f"empty_{side}" for side, entries in rows.items() if not entries],
        "matched_pairs": matched, "review_records": len(records) - matched,
        "review_reason_counts": dict(sorted(reason_counts.items())),
        "currency_totals": {
            currency: {"matched_pairs": currency_pairs[currency],
                       "price_only_impact": decimal_text(value)}
            for currency, value in sorted(totals.items())
        },
        "records": records,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare two CSVs offline. Output exact decimal strings in JSON, totaling matched rows only."
    )
    parser.add_argument("baseline", type=Path, help="Old quote items with explicit baseline volumes")
    parser.add_argument("current", type=Path, help="New quote items")
    parser.add_argument("--baseline-period", required=True, help="Expected baseline quote period label")
    parser.add_argument("--current-period", required=True, help="Expected current quote period label")
    parser.add_argument("--strict", action="store_true",
                        help="Exit 1 if an input is empty or a key requires review; still emit a complete report")
    args = parser.parse_args(argv)
    periods = {"baseline": args.baseline_period.strip(), "current": args.current_period.strip()}
    if not all(known(period) for period in periods.values()):
        parser.error("both expected quote periods must be explicit labels")
    try:
        if args.baseline.samefile(args.current):
            raise InputError("baseline and current must be distinct input files")
        baseline = read_csv(args.baseline, "baseline")
        current = read_csv(args.current, "current")
        report = comparison(baseline, current, periods)
    except FileNotFoundError:
        # Let read_csv identify which role is missing.
        for side, path in (("baseline", args.baseline), ("current", args.current)):
            if not path.exists():
                print(f"error: {side} {path.name}: file not found", file=sys.stderr)
                return 2
        print("error: input files changed while reading; rerun on stable inputs", file=sys.stderr)
        return 2
    except (InputError, OSError, DecimalException) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    # ASCII JSON is intentional: it round-trips non-ASCII content on both POSIX and Windows shells.
    print(json.dumps(report, indent=2))
    return int(args.strict and bool(report["review_records"] or report["input_warnings"]))


if __name__ == "__main__":
    sys.exit(main())

