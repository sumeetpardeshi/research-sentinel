#!/usr/bin/env python3
"""Create a Tensorlake cron schedule for a deployed application (POST /applications/.../cron-schedules)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--application",
        default=os.environ.get("TENSORLAKE_APPLICATION_NAME", "research_sentinel"),
        help="Deployed application function name (default: research_sentinel).",
    )
    parser.add_argument(
        "--cron",
        default=os.environ.get("TENSORLAKE_CRON_EXPRESSION", "0 * * * *"),
        help='Five-field cron expression (default: "0 * * * *" = hourly at minute 0).',
    )
    parser.add_argument(
        "--api-url",
        default=os.environ.get("TENSORLAKE_API_URL", "https://api.tensorlake.ai"),
        help="Tensorlake API base URL.",
    )
    args = parser.parse_args()

    api_key = os.environ.get("TENSORLAKE_API_KEY", "").strip()
    if not api_key:
        print("error: set TENSORLAKE_API_KEY", file=sys.stderr)
        return 1

    url = f"{args.api_url.rstrip('/')}/applications/{args.application}/cron-schedules"
    payload = json.dumps({"cron_expression": args.cron}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        print(f"HTTP {e.code}: {err_body}", file=sys.stderr)
        return 1
    except urllib.error.URLError as e:
        print(f"request failed: {e}", file=sys.stderr)
        return 1

    data = json.loads(raw)
    sid = data.get("schedule_id") or data.get("id")
    print(json.dumps({"schedule_id": sid, "cron_expression": args.cron, "application": args.application}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
