#!/usr/bin/env python3
"""
Option chains with a fallback: Yahoo (yfinance) first, Nasdaq second.

Yahoo's options endpoint needs a session "crumb", and Yahoo answers the crumb
request with HTTP 429 from many cloud / datacenter networks. yfinance then
carries on without it and `Ticker.options` silently comes back empty — which
the options scripts used to read as "no listed options". Price history (the
chart endpoint) needs no crumb, so it keeps working; only chains break.

`ChainTicker(sym)` is a drop-in for `yf.Ticker(sym)`: every attribute
(history, calendar, ...) passes through to yfinance, but `.options` and
`.option_chain(expiry)` fall back to Nasdaq's public option-chain endpoint
(no key; bid/ask/last/volume/OI, no IV/greeks — the engine solves IV itself)
when Yahoo returns nothing. `.chain_source` says which one answered
("yahoo" / "nasdaq" / None when neither did).

Nasdaq limits: US-listed stocks and ETFs only; share-class tickers with a dot
(BRK.B) return no chain. It is an unofficial endpoint — if it starts refusing
too, the scripts report "no option chain (Yahoo + Nasdaq both empty)".

Usage (standalone check):
  option_chains.py SPY NVDA        # prints source, expiry count, first chain size
"""

import datetime as dt
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from types import SimpleNamespace

import pandas as pd

NASDAQ_URL = "https://api.nasdaq.com/api/quote/{sym}/option-chain"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
HORIZON_DAYS = 3 * 365          # how far out to pull expiries from Nasdaq (one request covers all)


# ───────────────────────── Nasdaq ─────────────────────────
def _num(x):
    """'1,234.50' → 1234.5; '--' / '' / None → 0.0 (yfinance reports a missing bid as 0)."""
    if x is None:
        return 0.0
    s = str(x).replace(",", "").strip()
    if s in ("", "--", "N/A"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _nasdaq_symbol(sym):
    return sym.replace("-", ".").upper()


def _nasdaq_fetch(sym, assetclass, timeout=30):
    today = dt.date.today()
    q = {"assetclass": assetclass, "limit": "10000", "money": "all", "type": "all",
         "fromdate": today.isoformat(), "todate": (today + dt.timedelta(days=HORIZON_DAYS)).isoformat()}
    url = NASDAQ_URL.format(sym=urllib.parse.quote(_nasdaq_symbol(sym), safe=".")) + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    return (((d or {}).get("data") or {}).get("table") or {}).get("rows") or []


def nasdaq_chains(sym):
    """{expiry 'YYYY-MM-DD': (calls_df, puts_df)} for every expiry Nasdaq lists, or {}."""
    rows = []
    for ac in ("stocks", "etf"):
        try:
            rows = _nasdaq_fetch(sym, ac)
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            rows = []
        if rows:
            break
    chains, expiry, calls, puts = {}, None, [], []

    def flush():
        if expiry and (calls or puts):
            chains[expiry] = (pd.DataFrame(calls), pd.DataFrame(puts))

    for r in rows:
        if r.get("expirygroup"):                       # header row: "January 15, 2027"
            flush()
            calls, puts = [], []
            try:
                expiry = dt.datetime.strptime(r["expirygroup"], "%B %d, %Y").date().isoformat()
            except ValueError:
                expiry = None
            continue
        if expiry is None or r.get("strike") in (None, "", "--"):
            continue
        K = _num(r["strike"])
        occ = (r.get("drillDownURL") or "").rsplit("/", 1)[-1].replace("--", "").upper()   # nvda270115c00190000
        for side, out in (("c", calls), ("p", puts)):
            oi, vol = _num(r.get(f"{side}_Openinterest")), _num(r.get(f"{side}_Volume"))
            out.append({
                "contractSymbol": occ if side == "c" else (occ[:-9] + "P" + occ[-8:] if len(occ) > 9 else occ),
                "strike": K, "lastPrice": _num(r.get(f"{side}_Last")), "bid": _num(r.get(f"{side}_Bid")),
                "ask": _num(r.get(f"{side}_Ask")), "change": _num(r.get(f"{side}_Change")),
                "volume": int(vol), "openInterest": int(oi), "impliedVolatility": 0.0,
            })
    flush()
    return chains


# ───────────────────────── drop-in ticker ─────────────────────────
class ChainTicker:
    """yf.Ticker with a Nasdaq fallback for .options / .option_chain()."""

    def __init__(self, symbol):
        import yfinance as yf
        self._t = yf.Ticker(symbol)
        self._symbol = symbol
        self._expiries = None
        self._nasdaq = None
        self.chain_source = None

    def __getattr__(self, name):                       # history, calendar, info, ... → yfinance
        return getattr(self._t, name)

    def _load_nasdaq(self):
        if self._nasdaq is None:
            self._nasdaq = nasdaq_chains(self._symbol)
        return self._nasdaq

    @property
    def options(self):
        if self._expiries is None:
            try:
                exps = tuple(self._t.options or ())
            except Exception:  # noqa: BLE001 — yfinance raises on crumb/rate-limit errors in some versions
                exps = ()
            if exps:
                self.chain_source = "yahoo"
            else:
                exps = tuple(sorted(self._load_nasdaq()))
                self.chain_source = "nasdaq" if exps else None
            self._expiries = exps
        return self._expiries

    def option_chain(self, expiry):
        if self.options and self.chain_source == "yahoo":
            try:
                ch = self._t.option_chain(expiry)
                if len(ch.calls) or len(ch.puts):
                    return ch
            except Exception:  # noqa: BLE001
                pass
        hit = self._load_nasdaq().get(expiry)
        if hit is None:
            raise ValueError(f"{self._symbol}: no option chain for {expiry} (Yahoo + Nasdaq)")
        calls, puts = hit
        return SimpleNamespace(calls=calls, puts=puts, underlying={})


def main(argv):
    for sym in argv or ["SPY"]:
        t = ChainTicker(sym)
        exps = t.options
        if not exps:
            print(f"{sym}: no option chain (Yahoo + Nasdaq both empty)")
            continue
        ch = t.option_chain(exps[0])
        print(f"{sym}: source={t.chain_source} expiries={len(exps)} first={exps[0]} "
              f"calls={len(ch.calls)} puts={len(ch.puts)}")


if __name__ == "__main__":
    main(sys.argv[1:])
