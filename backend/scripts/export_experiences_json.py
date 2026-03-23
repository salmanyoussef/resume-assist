#!/usr/bin/env python3
"""Export experiences + profiles + testimonials to JSON (stdout or file).

  cd backend && .venv/bin/python scripts/export_experiences_json.py
  cd backend && .venv/bin/python scripts/export_experiences_json.py ./backup.json

Requires Weaviate reachable per app settings (.env).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_backend_root = Path(__file__).resolve().parent.parent
if str(_backend_root) not in sys.path:
    sys.path.insert(0, str(_backend_root))

from app.services.experience_export import build_experience_export_payload  # noqa: E402


def main() -> None:
    payload = build_experience_export_payload()
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if len(sys.argv) > 1:
        out = Path(sys.argv[1])
        out.write_text(text, encoding="utf-8")
        print(f"Wrote {out.resolve()}", file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()
