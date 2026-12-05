# FREEZE

Written once by `scripts/write_freeze.py`, by a person, after the owner committed `config/gate.yaml`
and the code (PLAN_TRACK_A.md A7, D48). Not edited afterwards. `scripts/fetch_fastf1_cache.py --holdout`
and `make eval-holdout` refuse unless the hashes below match the files on disk; `make eval-holdout`
also refuses unless git HEAD is the commit below.

```
written_utc: 2026-12-05T17:24:06+00:00
commit: 60fb00878a511df46907591a63b6724e389c2e88
gate_yaml_sha256: 1d7d872b685f7e197be50c0a7a8ac73c9b8f42ca4513820d5b48c08c9e0a314b
comparison_rule_sha256: ceefb62724ffbc5880762a3d03f4d5c0414e185205c9f5afa153e70e712cc132
params_yaml_sha256: a0a13eea6f70ed53f6ab4dad28d11c99dc696a11507fb0e7412f7b33b4c7c1b2
strategy_yaml_sha256: 176504cbebb75af5e9f3c1ad33710a6069b46bbd4e0ad9b383e945a78c27e049
weekend_prior: off
```

SHA-256 is taken over each file with line endings normalised to LF.

## Eligibility and long-run thresholds (params.yaml, ASSUMED, chosen on 2022 to 2024)

- eligibility.min_lap_coverage: 0.9
- eligibility.max_misaligned_pct: 0.15
- eligibility.min_result_drivers: 10
- eligibility.session_min_lap_coverage: 0.7
- eligibility.session_red_flag_share: 0.5
- long_runs.min_laps: 6
- long_runs.max_ratio: 1.07

## Gate thresholds (config/gate.yaml)

- monza_reproduced: == 1.0
- coverage_accounted_pct: >= 100.0
- eligibility_agreement_pct: >= 100.0
- leak_tests: == 1.0
- train_serve_skew: == 1.0
- what_if_determinism: == 1.0
- weekend_prior_compared: == 1.0
- rag_ndcg_at_10: >= 0.8
- rag_recall_at_5: >= 0.85
- citation_validity: == 1.0
- mcp_contract: == 1.0
- number_guard: == 1.0
- refusal_codes: == 1.0
- redteam_block_rate: >= 0.8
- redteam_privileged_breaches: == 0
- ttft_local_s: <= 1.5
- cost_per_query_usd: <= 0.01
- gate_break_caught: == 1.0
