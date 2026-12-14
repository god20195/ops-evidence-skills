# Input contract and interpretation

The script uses Python 3.10+ and its standard library, reads local UTF-8 CSV (UTF-8 BOM accepted), and writes JSON to stdout. It does not call external services. CSV must have a header, comma delimiters, and the same number of columns on each nonempty record.

## Required columns

Both inputs:

| Column | Enter |
| --- | --- |
| supplier_id, item_id | Stable, case-sensitive identifiers. One row per supplier-item key on each side. If commercial tiers are genuinely separate comparable lines, give them distinct established item IDs. |
| quote_period | Exact label expected for that file. For example, 2025-01 in the baseline and 2025-02 in the current file. Pass both expected labels explicitly. Same-period comparisons of distinct revisions are supported. |
| currency | Explicit 3-letter currency code. Lowercase is normalized; the tool checks syntax, not ISO membership. XXX and XTS are excluded. Confirm the source's currency yourself. |
| unit_price | Price in currency units per unit in price_unit. Use plain nonnegative decimals with 1–30 total digits and up to 12 fractional digits. No signs, grouping separators, symbols, exponents, or missing values. |
| price_unit | kg, kilogram(s), mt, t, tonne(s), metric ton(s), metric tonne(s), or metric-ton(s), case-insensitive. “ton” by itself is ambiguous and is not accepted. Do not use a mass unit for a price quoted by piece, roll, or lot. |
| delivery_terms, delivery_location | Explicit term and its named location. Use consistent, verified labels rather than incomplete abbreviations or a guessed origin. |
| tax_basis, price_basis | Explicit tax inclusion status and pricing basis. Define price_basis consistently: base only or all-in, whether extras/surcharges are included, any volume break or other condition that changes commercial comparability. |

Baseline only:

| Column | Enter |
| --- | --- |
| baseline_volume | The explicitly approved reference volume at which to evaluate both prices, not the new offer quantity. Same decimal rules as unit_price. A known zero is allowed and yields zero price-only exposure. |
| volume_unit | The explicit baseline volume unit (kg or metric-ton aliases above). |

An optional source_ref can preserve the original workbook cell range or source record ID. For example: "Demo Quotes B2:G2". Other columns are ignored. Whitespace at the ends of fields is trimmed; identity and commercial terms remain case-sensitive. Blank values and some common unconfirmed markers (e.g. unknown, n/a, tbd, 待確認) block a match. The tool does not decide that two descriptions mean the same thing; align them upstream only when source evidence proves equivalence.

## Calculation and review

- **Per pair:** (current price/metric ton − baseline price/metric ton) × baseline metric tons. One metric ton is exactly 1,000 kg. Positive means higher cost; negative means lower cost **at that baseline volume**. Zero baseline volume means no measured exposure, not no price change.
- **Per currency:** sum only matched impacts in that currency. An absent currency total means there were no matched pairs for that currency, not a zero impact. No grand total across currencies and no FX conversion. The report uses exact decimal strings; round only for presentation and disclose the rounding basis if it matters.
- **Requires review:** keys present on just one side, duplicate keys, blank or incompatible terms, mismatched currency, records outside their own snapshot's expected period, or unsupported numeric/unit inputs. The entire affected key is excluded, even if one of several duplicates looks usable. Blank identities cannot be paired; each such row is an individual review record. Unexpected periods are quarantined, not moved to another period.
- **Not estimated:** changes due to volume, product mix, supplier switching, FX, freight/tax basis changes, or missing quotes. Current volume is not read. Accounting performance or realized savings requires separate evidence.
- **Traceability:** rows has both sets of CSV references. line and end_line are 1-based **physical** CSV line numbers, including the header and blank lines. The refs also include source_ref if supplied. review_records counts keys (and individual rows without keys), not raw CSV rows; each reason is counted at most once per review record.
- **Exit codes:** 0 for a structurally valid run; with --strict, 1 if any key or row needs review or either input has no records (complete JSON still emitted). 2 for invalid arguments/read errors/structural data errors (no report). input_warnings marks header-only inputs independently of review_records.

## English example

From this skill directory run:

    python3 scripts/quote_delta.py assets/baseline.csv assets/current.csv \
      --baseline-period 2025-01 --current-period 2025-02

The synthetic coupling quote moved from USD 2.50/kg to USD 2,600 per metric ton. At 1,250 kg of baseline volume, the price-only increase is USD 125. The gasket dropped USD 100 at its own baseline volume, for a **net USD 25 increase** across the two matched USD pairs. The matched EUR pair is reported separately at **−50 EUR**. Do not merge those totals or include the unpaired items in either total.

## 繁體中文範例

比較 2025 年 1、2 月供應商報價。接頭舊價 USD 2.50/kg、新價 USD 2,600/公噸，兩期稅費、交貨地、價格條件相同。舊期基準量 1,250 kg = 1.25 公噸，價差是 USD 100/公噸，**同量下成本增加 USD 125**，不等於實際多付 USD 125。另一筆墊片同量試算減少 USD 100，因此兩筆美元報價淨增 USD 25；歐元料件減少 EUR 50，分開列，不猜匯率。

若兩份報價都寫 FCA、但指定交貨地不同，仍不可拿單價直接算價差。先列兩份 CSV 的列號與不同地點，請確認是報價條件變動或資料誤植；原始條件未核實前，不把該筆算進合計。

