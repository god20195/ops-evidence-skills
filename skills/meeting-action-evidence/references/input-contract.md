# Input contract

Supply one UTF-8 source snapshot and one draft register, both JSON (UTF-8 BOM accepted). See the runnable [source](examples/source.json) and [register](examples/register.json).

- Source object: required keys **source_id**, **lines**. Each line has **id** and **text**, one nonblank physical line.
- Register object: required keys **source_id**, **items**. Every item has **id**, **kind** (action or decision), **status** (decided, proposed, or unresolved), **summary** (nonblank, single-line), **owner**, **due_date**, and **evidence**.
- IDs are case-sensitive ASCII, 1–64 characters, starting with a letter or digit and allowing underscores, periods, colons, and hyphens thereafter. Line and item IDs must be unique within their own file. Use the same source ID in both files, and give revisions different IDs. Preserve source order and speaker labels. For multiple sources, use one authorized snapshot with unique line-ID prefixes and keep original provenance in the handoff.
- An evidence citation is an object with **line_id** and **quote**. The quote is an exact contiguous substring of the cited line, without outer whitespace. No folding, normalization, or ellipses. Quote several lines separately. Every evidence object needs a nonempty **statement** array of citations; **owner** and **due_date** arrays are separate, required for the corresponding non-null value and omitted otherwise.
- Only decided actions can assert an owner or due date. Either may be null independently. Owner uses the literal source label and due date must be a real YYYY-MM-DD date already present in a cited field excerpt. Keep timing such as “next Friday” in statement evidence, not a silently normalized deadline. Tentative field evidence goes under statement. If a decided action has no confirmed owner or date, the checker warns without forcing a value.
- Exact quotes can deny an assignment or describe an earlier, superseded decision. Read surrounding and later lines; the checker cannot evaluate meaning, adjudicate conflicts, verify speaker or authority, or detect omissions.

## CLI output

From the skill folder:

```bash
python3 scripts/check_register.py references/examples/source.json references/examples/register.json
python3 scripts/check_register.py references/examples/source.json references/examples/register.json --format json
```

Exit 0: linkage_passed, no mechanical errors (semantic review still required). Exit 1: linkage_failed, structure or linkage errors. Exit 2: input_error, unreadable or invalid JSON; invalid CLI usage also returns 2. The report covers only submitted items; an empty register is valid but proves nothing about meeting completeness.

The CLI uses no network and writes only to stdout. It emits source ID and SHA-256 of the source file bytes, summaries, role-specific line IDs, and issue locations. With an overall failure even structurally checked rows are working notes only. It does not repeat exact quotations, but summaries or owners can still be sensitive.
