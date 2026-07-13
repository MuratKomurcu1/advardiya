#!/usr/bin/env python3
"""Scoped local API helper for AdVardiya Codex sessions."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def _usage() -> int:
    print("usage:", file=sys.stderr)
    print("  advardiya_api.py capabilities", file=sys.stderr)
    print("  advardiya_api.py meta status|account|campaigns|report|audiences", file=sys.stderr)
    print("  advardiya_api.py meta insights [account|campaign|adset|ad] [date_preset]", file=sys.stderr)
    print("  advardiya_api.py meta preview JSON", file=sys.stderr)
    print("  advardiya_api.py meta execute CONFIRMATION_TOKEN", file=sys.stderr)
    print("  advardiya_api.py METHOD /api/codex/path [json-body]", file=sys.stderr)
    return 2


def _config() -> tuple[str, str] | None:
    base_url = (os.getenv("ADVARDIYA_URL") or os.getenv("ODYSSEUS_URL") or "").strip().rstrip("/")
    token = (os.getenv("ADVARDIYA_API_TOKEN") or os.getenv("ODYSSEUS_API_TOKEN") or "").strip()
    missing = []
    if not base_url:
        missing.append("ADVARDIYA_URL")
    if not token:
        missing.append("ADVARDIYA_API_TOKEN")
    if missing:
        print(f"missing {', '.join(missing)}; create a Codex Agent token in AdVardiya Settings", file=sys.stderr)
        return None
    return base_url, token


def _resolve_command(argv: list[str]) -> tuple[str, str, str | None] | None:
    if len(argv) < 2:
        return None
    command = argv[1].lower()
    if command == "capabilities":
        return "GET", "/api/codex/capabilities", None
    if command == "meta":
        if len(argv) < 3:
            return None
        action = argv[2].lower()
        fixed = {
            "status": "/api/codex/meta/status",
            "account": "/api/codex/meta/account",
            "campaigns": "/api/codex/meta/campaigns",
            "report": "/api/codex/meta/daily-report",
            "audiences": "/api/codex/meta/audiences",
        }
        if action in fixed:
            return "GET", fixed[action], None
        if action == "insights":
            level = argv[3].lower() if len(argv) >= 4 else "campaign"
            preset = argv[4] if len(argv) >= 5 else "yesterday"
            query = urllib.parse.urlencode({"level": level, "date_preset": preset})
            return "GET", f"/api/codex/meta/insights?{query}", None
        if action == "preview" and len(argv) >= 4:
            return "POST", "/api/codex/meta/actions/preview", " ".join(argv[3:])
        if action == "execute" and len(argv) == 4:
            return "POST", "/api/codex/meta/actions/execute", json.dumps({"confirmation_token": argv[3]})
        return None
    if len(argv) >= 3:
        return argv[1].upper(), argv[2], argv[3] if len(argv) > 3 else None
    return None


def main() -> int:
    resolved = _resolve_command(sys.argv)
    if resolved is None:
        return _usage()
    method, path, body = resolved
    if not path.startswith("/api/codex/"):
        print("refusing non-/api/codex path", file=sys.stderr)
        return 2
    config = _config()
    if config is None:
        return 2
    base_url, token = config
    data = None
    headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
    if body is not None:
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError as exc:
            print(f"invalid json body: {exc}", file=sys.stderr)
            return 2
        data = json.dumps(parsed).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(base_url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            print(response.read().decode("utf-8"))
            return 0
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", errors="replace")
        print(text or f"HTTP {exc.code}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"request failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
