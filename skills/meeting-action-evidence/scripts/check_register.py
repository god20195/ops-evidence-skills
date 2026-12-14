#!/usr/bin/env python3
"""Check exact source linkage for a draft meeting action register (Python 3.10+)."""

import argparse
import hashlib
import html
import json
from collections import Counter
from datetime import date
from pathlib import Path
import re
import sys
from unicodedata import category


ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}\Z")
STATUSES = ("decided", "proposed", "unresolved")
KINDS = ("action", "decision")
ROLES = ("statement", "owner", "due_date")
ITEM_KEYS = ("id", "kind", "status", "summary", "owner", "due_date", "evidence")


class StrictJSONError(ValueError):
    pass


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise StrictJSONError("duplicate object key")
        result[key] = value
    return result


def reject_constant(_):
    raise StrictJSONError("non-JSON numeric constant")


def load(path):
    raw = path.read_bytes()
    return json.loads(
        raw.decode("utf-8-sig"),
        object_pairs_hook=strict_object,
        parse_constant=reject_constant,
    ), hashlib.sha256(raw).hexdigest()


def is_id(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def is_text(value):
    if not isinstance(value, str) or not value.strip() or value.splitlines() != [value]:
        return False
    # Preserve Unicode spacing and joiners; reject control and surrogate characters.
    return all(c == "\t" or category(c) not in ("Cc", "Cs") for c in value)


def is_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


class Check:
    def __init__(self):
        self.issues = []
        self.rows = []

    def issue(self, code, location, message, severity="error"):
        self.issues.append(dict(severity=severity, code=code, location=location, message=message))

    def keys(self, obj, field, required, optional=()):
        if not isinstance(obj, dict):
            self.issue("EXPECTED_OBJECT", field, "Expected an object.")
            return False
        expected = set(required) | set(optional)
        if set(obj) - expected:
            self.issue("UNEXPECTED_KEY", field, "Object contains a key outside the documented schema.")
        for key in required:
            if key not in obj:
                self.issue("MISSING_KEY", f"{field}.{key}", "Required key is missing.")
        return expected >= set(obj) >= set(required)

    def source(self, source):
        index = {}
        if not self.keys(source, "source", ("source_id", "lines")):
            return None, index
        source_id = source["source_id"]
        if not is_id(source_id):
            self.issue("BAD_ID", "source.source_id", "Expected a valid source ID.")
            source_id = None
        lines = source["lines"]
        if not isinstance(lines, list) or not lines:
            self.issue("BAD_SOURCE_LINES", "source.lines", "Expected a nonempty array of source lines.")
            return source_id, index
        seen = set()
        for i, line in enumerate(lines):
            where = f"source.lines[{i}]"
            if not self.keys(line, where, ("id", "text")):
                continue
            key = line["id"]
            if not is_id(key):
                self.issue("BAD_ID", f"{where}.id", "Expected a valid line ID.")
                continue
            if key in seen:
                self.issue("DUPLICATE_LINE_ID", f"{where}.id", "Each source line ID must be unique.")
                index.pop(key, None)
                continue
            seen.add(key)
            if not is_text(line["text"]):
                self.issue("BAD_TEXT", f"{where}.text", "Expected nonblank, single-line source text.")
                continue
            index[key] = line["text"]
        return source_id, index

    def citations(self, value, field, lines):
        verified = []
        if not isinstance(value, list) or not value:
            self.issue("MISSING_EVIDENCE", field, "Expected at least one exact source excerpt.")
            return verified
        seen = set()
        for i, cite in enumerate(value):
            where = f"{field}[{i}]"
            if not self.keys(cite, where, ("line_id", "quote")):
                continue
            line_id, quote = cite["line_id"], cite["quote"]
            if not is_id(line_id):
                self.issue("BAD_ID", f"{where}.line_id", "Expected a valid line ID.")
            elif line_id not in lines:
                self.issue("UNKNOWN_LINE", f"{where}.line_id", "Line ID is not in the valid source index.")
            elif not is_text(quote) or quote != quote.strip():
                self.issue("BAD_QUOTE", f"{where}.quote", "Use a nonblank excerpt without outer whitespace.")
            elif (line_id, quote) in seen:
                self.issue("DUPLICATE_CITATION", where, "Exact citation is duplicated within this evidence role.")
            elif quote not in lines[line_id]:
                self.issue("QUOTE_MISMATCH", f"{where}.quote", "Excerpt is not an exact substring of this source line.")
            else:
                seen.add((line_id, quote))
                verified.append((line_id, quote))
        return verified

    def register(self, register, source_id, lines):
        if not self.keys(register, "register", ("source_id", "items")):
            return
        if not is_id(register["source_id"]):
            self.issue("BAD_ID", "register.source_id", "Expected a valid source ID.")
        elif source_id is not None and register["source_id"] != source_id:
            self.issue("SOURCE_ID_MISMATCH", "register.source_id", "Register source ID does not match the quoted source.")
        if not isinstance(register["items"], list):
            self.issue("BAD_ITEMS", "register.items", "Expected an array of register items.")
            return
        ids = set()
        for i, row in enumerate(register["items"]):
            where = f"register.items[{i}]"
            start = len(self.issues)
            if not self.keys(row, where, ITEM_KEYS):
                continue
            item_id, kind, status = row["id"], row["kind"], row["status"]
            if not is_id(item_id):
                self.issue("BAD_ID", f"{where}.id", "Expected a valid item ID.")
            elif item_id in ids:
                self.issue("DUPLICATE_ITEM_ID", f"{where}.id", "Each register item ID must be unique.")
            else:
                ids.add(item_id)
            if kind not in KINDS:
                self.issue("BAD_KIND", f"{where}.kind", "Use action or decision.")
            if status not in STATUSES:
                self.issue("BAD_STATUS", f"{where}.status", "Use decided, proposed, or unresolved.")
            if not is_text(row["summary"]):
                self.issue("BAD_TEXT", f"{where}.summary", "Expected a nonblank, single-line summary.")
            raw_evidence = row["evidence"]
            valid = {}
            if not self.keys(raw_evidence, f"{where}.evidence", ("statement",), ROLES[1:]):
                raw_evidence = raw_evidence if isinstance(raw_evidence, dict) else {}
            for role in ROLES:
                if role in raw_evidence:
                    valid[role] = self.citations(raw_evidence[role], f"{where}.evidence.{role}", lines)
            assignment_allowed = kind == "action" and status == "decided"
            missing = []
            for role in ROLES[1:]:
                value = row[role]
                path = f"{where}.{role}"
                if value is None:
                    if role in raw_evidence:
                        self.issue("EVIDENCE_FOR_NULL", f"{where}.evidence.{role}",
                                   "Use statement evidence for tentative or not-yet-established details.")
                    if assignment_allowed:
                        missing.append(role)
                    continue
                if not assignment_allowed:
                    self.issue("ASSIGNMENT_NOT_ALLOWED", path, "Only decided actions may assert an owner or due date.")
                if role == "owner" and (not is_text(value) or value != value.strip()):
                    self.issue("BAD_OWNER", path, "Owner must be a nonblank literal label or null.")
                elif role == "due_date" and not is_date(value):
                    self.issue("BAD_DUE_DATE", path, "Due date must be a real calendar date in YYYY-MM-DD or null.")
                elif not any(value in quote for _, quote in valid.get(role, [])):
                    self.issue("CLAIM_WITHOUT_LITERAL", path, "No verified field excerpt contains the declared value.")
            if len(self.issues) != start:
                continue
            self.rows.append(
                {key: row[key] for key in ITEM_KEYS if key != "evidence"}
                | {"line_ids": {role: list(dict.fromkeys(line_id for line_id, _ in refs))
                                for role, refs in valid.items()},
                   "missing": missing}
            )
            for role in missing:
                self.issue("MISSING_CONFIRMED_FIELD", f"{where}.{role}",
                           "Decided action has no confirmed value; leave null and follow up.", severity="warning")


def build_report(check, source_id=None, source_sha256=None, input_error=False):
    counts = Counter(issue["severity"] for issue in check.issues)
    return {
        "result": "input_error" if input_error else "linkage_failed" if counts["error"] else "linkage_passed",
        "manual_review_required": True,
        "scope": "Exact excerpt linkage and structure only; verify meaning, speaker, status, latest context, assignment, and completeness.",
        "source_id": source_id,
        "source_sha256": source_sha256,
        "errors": counts["error"],
        "warnings": counts["warning"],
        "locally_checked_rows": check.rows,
        "issues": check.issues,
    }


def md_text(text):
    # Make directional controls visible in summaries without altering source matching.
    text = "".join(f"\u27e6U+{ord(c):04X}\u27e7" if category(c) == "Cf" and c not in "\u200c\u200d"
                   else c for c in text)
    return re.sub(r"([\\\x60*_{}\[\]()#+.!|>~])", r"\\\1", html.escape(text, quote=False))


def markdown(report):
    out = [
        "# Meeting action evidence",
        "",
        f"**{report['result']}** · {report['errors']} error(s), {report['warnings']} warning(s)",
        f"Manual review required: {report['scope']}",
    ]
    tick = chr(96)
    if report["source_id"]:
        out.append(f"Source: {tick}{report['source_id']}{tick}")
    if report["source_sha256"]:
        out.append(f"Source SHA-256: {tick}{report['source_sha256']}{tick}")
    out.extend(("", "## Locally checked rows"))
    if not report["locally_checked_rows"]:
        out.append("No locally checked rows. This does not establish that there were no actions or decisions.")
    for row in report["locally_checked_rows"]:
        out += ["", f"- **{row['id']} · {row['kind']} · {row['status']}**: {md_text(row['summary'])}"]
        if row["kind"] == "action" and row["status"] == "decided":
            owner = md_text(row["owner"]) if row["owner"] else "not confirmed"
            due = md_text(row["due_date"]) if row["due_date"] else "not confirmed"
            out.append(f"  - Owner: {owner}; due date: {due}")
        links = "; ".join(f"{role}: {', '.join(refs)}" for role, refs in row["line_ids"].items())
        out.append(f"  - Source lines: {links}")
    if report["issues"]:
        out.extend(("", "## Issues"))
        for issue in report["issues"]:
            out.append(f"- {issue['severity'].upper()} {issue['code']} at {issue['location']}: {issue['message']}")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="UTF-8 source snapshot JSON")
    parser.add_argument("register", type=Path, help="UTF-8 draft register JSON")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args(argv)

    check = Check()
    loaded = {}
    for field in ("source", "register"):
        try:
            loaded[field] = load(getattr(args, field))
        except (OSError, ValueError, RecursionError) as exc:
            detail = "could not read file" if isinstance(exc, OSError) else "invalid UTF-8 or JSON"
            if isinstance(exc, json.JSONDecodeError):
                detail = f"invalid JSON at line {exc.lineno}, column {exc.colno}"
            if isinstance(exc, StrictJSONError):
                detail = str(exc)
            check.issue("INPUT_ERROR", field, detail)
    if len(loaded) != 2:
        report = build_report(check, input_error=True)
        exit_code = 2
    else:
        source, source_sha256 = loaded["source"]
        source_id, lines = check.source(source)
        check.register(loaded["register"][0], source_id, lines)
        report = build_report(check, source_id, source_sha256)
        exit_code = 1 if report["errors"] else 0
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.format == "json" else markdown(report))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
