"""CLI entry point: python -m agent report --coin raydium

Read-only. Fetches public CoinGecko data, prints a sourced diligence
memo to stdout, and saves the same memo to reports/<coin>-<date>.md.
No trading, no wallet, no private keys, no fund movement.
"""

from __future__ import annotations

import argparse
import os
import sys

from .client import CoinGeckoClient, CoinGeckoError, RateLimitedError
from .report import build_memo, utcnow


def resolve_coin(client, args):
    """Return (coin_id, coin_data, onchain_token, onchain_pools).

    --coin <id>: look the coin up, derive its Solana mint from the coin
    record, then fetch on-chain data for that mint.
    --address <mint>: look the token up on-chain first; if CoinGecko
    knows a coin id for it, fetch the full coin record too.
    """
    coin_id = args.coin
    coin_data = None
    onchain_token = None
    onchain_pools = None
    mint = args.address

    if mint:
        try:
            onchain_token = client.onchain_token("solana", mint)
        except CoinGeckoError as exc:
            print("warning: on-chain token lookup failed: %s" % exc,
                  file=sys.stderr)
        if onchain_token:
            from .client import _get_nested
            linked = _get_nested(
                onchain_token, "data", "attributes", "coingecko_coin_id"
            )
            if linked:
                coin_id = linked
    if coin_id:
        coin_data = client.coin(coin_id)
        if not mint:
            mint = client.solana_mint_from_coin(coin_data)
    if mint and not onchain_token:
        try:
            onchain_token = client.onchain_token("solana", mint)
        except CoinGeckoError as exc:
            print("warning: on-chain token lookup failed: %s" % exc,
                  file=sys.stderr)
    if mint:
        try:
            onchain_pools = client.onchain_token_pools("solana", mint)
        except CoinGeckoError as exc:
            print("warning: on-chain pools lookup failed: %s" % exc,
                  file=sys.stderr)
    if not coin_id:
        coin_id = mint or "unknown"
    return coin_id, coin_data, onchain_token, onchain_pools


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="agent",
        description="Solana token due-diligence agent (CoinGecko data only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    report_parser = sub.add_parser("report", help="print a diligence memo")
    report_parser.add_argument(
        "--coin", default=None,
        help="CoinGecko coin id, e.g. raydium, bonk, solana")
    report_parser.add_argument(
        "--address", default=None,
        help="Solana mint address, e.g. a token contract address")
    report_parser.add_argument(
        "--days", type=int, default=7,
        help="chart history in days (default 7)")
    report_parser.add_argument(
        "--out-dir", default="reports",
        help="directory to save the memo markdown (default reports)")
    report_parser.add_argument(
        "--no-save", action="store_true",
        help="print only; do not write a report file")
    args = parser.parse_args(argv)

    if args.command == "report":
        if not args.coin and not args.address:
            parser.error("report needs --coin <id> or --address <mint>")
        client = CoinGeckoClient()
        fetched_at = utcnow()
        try:
            coin_id, coin_data, onchain_token, onchain_pools = resolve_coin(
                client, args)
            chart_data = client.market_chart(coin_id, days=args.days) \
                if coin_id != "unknown" else None
            comparables = None
            categories = (coin_data or {}).get("categories") or []
            if categories:
                try:
                    category_id = client.category_id_for(categories[0])
                    if category_id:
                        comparables = client.markets_by_category(category_id)
                    else:
                        print("warning: could not resolve category %r to "
                              "an id; comparables skipped"
                              % categories[0], file=sys.stderr)
                except CoinGeckoError as exc:
                    print("warning: comparables lookup failed: %s" % exc,
                          file=sys.stderr)
        except RateLimitedError as exc:
            print("error: %s" % exc, file=sys.stderr)
            print("CoinGecko rate-limited this run. Wait a minute and "
                  "retry, or set COINGECKO_API_KEY for a higher limit.",
                  file=sys.stderr)
            return 2
        except CoinGeckoError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 2

        memo = build_memo(coin_id, coin_data, chart_data, onchain_token,
                          onchain_pools, comparables, fetched_at)
        print(memo)
        if not args.no_save:
            os.makedirs(args.out_dir, exist_ok=True)
            safe_coin = "".join(
                c if c.isalnum() or c in "-_" else "-" for c in coin_id)
            path = os.path.join(
                args.out_dir,
                "%s-%s.md" % (safe_coin, fetched_at.strftime("%Y-%m-%d")),
            )
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(memo)
            print("\nSaved to %s" % path, file=sys.stderr)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
