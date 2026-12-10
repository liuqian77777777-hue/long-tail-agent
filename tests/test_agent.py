"""Offline tests for the due-diligence agent (no network, mocked API).

Run:  python -m unittest discover -s tests -v
"""

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent.client import CoinGeckoClient, RateLimitedError  # noqa: E402
from agent.report import build_memo, chart_range, fmt_pct, fmt_usd, utcnow  # noqa: E402


class FakeResponse:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception("HTTP %s" % self.status_code)


class FakeSession:
    """A session that answers from a dict of path -> FakeResponse."""

    def __init__(self, mapping):
        self.mapping = mapping
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params, headers))
        # Longest path first, so /market_chart beats /coins/raydium.
        for path in sorted(self.mapping, key=len, reverse=True):
            if path in url:
                response = self.mapping[path]
                if isinstance(response, list):
                    return response.pop(0)
                return response
        return FakeResponse(404, {"error": "not found"})


COIN_FIXTURE = {
    "id": "raydium",
    "name": "Raydium",
    "symbol": "ray",
    "categories": ["Decentralized Exchange (DEX)"],
    "platforms": {"solana": "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R"},
    "market_data": {
        "current_price": {"usd": 1.19},
        "price_change_percentage_24h": 2.5,
        "price_change_percentage_7d_in_currency": {"usd": -4.0},
        "market_cap": {"usd": 345000000},
        "total_volume": {"usd": 52000000},
        "circulating_supply": 290000000,
        "total_supply": 555000000,
        "low_24h": {"usd": 1.10},
        "high_24h": {"usd": 1.25},
    },
}

CHART_FIXTURE = {
    "prices": [[1700000000000, 1.20], [1700086400000, 1.10],
               [1700172800000, 1.19]],
}

ONCHAIN_TOKEN_FIXTURE = {
    "data": {"attributes": {
        "name": "Raydium", "symbol": "RAY",
        "coingecko_coin_id": "raydium",
        "price_usd": "1.19", "market_cap_usd": "345000000",
        "fdv_usd": "660000000", "total_supply": "555000000",
        "volume_usd": {"h24": "52000000"},
    }}
}

ONCHAIN_POOLS_FIXTURE = {
    "data": [{"attributes": {
        "name": "RAY / SOL", "dex_id": "raydium",
        "base_token_price_usd": "1.19", "reserve_in_usd": "12000000",
        "volume_usd": {"h24": "8000000"},
    }}]
}

COMPARABLES_FIXTURE = [
    {"id": "uniswap", "name": "Uniswap", "symbol": "uni",
     "current_price": 9.5, "price_change_percentage_24h": 1.2,
     "market_cap": 5700000000},
]


class TestFormatting(unittest.TestCase):
    def test_fmt_usd(self):
        self.assertEqual(fmt_usd(1500000000), "$1.50B")
        self.assertEqual(fmt_usd(2500000), "$2.50M")
        self.assertEqual(fmt_usd(1.19), "$1.19")
        self.assertEqual(fmt_usd(None), "n/a")

    def test_fmt_pct(self):
        self.assertEqual(fmt_pct(2.5), "+2.50%")
        self.assertEqual(fmt_pct(-4.0), "-4.00%")
        self.assertEqual(fmt_pct(None), "n/a")

    def test_chart_range(self):
        low, high, first, last = chart_range(CHART_FIXTURE)
        self.assertEqual((low, high, first, last), (1.10, 1.20, 1.20, 1.19))

    def test_chart_range_empty(self):
        self.assertEqual(chart_range({}), (None, None, None, None))


class TestClient(unittest.TestCase):
    def test_coin_uses_demo_key_header_when_set(self):
        session = FakeSession({"/coins/raydium": FakeResponse(200, COIN_FIXTURE)})
        client = CoinGeckoClient(api_key="demo-key", session=session)
        data = client.coin("raydium")
        self.assertEqual(data["id"], "raydium")
        self.assertEqual(session.calls[0][2]["x-cg-demo-api-key"], "demo-key")

    def test_keyless_sends_no_key_header(self):
        session = FakeSession({"/coins/raydium": FakeResponse(200, COIN_FIXTURE)})
        client = CoinGeckoClient(api_key="", session=session)
        client.coin("raydium")
        self.assertNotIn("x-cg-demo-api-key", session.calls[0][2])

    def test_rate_limit_retries_once_then_raises(self):
        session = FakeSession({"/coins/raydium": [
            FakeResponse(429, {}, {"Retry-After": "0"}),
            FakeResponse(429, {}, {"Retry-After": "0"}),
        ]})
        client = CoinGeckoClient(api_key="", session=session)
        with mock.patch("agent.client.time.sleep", return_value=None):
            with self.assertRaises(RateLimitedError):
                client.coin("raydium")
        self.assertEqual(len(session.calls), 2)

    def test_rate_limit_recovers_on_retry(self):
        session = FakeSession({"/coins/raydium": [
            FakeResponse(429, {}, {"Retry-After": "0"}),
            FakeResponse(200, COIN_FIXTURE),
        ]})
        client = CoinGeckoClient(api_key="", session=session)
        with mock.patch("agent.client.time.sleep", return_value=None):
            self.assertEqual(client.coin("raydium")["id"], "raydium")

    def test_solana_mint_from_coin(self):
        self.assertEqual(
            CoinGeckoClient.solana_mint_from_coin(COIN_FIXTURE),
            "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R")
        self.assertIsNone(CoinGeckoClient.solana_mint_from_coin({}))


