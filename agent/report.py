"""Build a sourced due-diligence memo (Markdown) from fetched CoinGecko data.

Rule enforced throughout: every number in the memo comes from a value
fetched from the CoinGecko API in this run. Where an endpoint returns
nothing usable, the memo says "not available" and never invents a number.
The "Why it moved" section is descriptive only — it ties the observed
price/volume move to the fetched data and does not claim a cause the
data cannot support. It is not investment advice.
"""

from __future__ import annotations

import datetime

from .client import _get_nested


def fmt_usd(value):
    if value is None:
        return "n/a"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if value == 0:
        return "$0"
    if abs(value) >= 1_000_000_000:
        return "$%.2fB" % (value / 1_000_000_000)
    if abs(value) >= 1_000_000:
        return "$%.2fM" % (value / 1_000_000)
    if abs(value) >= 1:
        return "$%.2f" % value
    return "$%.6g" % value


def fmt_pct(value):
    if value is None:
        return "n/a"
    try:
        return "%+.2f%%" % float(value)
    except (TypeError, ValueError):
        return "n/a"


def fmt_num(value):
    if value is None:
        return "n/a"
    try:
        return "{:,.0f}".format(float(value))
    except (TypeError, ValueError):
        return "n/a"


def _adjusted_supply(attrs):
    """On-chain total_supply arrives in base units: divide by 10**decimals.

    Without the adjustment a 6-decimal token prints a supply 1,000,000x
    too large (e.g. RAY showed 554,997,243,044,997 instead of
    554,997,243). When decimals is missing or unparsable, return the raw
    value so nothing is invented.
    """
    try:
        supply = float(attrs.get("total_supply"))
        decimals = int(attrs.get("decimals"))
    except (TypeError, ValueError):
        return attrs.get("total_supply")
    return supply / (10 ** decimals)


def chart_range(chart_data):
    """Return (low, high, first_price, last_price) from market_chart prices."""
    prices = _get_nested(chart_data or {}, "prices", default=[]) or []
    values = [p[1] for p in prices if isinstance(p, (list, tuple)) and len(p) == 2]
    if not values:
        return None, None, None, None
    return min(values), max(values), values[0], values[-1]


def why_it_moved(market, low_7d, high_7d):
    """Plain-language read of the move, grounded only in fetched numbers."""
    price = _get_nested(market, "current_price", "usd")
    chg_24h = _get_nested(market, "price_change_percentage_24h")
    chg_7d = _get_nested(market, "price_change_percentage_7d_in_currency", "usd")
    volume = _get_nested(market, "total_volume", "usd")
    mcap = _get_nested(market, "market_cap", "usd")

    lines = []
    if chg_24h is None:
        lines.append(
            "- The 24h price change was not returned by the API, so no "
            "directional read is made."
        )
        return "\n".join(lines)

    direction = "up" if chg_24h >= 0 else "down"
    lines.append(
        "- Price is %s %s over the last 24h (current price %s)."
        % (direction, fmt_pct(chg_24h), fmt_usd(price))
    )
    if chg_7d is not None:
        if (chg_7d >= 0) != (chg_24h >= 0):
            lines.append(
                "- The 24h move runs against the 7d trend (%s), so the "
                "last day looks like a reversal rather than a continuation."
                % fmt_pct(chg_7d)
            )
        else:
            lines.append(
                "- The 24h move is in the same direction as the 7d trend "
                "(%s), so it reads as a continuation, not a one-day blip."
                % fmt_pct(chg_7d)
            )
    if low_7d is not None and high_7d is not None and price is not None and high_7d > low_7d:
        position = (price - low_7d) / (high_7d - low_7d) * 100
        lines.append(
            "- Price sits %.0f%% of the way up its own 7-day range "
            "(low %s, high %s): %s."
            % (
                position, fmt_usd(low_7d), fmt_usd(high_7d),
                "near the top of the range" if position >= 75
                else "near the bottom of the range" if position <= 25
                else "in the middle of the range",
            )
        )
    if volume is not None and mcap:
        ratio = volume / mcap * 100
        lines.append(
            "- 24h volume is %s, which is %.1f%% of market cap — %s."
            % (
                fmt_usd(volume), ratio,
                "unusually active turnover for one day" if ratio >= 20
                else "elevated turnover" if ratio >= 5
                else "modest turnover relative to market cap",
            )
        )
    lines.append(
        "- What this does not establish: the data above describe price "
        "and volume only. They do not by themselves prove why buyers or "
        "sellers acted, and no news, social or on-chain event is claimed "
        "here unless it appears in the fetched data above."
    )
    return "\n".join(lines)


