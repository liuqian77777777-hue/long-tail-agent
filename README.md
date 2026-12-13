# Solana Token Due-Diligence Agent

An entry for the Superteam Earn **Long Tail** hackathon (CoinGecko API
Hackathon on Solana), **AI Agents** track.

The agent is read-only: give it a Solana token and it fetches public
market and on-chain data from CoinGecko and writes a sourced
due-diligence memo — snapshot, liquidity and pools, holder
concentration / token security (with honest "not available" where the
public endpoints return nothing), comparable tokens, and a
plain-language "Why it moved" read. Every number in the memo is traced
to a fetched API value. It does not trade, hold a wallet, use a private
key, or move funds.

Data provided by CoinGecko.

## Screenshots

![Project layout](assets/demo-1-project-layout.jpg)

![Comparable tokens and "Why it moved" section of a generated memo](assets/demo-2-comparables-why-it-moved.jpg)

![How the CoinGecko API is used](assets/demo-3-coingecko-api-usage.jpg)

## Quick start

```bash
pip install -r requirements.txt

# Keyless (public rate limit) — works as-is:
python -m agent report --coin raydium

# Other demo coins:
python -m agent report --coin bonk
python -m agent report --coin solana

# Look a token up by its Solana mint address:
python -m agent report --address 4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R
```

Each run prints the memo to stdout and saves it to
`reports/<coin>-<YYYY-MM-DD>.md`. Use `--no-save` to print only.

## Setup with an API key (optional, higher limit)

The hackathon grants a free CoinGecko Analyst plan via its access form
(see the hackathon page). If you have a Demo plan key:

```bash
cp .env.example .env
# edit .env and set COINGECKO_API_KEY=<your key>
export COINGECKO_API_KEY=<your key>
python -m agent report --coin raydium
```

The key is sent only as the `x-cg-demo-api-key` header to
`api.coingecko.com`. Never commit `.env` or any real key; `.env` is in
`.gitignore` and `.env.example` contains only the variable name.

## Setup with a Pro / Analyst API key

The free Analyst key from the Long Tail hackathon access form is a Pro
plan key: it is rejected on the public root (HTTP 400, error 10010)
and must be sent to the Pro root with the Pro header instead. In
`.env`, add alongside the key:

```bash
COINGECKO_API_BASE_URL=https://pro-api.coingecko.com/api/v3
COINGECKO_API_KEY_HEADER=x-cg-pro-api-key
```

Verified live 2026-12-10: with these two lines the Onchain API
endpoints (`/onchain/...`) return real token and pool data for a
Solana mint; without a key they return HTTP 401, and with the key on
the public root they return HTTP 400 / error 10010.

## How CoinGecko API is used

Base URL: `https://api.coingecko.com/api/v3`. All data in the memo comes
from these endpoints, and the memo names its source for each section:

| Endpoint | Used for |
|---|---|
| `GET /simple/price` | Current price (cross-check) |
| `GET /coins/{id}` | Snapshot: price, 24h/7d change, market cap, 24h volume, circulating/total supply, 24h range, categories, Solana mint address (`platforms.solana`) |
| `GET /coins/{id}/market_chart?days=7` | 7-day price range and the chart-based move context |
| `GET /onchain/networks/solana/tokens/{address}` | On-chain token record: price, market cap, FDV, supply, 24h volume |
| `GET /onchain/networks/solana/tokens/{address}/pools` | Top Solana pools: DEX, price, liquidity (reserve in USD), 24h volume |
| `GET /coins/markets?category=…` | Comparable tokens in the same category, by market cap |

Rate limits are handled gracefully: on HTTP 429 the client waits the
server's `Retry-After` delay, retries once, and if still limited exits
with a clear error instead of inventing data. If a non-critical
endpoint (pools, comparables) fails, that section is marked
"not available" and the rest of the memo is still produced.

Keyless behaviour, verified live 2026-12-08: the market endpoints
(`/coins`, `/market_chart`, `/coins/markets`, `/coins/categories/list`)
work without a key. The Onchain API endpoints (`/onchain/...`)
return HTTP 401 without a key — with no key the memo's liquidity,
pools and on-chain sections are honestly marked "not available".
With a Demo/Analyst key (the free one from the hackathon access form)
those sections populate. The sample report in `reports/` was
generated keyless and shows exactly this.

Attribution: every memo carries "Data provided by CoinGecko", and any
place API data is displayed is attributed to CoinGecko, per the
CoinGecko attribution guide.

## How Solana is used

- The agent is Solana-first: every token is resolved to its Solana
  mint address (from the coin record's `platforms.solana`, or directly
  from `--address`).
- Liquidity and pools come from CoinGecko's Onchain API for the
  `solana` network — real DEX pools, reserves and volumes, not
  off-chain estimates.
- The memo reports the token's on-chain record (price, market cap,
  FDV, supply, volume) alongside its market record, so a reader can
  see both views of the same token.
- The agent deliberately does **not** sign transactions, connect a
  wallet, or move funds. Solana is used here as data (on-chain
  markets), not as a settlement rail, which keeps the entry free to
  run and free of private-key risk.

## Tests (offline, mocked API)

```bash
python -m unittest discover -s tests -v
```

No network is used: a fake session answers from fixtures, covering
formatting, the Demo-key header, keyless requests, the 429 retry
(recover and give-up paths), memo content, "not available" handling,
and a mocked end-to-end CLI run.

## Project layout

```
agent/
  __init__.py    package marker
  __main__.py    CLI: python -m agent report --coin raydium
  client.py      CoinGecko REST client (key, 429 retry, on-chain)
  report.py      memo builder (sourced, never invents numbers)
tests/
  test_agent.py  offline tests with mocked API responses
reports/
  raydium-2026-12-08.md   sample report from a live keyless run
demo-script.md   3-minute demo video outline (no video recorded here)
requirements.txt requests only
.env.example     COINGECKO_API_KEY= (no real key)
```

## Submission checklist (for the person submitting)

- [ ] CoinGecko Analyst API access form submitted before
      2026-12-12 23:59 UTC (2026-12-13 07:59 CST) — form link on the
      hackathon page.
- [ ] Public GitHub repo with this code, a README (this file), and no
      secrets committed.
- [ ] 3-minute demo video (see `demo-script.md`) on YouTube, Loom or X.
- [ ] Submit via the AI Agents listing page on Superteam Earn before
      2026-12-15 23:59 UTC (2026-12-16 07:59 CST). Results 2026-12-22.

## Disclaimer

This memo is not investment advice. It describes public price and
volume data only and does not prove why buyers or sellers acted.
