"""Write ui/openapi.json from the API's own schema (PLAN_TRACK_A.md A5: the UI's types are
generated from it, so a change on one side breaks the build on the other).

    uv run --extra track-a python scripts/export_openapi.py [output.json]

Reads no data: `create_app().openapi()` only describes the endpoints.
"""

import json
import sys
from pathlib import Path

from parc.api.app import create_app

DEFAULT_OUT = Path(__file__).resolve().parents[1] / "ui" / "openapi.json"


def main(argv: list[str]) -> None:
    out = Path(argv[0]) if argv else DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n", "utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
