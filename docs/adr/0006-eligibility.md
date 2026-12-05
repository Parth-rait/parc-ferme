# ADR 0006: Eligibility is judged per race, and refusals are explicit

Status: accepted. Decisions: D54, D58, D73, D45 (Track A).

Context. Wet, red-flagged, shortened and data-thin races cannot be modelled honestly.

Decision. Eligibility judges the whole race, so a refused race is refused at every cut. Thresholds live in `params.yaml` and are `ASSUMED`, chosen on 2022 to 2024 only. A refusal returns `UNSUPPORTED_RACE_CONDITION` or `INSUFFICIENT_DATA`. A refused catalogue race answers its code even with no clean folder (D73). Circuit names map through `config/circuit_aliases.yaml`, not code (D58). The 2025 holdout is closed until `docs/FREEZE.md` exists (D48).

Consequences. The race list states that a refusal belongs to the race, not to a cut.
