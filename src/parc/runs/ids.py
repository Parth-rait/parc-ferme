"""Run identifiers: 26-character ULIDs (Crockford base32)."""

from __future__ import annotations

import os
import time

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_run_id() -> str:
    """48-bit millisecond time then 80 random bits, sortable by creation time.

    Identifiers are not simulation draws, so ``os.urandom`` is used.
    """
    value = (time.time_ns() // 1_000_000) << 80 | int.from_bytes(os.urandom(10), "big")
    return "".join(_ALPHABET[(value >> shift) & 31] for shift in range(125, -1, -5))