class TestMemo(unittest.TestCase):
    def test_memo_contains_every_fetched_number(self):
        memo = build_memo("raydium", COIN_FIXTURE, CHART_FIXTURE,
                          ONCHAIN_TOKEN_FIXTURE, ONCHAIN_POOLS_FIXTURE,
                          COMPARABLES_FIXTURE, utcnow())
        self.assertIn("$1.19", memo)
        self.assertIn("+2.50%", memo)
        self.assertIn("$345.00M", memo)
        self.assertIn("RAY / SOL", memo)
        self.assertIn("Uniswap", memo)
        self.assertIn("Why it moved", memo)
        self.assertIn("Data provided by CoinGecko", memo)
        # Reversal read: 24h up, 7d down.
        self.assertIn("reversal", memo)

    def test_memo_adjusts_onchain_supply_by_decimals(self):
        # Live 2026-12-10: RAY on-chain total_supply arrived as
        # 554,997,243,044,997 base units (6 decimals) — the memo must show
        # 554,997,243, not the raw figure.
        attrs = dict(ONCHAIN_TOKEN_FIXTURE["data"]["attributes"])
        attrs["decimals"] = 6
        attrs["total_supply"] = "555000000000000"
        onchain = {"data": {"attributes": attrs}}
        memo = build_memo("raydium", COIN_FIXTURE, CHART_FIXTURE,
                          onchain, ONCHAIN_POOLS_FIXTURE,
                          COMPARABLES_FIXTURE, utcnow())
        self.assertIn("555,000,000", memo)
        self.assertNotIn("555,000,000,000,000", memo)

    def test_memo_marks_missing_data_unavailable(self):
        memo = build_memo("raydium", COIN_FIXTURE, {}, None, None, None,
                          utcnow())
        self.assertIn("not available", memo)
        self.assertIn("Holder concentration: not available", memo)
        # Never invents a holder figure.
        self.assertNotIn("top 10 holders", memo.lower())

    def test_memo_without_coin_record_uses_onchain_name(self):
        memo = build_memo("4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R", None,
                          {}, ONCHAIN_TOKEN_FIXTURE, None, None, utcnow())
        self.assertIn("Raydium", memo)


class TestCliEndToEndMocked(unittest.TestCase):
    def test_report_cli_with_mocked_client(self):
        from agent.__main__ import main
        mapping = {
            "/coins/raydium": FakeResponse(200, COIN_FIXTURE),
            "/coins/raydium/market_chart": FakeResponse(200, CHART_FIXTURE),
            "/onchain/networks/solana/tokens/4k3D": FakeResponse(
                200, ONCHAIN_TOKEN_FIXTURE),
            "/4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R/pools": FakeResponse(
                200, ONCHAIN_POOLS_FIXTURE),
            "/coins/categories/list": FakeResponse(200, [
                {"category_id": "decentralized-exchange",
                 "name": "Decentralized Exchange (DEX)"}]),
            "/coins/markets": FakeResponse(200, COMPARABLES_FIXTURE),
        }
        session = FakeSession(mapping)
        with mock.patch("agent.__main__.CoinGeckoClient") as mock_client_cls:
            mock_client_cls.return_value = CoinGeckoClient(
                api_key="", session=session)
            import io
            with mock.patch("sys.stdout", new=io.StringIO()) as out:
                code = main(["report", "--coin", "raydium",
                             "--no-save"])
        self.assertEqual(code, 0)
        self.assertIn("Due-diligence memo: Raydium", out.getvalue())
        # Chart range and comparables were actually exercised.
        # Fixture chart prices are 1.20, 1.10, 1.19 -> low $1.10, high $1.20.
        self.assertIn("$1.10 / $1.20", out.getvalue())
        self.assertIn("Uniswap", out.getvalue())


if __name__ == "__main__":
    unittest.main()
