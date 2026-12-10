"""CoinGecko REST client for the Long Tail due-diligence agent.

Self-written for the Superteam Earn Long Tail hackathon (AI Agents track).
Uses only the public CoinGecko API. No trading, no wallet, no private keys.

API key handling:
- If COINGECKO_API_KEY is set in the environment, it is sent as
  ``x-cg-demo-api-key`` (the CoinGecko Demo plan header).
- A Pro/Analyst plan key (such as the free Analyst key from the
  Long Tail hackathon access form) must instead go to the Pro root
  ``https://pro-api.coingecko.com/api/v3`` with the
  ``x-cg-pro-api-key`` header — the public root answers those keys
  with HTTP 400 / error 10010. Set both through the environment::

      COINGECKO_API_BASE_URL=https://pro-api.coingecko.com/api/v3
      COINGECKO_API_KEY_HEADER=x-cg-pro-api-key

  The defaults keep the Demo plan behaviour, so keyless and Demo-key
  runs are unchanged.
- If no key is set, requests are sent keyless. The public endpoints used
  here work keyless at a lower rate limit; a 429 response is retried once
  after the server's Retry-After delay, then surfaced as RateLimitedError
  instead of being silently papered over.
"""

from __future__ import annotations

import os
import time

import requests

BASE_URL = "https://api.coingecko.com/api/v3"
DEFAULT_KEY_HEADER = "x-cg-demo-api-key"
MAX_RETRY_AFTER_SECONDS = 60


class CoinGeckoError(Exception):
    """A CoinGecko request failed for a reason other than rate limiting."""


class RateLimitedError(CoinGeckoError):
    """CoinGecko returned HTTP 429 even after one retry."""


def _get_nested(data, *keys, default=None):
    """Walk nested dicts safely; return ``default`` if any step is missing."""
    current = data
    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key, default)
        if current is None:
            return default
    return current


class CoinGeckoClient:
    """Minimal client over the CoinGecko v3 REST API."""

    def __init__(self, api_key=None, session=None, timeout=15):
        self.api_key = api_key if api_key is not None else os.environ.get(
            "COINGECKO_API_KEY", ""
        )
        self.base_url = os.environ.get("COINGECKO_API_BASE_URL", BASE_URL)
        self.key_header = os.environ.get(
            "COINGECKO_API_KEY_HEADER", DEFAULT_KEY_HEADER)
        self.session = session if session is not None else requests.Session()
        self.timeout = timeout

    def _headers(self):
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers[self.key_header] = self.api_key
        return headers

    def _get(self, path, params=None):
        url = self.base_url + path
        last_error = None
        for attempt in (1, 2):
            try:
                response = self.session.get(
                    url, params=params or {}, headers=self._headers(),
                    timeout=self.timeout,
                )
            except requests.exceptions.RequestException as exc:
                # Transient transport failure (proxy reset, dropped
                # connection, timeout): retry once, then report it as a
                # plain client error instead of crashing the caller.
                last_error = CoinGeckoError(
                    "CoinGecko request failed for %s: %s" % (path, exc))
                if attempt == 1:
                    time.sleep(5)
                    continue
                raise last_error
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After", "10")
                try:
                    wait = min(int(retry_after), MAX_RETRY_AFTER_SECONDS)
                except ValueError:
                    wait = 10
                last_error = RateLimitedError(
                    "CoinGecko rate limit (HTTP 429) on %s; "
                    "server asked to wait %ss" % (path, wait)
                )
                if attempt == 1:
                    time.sleep(wait)
                    continue
                raise last_error
            if response.status_code == 404:
                raise CoinGeckoError(
                    "CoinGecko returned 404 for %s — check the coin id "
                    "or token address" % path
                )
            try:
                response.raise_for_status()
            except requests.HTTPError as exc:
                raise CoinGeckoError(
                    "CoinGecko request failed for %s: %s" % (path, exc)
                ) from exc
            return response.json()
        raise last_error  # pragma: no cover - loop always raises or returns

    # -- market endpoints -------------------------------------------------

    def simple_price(self, coin_ids, vs_currency="usd"):
        """GET /simple/price — current price and 24h change for ids."""
        return self._get(
            "/simple/price",
            {"ids": ",".join(coin_ids), "vs_currencies": vs_currency,
             "include_24hr_change": "true"},
        )

    def coin(self, coin_id):
        """GET /coins/{id} — full market data, links and categories."""
        return self._get(
            "/coins/%s" % coin_id,
            {"localization": "false", "tickers": "false",
             "market_data": "true", "community_data": "false",
             "developer_data": "false", "sparkline": "false"},
        )

    def market_chart(self, coin_id, days=7):
        """GET /coins/{id}/market_chart — price/volume history (days)."""
        return self._get(
            "/coins/%s/market_chart" % coin_id,
            {"vs_currency": "usd", "days": str(days)},
        )

    def categories_list(self):
        """GET /coins/categories/list — display name -> category_id map.

        The /coins/markets endpoint takes a category *id* (e.g.
        "decentralized-exchange"), while a coin record carries display
        names (e.g. "Decentralized Exchange (DEX)"). This resolves one
        to the other; passing a display name to /coins/markets 404s.
        """
        return self._get("/coins/categories/list")

    def markets_by_category(self, category_id, per_page=5):
        """GET /coins/markets — top coins in a category, by market cap.

        ``category_id`` must be a category id, not a display name —
        use :meth:`categories_list` to resolve it first.
        """
        return self._get(
            "/coins/markets",
            {"vs_currency": "usd", "category": category_id,
             "order": "market_cap_desc", "per_page": str(per_page),
             "page": "1", "sparkline": "false",
             "price_change_percentage": "24h"},
        )

    def category_id_for(self, display_name):
        """Resolve a category display name to its id, or None."""
        try:
            entries = self.categories_list()
        except CoinGeckoError:
            return None
        for entry in entries or []:
            if isinstance(entry, dict) and entry.get("name") == display_name:
                return entry.get("category_id")
        return None

    # -- on-chain endpoints (CoinGecko Onchain API, Solana) ---------------

    def onchain_token(self, network, address):
        """GET /onchain/networks/{network}/tokens/{address}."""
        return self._get(
            "/onchain/networks/%s/tokens/%s" % (network, address)
        )

    def onchain_token_pools(self, network, address):
        """GET /onchain/networks/{network}/tokens/{address}/pools."""
        return self._get(
            "/onchain/networks/%s/tokens/%s/pools" % (network, address)
        )

    @staticmethod
    def solana_mint_from_coin(coin_data):
        """Return the Solana mint address for a coin, or None."""
        return _get_nested(coin_data, "platforms", "solana")
