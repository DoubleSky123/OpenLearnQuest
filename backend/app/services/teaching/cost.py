"""What a planner call cost, estimated from its token counts (TA6.5 section 9: "token
counts, estimated cost with rate source").

The rates are anthropic_client.PRICES (the one file that names model IDs), copied by
hand from the provider's public pricing page (SOURCE) on CHECKED: look them up again
before a cost report is used for a budget. A model not listed there gets no
estimate, never a guess. Only a call the Anthropic client answered
is `billed`; a fake model's tokens (the tests, the load test) are made up, so its
estimate is only what the same tokens would cost, and reports keep it apart. A call
that failed before the provider returned token counts has no estimate (`usd` None),
though the provider may still have charged for it.

Prompt caching is not used, so the cache counts are usually zero; a cache write is
priced as a 5-minute write (the default lifetime). Requests are not pinned to a region
(`inference_geo`), so the US-only 1.1x multiplier does not apply.
"""
from __future__ import annotations

from .. import anthropic_client

SOURCE = anthropic_client.PRICES_SOURCE
CHECKED = anthropic_client.PRICES_CHECKED
RATES = anthropic_client.PRICES          # US dollars per million tokens, by model ID

TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def tokens(usage: dict | None) -> dict:
    u = usage or {}
    return {k: int(u.get(k) or 0) for k in TOKEN_KEYS}


def billed(client: str | None) -> bool | None:
    """True = the Anthropic client answered (a live call); False = a fake one; None =
    not recorded (a decision written before the client was kept)."""
    if client is None:
        return None
    return client == "anthropic"


def estimate(model: str | None, usage: dict | None, *, client: str | None = None) -> dict | None:
    """One call's estimated cost: {usd, tier, rates, tokens, billed, source, checked};
    None when no call was made (no model on the row)."""
    if not model:
        return None
    base = {"model": model, "billed": billed(client), "source": SOURCE, "checked": CHECKED}
    table = RATES.get(model)
    if table is None:
        return dict(base, usd=None, why="no_rate")
    if not usage:
        return dict(base, usd=None, why="no_tokens")
    t = tokens(usage)
    prompt = t["input_tokens"] + t["cache_creation_input_tokens"] + t["cache_read_input_tokens"]
    tier = "long" if prompt > table["long_over"] else "standard"
    r = table[tier]
    usd = (t["input_tokens"] * r["input"] + t["cache_creation_input_tokens"] * r["cache_write"]
           + t["cache_read_input_tokens"] * r["cache_read"] + t["output_tokens"] * r["output"]) / 1_000_000
    return dict(base, usd=round(usd, 8), tier=tier, rates=dict(r), tokens=t)


def add_up(estimates) -> dict:
    """Totals over estimates: calls, tokens, dollars; calls with no estimate are
    counted apart (`unpriced`), never as zero."""
    out = {"calls": 0, "priced": 0, "unpriced": 0, "usd": 0.0, **{k: 0 for k in TOKEN_KEYS}}
    for e in estimates:
        if e is None:
            continue
        out["calls"] += 1
        if e.get("usd") is None:
            out["unpriced"] += 1
            continue
        out["priced"] += 1
        out["usd"] += e["usd"]
        for k in TOKEN_KEYS:
            out[k] += (e.get("tokens") or {}).get(k, 0)
    out["usd"] = round(out["usd"], 6)
    return out
