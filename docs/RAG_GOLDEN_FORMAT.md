# RAG golden questions: file format (H5)

`eval/rag_golden.jsonl`: one JSON object per line, 45 questions across 2022 to 2025, at least one whose
answer changed between seasons. Written by a person before the index is tuned. Do not fill it from the
system's own output.

| field | meaning |
|---|---|
| `id` | unique, e.g. `q07` |
| `question` | the question as a user would ask it |
| `season` | 2022 to 2025 (2026 only for cross-era questions, asked as season 2026) |
| `event` | event id as in the manifest, e.g. `2024_monza`, that `event_starts` knows (the race start is the moment), or `null` |
| `on_date` | ISO date-time WITH a UTC offset (e.g. `2024-08-31T12:00+02:00`; a naive one is refused), used only when `event` is `null`; giving both `event` and `on_date` is an error; both `null` means end of season (UTC) |
| `relevant` | the articles that answer it: `{"doc": <manifest title>, "article": "30.5", "issue": 3}` |
| `relevant[].issue` | optional: the issue number in force at that moment (read it from the manifest). When set, retrieving that article with a different issue's text counts as `wrong_issue_or_date` and not as a hit |
| `expect` | `"answer"` or `"refusal"` (the documents do not answer it; `relevant` is then `[]`) |

Example line:

```json
{"id": "q07", "question": "How many sets of dry tyres does a driver get at Monza?", "season": 2024, "event": "2024_monza", "on_date": null, "relevant": [{"doc": "FIA Formula One Sporting Regulations 2024", "article": "30.4", "issue": 3}], "expect": "answer"}
```

Metrics (`parc.rules.answer.rag_metrics`): nDCG@10 and recall@5 over the `answer` questions, citation
validity, and counts of seven error modes, run for `mode="bm25"` first and then `"hybrid"`; results go
to `eval/rag_errors.md`. Retrieval error modes are exclusive per question, checked in this order:
`missed_retrieval`, `wrong_issue_or_date`, `wrong_article` (rank 1 not relevant), `partial_answer`.
Answer modes (need a model): `invalid_citation`, `unsupported_claim`, `wrong_refusal`.
