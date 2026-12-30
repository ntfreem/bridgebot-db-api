#!/usr/bin/env python3
"""Generate an API key and its key-store record. The raw key is printed once; only the SHA-256 hash is stored.

Usage: python scripts/generate_api_key.py --key-id partner1 --scopes kb.read,kb.internal \
           --instance-ids 11111111-2222-4333-8444-555555555555 [--expires-at 2027-12-31T00:00:00Z] [--append keys.json]
"""
import argparse
import hashlib
import json
import re
import secrets
import sys
from pathlib import Path

SCOPES = {"kb.read", "kb.internal", "kb.restricted", "kb.export", "kb.admin"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-id", required=True)
    ap.add_argument("--scopes", required=True)
    ap.add_argument("--instance-ids", required=True)
    ap.add_argument("--expires-at")
    ap.add_argument("--append", help="Key-store JSON file to append/replace the record in")
    a = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9]{3,32}", a.key_id):
        sys.exit("key-id must be 3-32 alphanumeric characters (no underscores)")
    scopes = sorted({s.strip() for s in a.scopes.split(",") if s.strip()})
    if set(scopes) - SCOPES:
        sys.exit(f"unknown scopes: {set(scopes) - SCOPES}")
    raw = f"bbkb_{a.key_id}_{secrets.token_urlsafe(32)}"
    record = {"key_id": a.key_id, "key_sha256": hashlib.sha256(raw.encode()).hexdigest(), "scopes": scopes,
              "instance_ids": [i.strip() for i in a.instance_ids.split(",") if i.strip()]}
    if a.expires_at:
        record["expires_at"] = a.expires_at
    if a.append:
        p = Path(a.append)
        store = json.loads(p.read_text()) if p.exists() else []
        store = [r for r in store if r["key_id"] != a.key_id] + [record]
        p.write_text(json.dumps(store, indent=1))
        p.chmod(0o600)
    print(json.dumps({"api_key": raw, "record": record}, indent=1))


if __name__ == "__main__":
    main()