def build_memo(coin_id, coin_data, chart_data, onchain_token, onchain_pools,
               comparables, fetched_at):
    """Assemble the memo. ``coin_data`` may be None (address-only lookup)."""
    market = _get_nested(coin_data or {}, "market_data", default={}) or {}
    name = _get_nested(coin_data or {}, "name")
    symbol = _get_nested(coin_data or {}, "symbol")
    if not name and onchain_token:
        attrs = _get_nested(onchain_token, "data", "attributes", default={}) or {}
        name = attrs.get("name")
        symbol = attrs.get("symbol")
    title_name = name or coin_id
    title_symbol = (" (%s)" % symbol.upper()) if symbol else ""
    low_7d, high_7d, _first, _last = chart_range(chart_data)

    ts = fetched_at.strftime("%Y-%m-%d %H:%M UTC")
    lines = []
    lines.append("# Due-diligence memo: %s%s" % (title_name, title_symbol))
    lines.append("")
    lines.append("CoinGecko id: `%s` | Fetched: %s" % (coin_id, ts))
    lines.append("")
    lines.append("> Data provided by CoinGecko. Every figure below is "
                 "traced to a CoinGecko API response fetched for this "
                 "memo; where an endpoint returned nothing usable the "
                 "memo says so instead of inventing a number.")
    lines.append("")

    # -- snapshot ----------------------------------------------------------
    lines.append("## 1. Snapshot")
    lines.append("")
    lines.append("Source: `GET /coins/{id}` (market_data) and "
                 "`GET /simple/price` — fetched %s." % ts)
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    lines.append("| Price (USD) | %s |" % fmt_usd(_get_nested(market, "current_price", "usd")))
    lines.append("| 24h change | %s |" % fmt_pct(_get_nested(market, "price_change_percentage_24h")))
    lines.append("| 7d change | %s |" % fmt_pct(_get_nested(market, "price_change_percentage_7d_in_currency", "usd")))
    lines.append("| Market cap | %s |" % fmt_usd(_get_nested(market, "market_cap", "usd")))
    lines.append("| 24h volume | %s |" % fmt_usd(_get_nested(market, "total_volume", "usd")))
    lines.append("| Circulating supply | %s %s |" % (
        fmt_num(_get_nested(market, "circulating_supply")),
        (symbol or "").upper(),
    ))
    lines.append("| Total supply | %s %s |" % (
        fmt_num(_get_nested(market, "total_supply")),
        (symbol or "").upper(),
    ))
    lines.append("| 24h low / high | %s / %s |" % (
        fmt_usd(_get_nested(market, "low_24h", "usd")),
        fmt_usd(_get_nested(market, "high_24h", "usd")),
    ))
    lines.append("| 7d low / high (chart) | %s / %s |" % (fmt_usd(low_7d), fmt_usd(high_7d)))
    categories = _get_nested(coin_data or {}, "categories", default=[]) or []
    lines.append("| Categories | %s |" % (", ".join(categories) if categories else "n/a"))
    lines.append("")

    # -- liquidity & pools ---------------------------------------------------
    lines.append("## 2. Liquidity & pools (Solana)")
    lines.append("")
    pools = _get_nested(onchain_pools or {}, "data", default=[]) or []
    if not isinstance(pools, list):
        pools = []
    if pools:
        lines.append("Source: `GET /onchain/networks/solana/tokens/{address}/pools` — fetched %s." % ts)
        lines.append("")
        lines.append("| Pool | DEX | Price (USD) | Liquidity (USD) | 24h volume (USD) |")
        lines.append("|---|---|---|---|---|")
        for pool in pools[:3]:
            attrs = pool.get("attributes", {}) or {}
            lines.append("| %s | %s | %s | %s | %s |" % (
                attrs.get("name", "n/a"),
                attrs.get("dex_id", "n/a"),
                fmt_usd(attrs.get("base_token_price_usd")),
                fmt_usd(attrs.get("reserve_in_usd")),
                fmt_usd(_get_nested(attrs, "volume_usd", "h24")),
            ))
    else:
        lines.append("Source: `GET /onchain/networks/solana/tokens/{address}/pools`.")
        lines.append("")
        lines.append("No pool data was returned for this token in this run "
                     "— liquidity is marked not available, not estimated.")
    lines.append("")

    # -- holder concentration / security --------------------------------------
    lines.append("## 3. Holder concentration & token security")
    lines.append("")
    attrs = _get_nested(onchain_token or {}, "data", "attributes", default={}) or {}
    if attrs:
        lines.append("Source: `GET /onchain/networks/solana/tokens/{address}` — fetched %s." % ts)
        lines.append("")
        lines.append("| Field | Value |")
        lines.append("|---|---|")
        lines.append("| On-chain name / symbol | %s / %s |" % (attrs.get("name", "n/a"), attrs.get("symbol", "n/a")))
        lines.append("| Price (USD, on-chain) | %s |" % fmt_usd(attrs.get("price_usd")))
        lines.append("| Market cap (USD, on-chain) | %s |" % fmt_usd(attrs.get("market_cap_usd")))
        lines.append("| Fully diluted valuation | %s |" % fmt_usd(attrs.get("fdv_usd")))
        lines.append("| Total supply (on-chain) | %s |" % fmt_num(_adjusted_supply(attrs)))
        lines.append("| 24h volume (USD, on-chain) | %s |" % fmt_usd(_get_nested(attrs, "volume_usd", "h24")))
        lines.append("")
    lines.append("Holder concentration: not available from the CoinGecko "
                 "public endpoints used in this run — the endpoints above "
                 "do not return a holder distribution, so no concentration "
                 "figure is stated.")
    lines.append("")
    lines.append("Token security flags (mint authority, freeze authority, "
                 "honeypot checks): not available from the CoinGecko "
                 "public endpoints used in this run — no flag is claimed "
                 "either way. Do not treat the absence of a flag here as "
                 "proof that a token is safe.")
    lines.append("")

    # -- comparables -----------------------------------------------------------
    lines.append("## 4. Comparable tokens")
    lines.append("")
    rows = [c for c in (comparables or [])
            if isinstance(c, dict) and c.get("id") != coin_id][:4]
    if rows:
        lines.append("Source: `GET /coins/markets` (same first category, "
                     "by market cap) — fetched %s." % ts)
        lines.append("")
        lines.append("| Token | Price (USD) | 24h change | Market cap |")
        lines.append("|---|---|---|---|")
        for item in rows:
            lines.append("| %s (%s) | %s | %s | %s |" % (
                item.get("name", "n/a"), (item.get("symbol") or "").upper(),
                fmt_usd(item.get("current_price")),
                fmt_pct(item.get("price_change_percentage_24h")),
                fmt_usd(item.get("market_cap")),
            ))
    else:
        lines.append("No comparable-token data was returned for this run "
                     "(no category on the coin record, or the markets "
                     "endpoint returned nothing) — comparables are marked "
                     "not available.")
    lines.append("")

    # -- why it moved ------------------------------------------------------------
    lines.append("## 5. Why it moved")
    lines.append("")
    lines.append(why_it_moved(market, low_7d, high_7d))
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("Method: this memo is generated by a read-only agent. It "
                 "fetches public market and on-chain data from CoinGecko, "
                 "reports what was returned, and explains the move only "
                 "from those numbers. It does not trade, hold a wallet, "
                 "or move funds. Data provided by CoinGecko.")
    lines.append("")
    lines.append("This memo is not investment advice.")
    return "\n".join(lines)


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc)
