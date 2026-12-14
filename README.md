# Ops Evidence Skills

Two local-first [Agent Skills](https://agentskills.io/) for verifying business operations work before acting on it. The included CLIs use the Python standard library. The repository includes only invented examples.

| Skill | Use it for | What it will not do |
| --- | --- | --- |
| `supplier-quote-delta` | Compare two quote revisions at baseline volume. Normalize mass units and quarantine rows whose currency, terms, or identity cannot be aligned. | Guess exchange rates, resolve duplicates on your behalf, or award an order. |
| `meeting-action-evidence` | Check that an action register’s status, owner, and deadline point back to a recorded source. | Transcribe audio, prove that a quote entails a claim, or send anyone a reminder. |

Start with the relevant `skills/<name>/SKILL.md`. A compatible client can load the folder as a skill; without one, follow the instructions and run the bundled CLI directly. Copy only the skill directory you need. Do not commit real input files or reports.

## Why this exists

A quote may get compared at the wrong unit or on different delivery terms; a proposed action can become a seemingly confirmed deadline. These skills do not automate approval. They preserve enough evidence to show what changed, what did not compare, and what still needs a person’s judgment.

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
