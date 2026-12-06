"""Write the OpenAPI document to docs/openapi.json. Run through `make openapi`."""

import json
import sys
from pathlib import Path

from app.main import app

OUT = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"


def main() -> int:
    text = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("docs/openapi.json is out of date: run `make openapi`", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
