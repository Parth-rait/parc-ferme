"""Figure, Cut and the five evidence labels (CLAUDE.md invariant 1; D37, D49)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Evidence = Literal["MEASURED", "INFERRED", "MODELLED", "CITED", "ASSUMED"]
Mode = Literal["ex_ante", "ex_post"]

_NEEDS_CAVEAT = {"INFERRED", "MODELLED", "ASSUMED"}


class Figure(BaseModel):
    """A number a user may see, with where it came from.

    `mode` is None only for figures that are not strategic; `parc.strategy` rejects a strategic
    figure without one (D49).
    """

    model_config = ConfigDict(frozen=True)

    value: float | int | str
    unit: str
    evidence: Evidence
    source: str
    caveat: str | None = None
    mode: Mode | None = None

    @model_validator(mode="after")
    def _caveat_for_estimates(self) -> Figure:
        if self.evidence in _NEEDS_CAVEAT and not (self.caveat and self.caveat.strip()):
            raise ValueError(f"a {self.evidence} figure needs a non-empty caveat")
        return self


class Cut(BaseModel):
    """What may be read: race rows with lap <= `lap`, plus the weekend sessions before the race."""

    model_config = ConfigDict(frozen=True)

    race_id: str
    lap: int = Field(ge=0)
