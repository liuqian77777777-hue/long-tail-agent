# Demo video script — 3 minutes (outline, no video recorded)

Target: a single take, screen recording + voiceover, max 3:00.
Total: ~2:50.

## 0:00–0:20 — The problem
- "Solana moves fast. A token pumps 20% and every thread has a theory —
  but almost none of them show the numbers."
- Show the memo question: what actually happened, with sources?

## 0:20–0:50 — What the agent is
- "This is a read-only due-diligence agent. You give it a token, it
  pulls CoinGecko market data and Solana on-chain pools, and writes a
  sourced memo. It never trades, never holds a wallet, never touches
  a private key."
- Show the repo layout briefly (agent/, tests/, README).

## 0:50–1:40 — Live run
- Run in terminal (Analyst key loaded from `.env` — key never shown on screen):
  `python -m agent report --coin raydium`
- Narrate as it prints: snapshot (price, 24h/7d change, market cap,
  volume), then the top Solana pools with liquidity (this section only
  populates with the key — the keyless run showed it as "not
  available"), then comparables.
- Point at the "not available" lines: "Where CoinGecko doesn't return
  holder data, the memo says so — it never invents a number."

## 1:40–2:20 — The "Why it moved" section
- Scroll to section 5. Explain the read in plain language: direction
  vs the 7-day trend, where price sits in its 7-day range, volume as
  a share of market cap.
- Stress the limit: "This describes price and volume. It doesn't claim
  a cause the data can't support."

## 2:20–2:50 — How CoinGecko and Solana are used, close
- "CoinGecko is the core: market data, 7-day chart, on-chain token
  and pools, comparables — every figure is traced to an endpoint,
  attributed to CoinGecko."
- "Solana is the data layer: mint address, DEX pools, reserves."
- Close on the saved file: `reports/raydium-<date>.md` from the keyed
  run (replaces the 2026-12-08 keyless sample), and the offline test
  suite (`python -m unittest discover -s tests -v`).

## Shots checklist
- [ ] Terminal run, full output visible
- [ ] Saved memo open in an editor, sections 1–5 visible
- [ ] README "How CoinGecko API is used" / "How Solana is used"
- [ ] Test suite passing (one screen)
