#!/usr/bin/env python3
"""Write the OpenAPI 3.1 document to docs/openapi.json (no database needed)."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("KB_DATABASE_URL", "postgresql://placeholder@localhost/placeholder")

from app.main import app  # noqa: E402

spec = app.openapi()
(ROOT / "docs" / "openapi.json").write_text(json.dumps(spec, indent=1))
ops = [(m.upper(), p, o["operationId"]) for p, item in spec["paths"].items() for m, o in item.items()]
print(f"OpenAPI {spec['openapi']}: {len(spec['paths'])} paths, {len(ops)} operations")
for m, p, oid in ops:
    print(f"{m:5} {p:42} {oid}")
