# Ops Evidence Skills

Two local-first [Agent Skills](https://agentskills.io/) for verifying business operations work before acting on it. The included CLIs use the Python standard library. The repository includes only invented examples.

| Skill | Use it for | What it will not do |
| --- | --- | --- |
| `supplier-quote-delta` | Compare two quote revisions at baseline volume. Normalize mass units and quarantine rows whose currency, terms, or identity cannot be aligned. | Guess exchange rates, resolve duplicates on your behalf, or award an order. |
| `meeting-action-evidence` | Check that an action register’s status, owner, and deadline point back to a recorded source. | Transcribe audio, prove that a quote entails a claim, or send anyone a reminder. |

Start with the relevant `skills/<name>/SKILL.md`. A compatible client can load the folder as a skill; without one, follow the instructions and run the bundled CLI directly. Copy only the skill directory you need. Do not commit real input files or reports.

## Try it in one minute / 一分鐘試跑

Run these commands from the repository root with Python 3.10+. The examples use invented data, need no install or account, and do not alter the inputs.

**Windows PowerShell:** Run `py --version` or `python --version`. If it reports Python 3.10 or newer, use that command in place of `python3` in the examples below. See the [Python guide for Windows](https://docs.python.org/3/using/windows.html). Windows 使用者可先確認 `py` 或 `python` 的版本，再取代下方指令中的 `python3`。

**1. Compare quotes / 比對報價**

```bash
python3 skills/supplier-quote-delta/scripts/quote_delta.py skills/supplier-quote-delta/assets/baseline.csv skills/supplier-quote-delta/assets/current.csv --baseline-period 2025-01 --current-period 2025-02
```

Expect 3 matched pairs and 6 review records. Verified price-only effects: USD +25 and EUR −50, never added together. 重複、不同幣別或不同交易條件的資料先列待查，不納入總額。

**2. Trace meeting actions / 核對會議待辦**

```bash
python3 skills/meeting-action-evidence/scripts/check_register.py skills/meeting-action-evidence/references/examples/source.json skills/meeting-action-evidence/references/examples/register.json --format json
```

Expect 5 rows checked, 0 errors, 2 warnings and `manual_review_required: true`. 警告提醒你哪個欄位沒確認；程式核對引文，不判斷對方是否真的承諾。

**Tell us where you got stuck.** If you have tried either example, please [open an issue](https://github.com/god20195/ops-evidence-skills/issues/new) with your OS, Python version, the command, and what you expected to see. Use only invented or otherwise shareable input; do not paste meeting transcripts or supplier records.

## Why this exists

A quote may get compared at the wrong unit or on different delivery terms; a proposed action can become a seemingly confirmed deadline. These skills do not automate approval. They preserve enough evidence to show what changed, what did not compare, and what still needs a person’s judgment.

## What a passing check still needs

In a self-run audit of five entries against [public W3C draft meeting minutes](https://www.w3.org/2026/09/03-dxwg-minutes), the checker found six unconfirmed fields and rejected a date that was not in the cited text. A second test linked a real name to the right line but assigned it to the wrong role: the line named a person to consult, not the person who owned the action. The checker passed that link with `manual_review_required: true`. Read the surrounding turns before assigning work. Also keep a proposal conditional when the meeting agreed to try a test, not to adopt the proposal.

實例：引文提到「向誰請教」，不等於「由誰負責」；同意先做測試，也不等於決定採用。即使連結核對通過，仍要回原文確認。

## 中文快速開始

- **報價差異：** 先用範例跑一次。以原報價的月用量計算單純價差；單位可換算，但幣別或交易條件不同要分開列，不能湊成總影響。
- **會議待辦：** 用已核對的逐段文字保留原編號。把決議、提案和未決事項分開；沒有資料證明負責人或期限就留白，不用猜的。

## Contributing

Open an issue with a minimal, fully invented example that reproduces the problem. Include the expected outcome, the actual outcome, and the command used. For a change to a decision rule, add a regression test with a positive and a negative case. No proprietary records, personal information, recordings, or credentials in issues, pull requests, fixtures, or logs.

## Run both fixture suites

From the repository root (Python 3.10 or later):

```bash
python3 -B -m unittest discover -s skills/supplier-quote-delta/tests -v
python3 -B -m unittest discover -s skills/meeting-action-evidence/tests -v
```

The tests exercise the offline CLIs. They do not measure whether every compatible agent chooses the correct Skill. Try an invented input first, inspect rejected rows or gaps, and verify representative findings against the source.
