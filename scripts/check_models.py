"""Time every chat model your NVIDIA key can see.

Usage (from the repo root):
    .venv\Scripts\python scripts\check_models.py            # all chat models
    .venv\Scripts\python scripts\check_models.py --timeout 30 qwen/qwen4-35b-a3b

Reads NVIDIA_API_KEY from the environment or .env (never printed). Each model gets
one tiny JSON request, all in parallel. Output is sorted fastest first with the
HTTP status and whether the reply was valid JSON. Use the fastest "JSON ok" model
as NVIDIA_MODEL in .env.
"""

import argparse
import asyncio
import json
import os
import re
import time
from pathlib import Path

import httpx

BASE = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
SKIP = re.compile(r"embed|rerank|vision|vl\b|guard|safety|reward|parse|clip|retriev|asr|tts", re.I)


def load_key() -> str:
    key = os.getenv("NVIDIA_API_KEY", "").strip()
    env = Path(__file__).resolve().parents[1] / ".env"
    if not key and env.exists():
        m = re.search(r"^NVIDIA_API_KEY=(.*)$", env.read_text(encoding="utf-8"), re.M)
        key = m.group(1).strip().strip("\"'") if m else ""
    if not key:
        raise SystemExit("NVIDIA_API_KEY is not set (environment or .env).")
    return key


async def probe(client: httpx.AsyncClient, key: str, model: str, timeout: float) -> dict:
    started = time.perf_counter()
    try:
        r = await client.post(
            f"{BASE}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "max_tokens": 120,
                "messages": [{"role": "user", "content": 'Reply with only this JSON: {"ok": true}'}],
            },
            timeout=timeout,
        )
        secs = time.perf_counter() - started
        if r.status_code != 200:
            return {"model": model, "status": r.status_code, "secs": secs, "json": False, "note": r.text[:50].strip()}
        text = (r.json()["choices"][0]["message"].get("content") or "").strip()
        try:
            json.loads(text)
            ok = True
        except ValueError:
            ok = False
        return {"model": model, "status": 200, "secs": secs, "json": ok, "note": "" if ok else (text[:40] or "empty reply")}
    except Exception as exc:  # timeouts and network errors
        return {"model": model, "status": type(exc).__name__, "secs": time.perf_counter() - started, "json": False, "note": ""}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("models", nargs="*", help="specific model ids (default: every chat model)")
    ap.add_argument("--timeout", type=float, default=60, help="seconds per model (default 60)")
    args = ap.parse_args()
    key = load_key()
    async with httpx.AsyncClient() as client:
        models = args.models
        if not models:
            r = await client.get(f"{BASE}/models", headers={"Authorization": f"Bearer {key}"}, timeout=30)
            r.raise_for_status()
            models = sorted(m["id"] for m in r.json()["data"] if not SKIP.search(m["id"]))
        print(f"Testing {len(models)} models in parallel (timeout {args.timeout:.0f}s)...\n")
        rows = await asyncio.gather(*[probe(client, key, m, args.timeout) for m in models])
    rows.sort(key=lambda x: (not x["json"], x["secs"]))
    print(f"{'MODEL':52} {'STATUS':12} {'SECONDS':>8}  RESULT")
    for x in rows:
        result = "JSON ok" if x["json"] else (x["note"] or "failed")
        print(f"{x['model']:52} {str(x['status']):12} {x['secs']:8.1f}  {result}")


if __name__ == "__main__":
    asyncio.run(main())
