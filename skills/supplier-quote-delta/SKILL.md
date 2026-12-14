---
name: supplier-quote-delta
description: Compare two supplier quotation snapshots at explicit baseline volume and show matched price-only impact by currency. Use when auditing purchase quote changes across kg and metric-ton bases, or when duplicate lines, unmatched items, FX, or commercial terms could invalidate the comparison.
---

# Supplier quote delta

Use the offline CLI for two already authorized quote snapshots. It makes a matched-only comparison, not a savings forecast or a supplier recommendation. Leave source files unchanged.

1. Verify which snapshots and quote periods form the comparison. Choose stable supplier and item keys from the sources; a key must identify one comparable grade, size, packaging, or lot tier per snapshot. Never infer a mapping from similar descriptions. Map only real baseline volumes and confirmed terms; a missing volume is not zero. Preserve a source row or cell as "source_ref" when staging a CSV.
2. Read [the input contract and examples](references/quote-schema.md) when mapping input columns or reading an exception. Run "python3 scripts/quote_delta.py old.csv new.csv --baseline-period OLD --current-period NEW" from the skill folder, or invoke the script by its full path.
3. Report the impact separately per currency. State the matched pair count, baseline-volume basis, and anything excluded that could change the decision. Lead with flagged structural or comparability issues if the result is too partial to rely on. Give row references and the smallest clarification needed; don't turn unpriced lines into zero or presume a conversion, equivalent term, or duplicate winner.
4. Before relying on a material result, reconcile a matched pair against the original source and confirm that high-value, missing, and terms-changed lines have not been hidden in a net. The CLI does not approve a quote, modify a spreadsheet, or make commitments to a supplier.

