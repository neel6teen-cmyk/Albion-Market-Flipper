#!/usr/bin/env python3
"""
Albion Online flip finder - Asia (East) server.   v0.3

Pulls community-sourced prices from the Albion Online Data Project and ranks two kinds
of trade by profit after market tax and fees, then looks up how fast each candidate
actually sells at the destination.

    pip install requests
    python albion_flipper.py                      # cross-city + same-city flips, top 40
    python albion_flipper.py --mode same          # only same-city (buy order) flips
    python albion_flipper.py --mode cross         # only buy-here / sell-there flips
    python albion_flipper.py --match SWORD,BAG    # only items whose ID/name contains these
    python albion_flipper.py --sell instant       # cross-city: only count instant sells
    python albion_flipper.py --min-sold 3         # only flips selling >= 3 units/day
    python albion_flipper.py --csv flips.csv      # also save results

Cross-city flip (How = "list" or "instant")
    cost     = lowest sell order in the source city (you buy it instantly)
    revenue  = either
                 "list"    : you post a sell order at the destination's lowest sell price
                             (sales tax + order setup fee)
                 "instant" : you fill the destination's highest buy order (sales tax only)
    Black Market only has buy orders, so it is always "instant".

Same-city flip (How = "same")
    You stay in one city: post a buy order just above the current top buy order, then
    relist what you receive as a sell order just under the current lowest sell order.
    Both orders pay a setup fee and the sale pays tax, and you only profit if buyers
    and sellers both show up, so check Sold/d (--min-sold) before committing silver.
    The Black Market is skipped, it has no sell orders.

Sold/d column
    Average units sold per day at the destination over the last --volume-days days,
    from the Data Project's sales history. History only exists where players have
    scanned it, so "n/a" means no data, not "zero sales". The Black Market often has
    no history, so those rows show n/a and are kept even when --min-sold is set.

Data caveat: prices are only as fresh as the last player scan of that item in that
city. Use --max-age to throw out stale prices, and sanity-check in game before buying.
"""

import argparse
import csv
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests

# --------------------------------------------------------------------------- #
# Config - tweak these if the game's numbers change
# --------------------------------------------------------------------------- #
API_ROOT = "https://east.albion-online-data.com/api/v2/stats"          # Asia server
API_BASE = f"{API_ROOT}/prices"
HISTORY_BASE = f"{API_ROOT}/history"
ITEMS_URL = "https://raw.githubusercontent.com/ao-data/ao-bin-dumps/master/formatted/items.txt"
CACHE_FILE = Path.home() / ".albion_flipper" / "items.txt"
CACHE_MAX_AGE_DAYS = 7

SALES_TAX_PREMIUM = 0.04      # 4% with premium
SALES_TAX_NO_PREMIUM = 0.08   # 8% without
SETUP_FEE = 0.025             # order setup fee when you post a sell order (verify in game)
BUY_SETUP_FEE = 0.025         # setup fee when you post a buy order (verify in game)
UNDERCUT = 1                  # same-city flips: bid 1 silver above / ask 1 silver below

BLACK_MARKET = "Black Market"
DEFAULT_CITIES = [
    "Caerleon", "Bridgewatch", "Fort Sterling", "Lymhurst",
    "Martlock", "Thetford", BLACK_MARKET,
]

MAX_URL = 3800            # the API rejects URLs over 4096 characters; stay well under
REQUEST_DELAY = 0.5       # seconds between requests (API limit: 180/min, 300/5min)
USER_AGENT = "albion-flipper/0.3 (personal tool)"


# --------------------------------------------------------------------------- #
# Item list
# --------------------------------------------------------------------------- #
ITEM_LINE = re.compile(r"^\s*\d+\s*:\s*(\S+)\s*:\s*(.*?)\s*$")


def load_items(refresh=False):
    """Return {item_id: display_name}, downloading items.txt if needed."""
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    stale = (not CACHE_FILE.exists()
             or time.time() - CACHE_FILE.stat().st_mtime > CACHE_MAX_AGE_DAYS * 86400)
    if refresh or stale:
        print("Downloading item list...", file=sys.stderr)
        r = requests.get(ITEMS_URL, timeout=60, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        CACHE_FILE.write_text(r.text, encoding="utf-8")

    items = {}
    for line in CACHE_FILE.read_text(encoding="utf-8").splitlines():
        m = ITEM_LINE.match(line)
        if m:
            items[m.group(1)] = m.group(2)
    return items


def select_items(items, tiers, enchants, match):
    """Filter the item list by tier, enchantment and optional keywords."""
    wanted = []
    needles = [s.strip().lower() for s in match.split(",") if s.strip()] if match else []
    for item_id, name in items.items():
        m = re.match(r"^T(\d)_", item_id)
        if not m or int(m.group(1)) not in tiers:
            continue
        if "NONTRADABLE" in item_id or "QUESTITEM" in item_id:
            continue
        e = re.search(r"@(\d)$", item_id)
        if (int(e.group(1)) if e else 0) not in enchants:
            continue
        if needles and not any(n in item_id.lower() or n in name.lower() for n in needles):
            continue
        wanted.append(item_id)
    return wanted


# --------------------------------------------------------------------------- #
# API fetching
# --------------------------------------------------------------------------- #
def chunk_ids(ids, fixed_len):
    """Split item IDs so every request URL stays under MAX_URL characters."""
    chunks, cur, cur_len = [], [], fixed_len
    for item_id in ids:
        add = len(item_id) + 1                      # +1 for the comma
        if cur and cur_len + add > MAX_URL:
            chunks.append(cur)
            cur, cur_len = [], fixed_len
        cur.append(item_id)
        cur_len += add
    if cur:
        chunks.append(cur)
    return chunks


def _get_with_retry(session, url, label):
    """GET a JSON list, retrying on rate limits and server errors."""
    for attempt in range(4):
        try:
            r = session.get(url, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else []
        except (requests.RequestException, ValueError) as exc:
            wait = 2 ** attempt * 2
            print(f"\n  {label}: {exc} - retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
    print(f"\n  {label}: giving up, skipping those items", file=sys.stderr)
    return []


def _fetch_batches(base_url, item_ids, cities, qualities, extra=""):
    locs = quote(",".join(cities), safe=",")
    tail = f".json?locations={locs}&qualities={qualities}{extra}"
    chunks = chunk_ids(item_ids, len(base_url) + 1 + len(tail))
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    rows = []
    for n, chunk in enumerate(chunks, 1):
        url = f"{base_url}/{','.join(chunk)}{tail}"
        rows.extend(_get_with_retry(session, url, f"batch {n}"))
        print(f"\rFetched {n}/{len(chunks)} batches", end="", file=sys.stderr, flush=True)
        time.sleep(REQUEST_DELAY)
    print(file=sys.stderr)
    return rows


def fetch_prices(item_ids, cities, qualities):
    """Current prices for all item_ids. Returns a list of rows."""
    return _fetch_batches(API_BASE, item_ids, cities, qualities)


def fetch_history(item_ids, cities, qualities):
    """Daily sales history (units sold per day) for the given items and cities."""
    return _fetch_batches(HISTORY_BASE, item_ids, cities, qualities, extra="&time-scale=24")


# --------------------------------------------------------------------------- #
# Flip logic
# --------------------------------------------------------------------------- #
def parse_date(s):
    """API timestamps are UTC with no zone suffix. Missing data is year 0001."""
    if not s or s.startswith("0001"):
        return None
    try:
        return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def good_price(row, key, max_age_hours, now):
    """Return (price, age_hours) if the price exists and is fresh enough, else None."""
    price = row.get(key) or 0
    when = parse_date(row.get(f"{key}_date"))
    if price <= 0 or when is None:
        return None
    age = (now - when).total_seconds() / 3600
    if age > max_age_hours:
        return None
    return price, max(age, 0.0)


def find_flips(rows, names, sell_mode, premium, max_age, min_profit, min_roi, max_roi, now=None):
    now = now or datetime.now(timezone.utc)
    tax = SALES_TAX_PREMIUM if premium else SALES_TAX_NO_PREMIUM

    # index: (item, quality) -> city -> row
    book = {}
    for row in rows:
        book.setdefault((row["item_id"], row["quality"]), {})[row["city"]] = row

    flips = []
    for (item_id, quality), by_city in book.items():
        for src, src_row in by_city.items():
            if src == BLACK_MARKET:          # can't buy from the Black Market
                continue
            ask = good_price(src_row, "sell_price_min", max_age, now)
            if not ask:
                continue
            cost, ask_age = ask

            for dst, dst_row in by_city.items():
                if dst == src:
                    continue
                if dst == BLACK_MARKET or sell_mode == "instant":
                    bid = good_price(dst_row, "buy_price_max", max_age, now)
                    how, fee = "instant", tax
                else:
                    bid = good_price(dst_row, "sell_price_min", max_age, now)
                    how, fee = "list", tax + SETUP_FEE
                if not bid:
                    continue
                price, bid_age = bid

                profit = price * (1 - fee) - cost
                roi = profit / cost * 100
                if profit < min_profit or roi < min_roi or roi > max_roi:
                    continue
                flips.append({
                    "item": names.get(item_id, item_id),
                    "item_id": item_id,
                    "quality": quality,
                    "buy_city": src,
                    "buy_price": cost,
                    "sell_city": dst,
                    "sell_price": price,
                    "how": how,
                    "profit": round(profit),
                    "roi": round(roi, 1),
                    "age_h": round(max(ask_age, bid_age), 1),
                    "sold_per_day": None,
                })
    return flips


def find_same_city_flips(rows, names, premium, max_age, min_profit, min_roi, max_roi, now=None):
    """Buy-order flips inside one city: bid just above the top buy order, relist just
    under the lowest sell order. Uses prices already fetched, so no extra API calls."""
    now = now or datetime.now(timezone.utc)
    tax = SALES_TAX_PREMIUM if premium else SALES_TAX_NO_PREMIUM

    flips = []
    for row in rows:
        if row["city"] == BLACK_MARKET:      # no sell orders there
            continue
        bid = good_price(row, "buy_price_max", max_age, now)
        ask = good_price(row, "sell_price_min", max_age, now)
        if not bid or not ask:
            continue
        top_bid, bid_age = bid
        low_ask, ask_age = ask

        buy_at = top_bid + UNDERCUT
        sell_at = low_ask - UNDERCUT
        if sell_at <= buy_at:                # no room between the two orders
            continue

        cost = buy_at * (1 + BUY_SETUP_FEE)
        revenue = sell_at * (1 - tax - SETUP_FEE)
        profit = revenue - cost
        roi = profit / cost * 100
        if profit < min_profit or roi < min_roi or roi > max_roi:
            continue
        flips.append({
            "item": names.get(row["item_id"], row["item_id"]),
            "item_id": row["item_id"],
            "quality": row["quality"],
            "buy_city": row["city"],
            "buy_price": buy_at,
            "sell_city": row["city"],
            "sell_price": sell_at,
            "how": "same",
            "profit": round(profit),
            "roi": round(roi, 1),
            "age_h": round(max(bid_age, ask_age), 1),
            "sold_per_day": None,
        })
    return flips


# --------------------------------------------------------------------------- #
# Sales volume
# --------------------------------------------------------------------------- #
def daily_volume(history_rows, days, now):
    """Return {(item_id, quality, city): average units sold per day over `days` days}."""
    cutoff = now - timedelta(days=days)
    totals = {}
    for row in history_rows:
        city = row.get("location") or row.get("city")
        key = (row.get("item_id"), row.get("quality", 1), city)
        total = totals.get(key, 0)
        for point in row.get("data") or []:
            when = parse_date(point.get("timestamp"))
            if when and when >= cutoff:
                total += point.get("item_count", 0)
        totals[key] = total
    return {key: total / days for key, total in totals.items()}


def add_volume(flips, history_top, min_sold, days, qualities, now):
    """Look up sales history for the top candidates and (optionally) filter by it."""
    cand = flips[:history_top]
    ids = sorted({f["item_id"] for f in cand})
    cities = sorted({f["sell_city"] for f in cand})
    print(f"Checking sales history for {len(ids)} items...", file=sys.stderr)
    vol = daily_volume(fetch_history(ids, cities, qualities), days, now)

    for f in cand:
        v = vol.get((f["item_id"], f["quality"], f["sell_city"]))
        f["sold_per_day"] = None if v is None else round(v, 1)

    if min_sold > 0:
        cand = [f for f in cand
                if (f["sold_per_day"] is not None and f["sold_per_day"] >= min_sold)
                or (f["sold_per_day"] is None and f["sell_city"] == BLACK_MARKET)]
    return cand


def sort_value(flip, key):
    v = flip[key if key != "sold" else "sold_per_day"]
    return -1 if v is None else v


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def print_table(flips, top):
    if not flips:
        print("No flips found. Try --max-age 48, a lower --min-profit / --min-sold, "
              "or more cities.")
        return
    head = (f"{'Item':<34}{'ID':<24}{'Q':>2}  {'Buy in':<14}{'Buy':>10}  "
            f"{'Sell in':<14}{'Sell':>10} {'How':<7}{'Profit':>10}{'ROI%':>7}"
            f"{'Age h':>7}{'Sold/d':>8}")
    print(head)
    print("-" * len(head))
    for f in flips[:top]:
        sold = "n/a" if f["sold_per_day"] is None else f"{f['sold_per_day']:.1f}"
        print(f"{f['item'][:33]:<34}{f['item_id'][:23]:<24}{f['quality']:>2}  "
              f"{f['buy_city']:<14}{f['buy_price']:>10,}  {f['sell_city']:<14}{f['sell_price']:>10,} "
              f"{f['how']:<7}{f['profit']:>10,}{f['roi']:>7.1f}{f['age_h']:>7.1f}{sold:>8}")
    print(f"\nShowing {min(top, len(flips))} of {len(flips)} flips.")


def save_csv(flips, path):
    if not flips:
        return
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(flips[0].keys()))
        w.writeheader()
        w.writerows(flips)
    print(f"Saved {len(flips)} rows to {path}")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Albion Online flip finder (Asia server)")
    p.add_argument("--tiers", type=int, nargs="+", default=[4, 5, 6, 7, 8])
    p.add_argument("--enchants", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    p.add_argument("--match", help="comma-separated keywords matched against item ID or name")
    p.add_argument("--cities", nargs="+", default=DEFAULT_CITIES,
                   help='default: royal cities + Caerleon + "Black Market"')
    p.add_argument("--qualities", default="1", help="comma-separated, default 1 (normal)")
    p.add_argument("--mode", choices=["both", "cross", "same"], default="both",
                   help="cross = buy in one city, sell in another; same = buy order then "
                        "relist in one city; both = show both kinds (default: both)")
    p.add_argument("--sell", choices=["list", "instant"], default="list",
                   help="cross-city only: list = post a sell order, instant = fill buy "
                        "orders (default: list)")
    p.add_argument("--no-premium", action="store_true", help="use the 8%% non-premium tax")
    p.add_argument("--max-age", type=float, default=12, help="ignore prices older than N hours")
    p.add_argument("--min-profit", type=int, default=1000)
    p.add_argument("--min-roi", type=float, default=5)
    p.add_argument("--max-roi", type=float, default=300,
                   help="drop absurd ROI, usually a bad or stale scan")
    p.add_argument("--min-sold", type=float, default=0,
                   help="only keep flips selling at least this many units/day at the "
                        "destination (rows with no history are dropped, except Black Market)")
    p.add_argument("--volume-days", type=int, default=7,
                   help="days of sales history to average (default 7)")
    p.add_argument("--history-top", type=int, default=100,
                   help="look up sales history for the top N flips; 0 = skip (default 100)")
    p.add_argument("--sort", choices=["profit", "roi", "sold"], default="profit")
    p.add_argument("--top", type=int, default=40)
    p.add_argument("--max-items", type=int, default=0, help="cap items scanned (0 = no cap)")
    p.add_argument("--csv", help="save results to this CSV file")
    p.add_argument("--refresh-items", action="store_true", help="re-download the item list")
    return p.parse_args(argv)


def main(argv=None):
    a = parse_args(argv)
    if (a.min_sold > 0 or a.sort == "sold") and a.history_top <= 0:
        sys.exit("--min-sold and --sort sold need the sales history lookup; "
                 "use --history-top 100 (or any number above 0).")

    items = load_items(a.refresh_items)
    ids = select_items(items, set(a.tiers), set(a.enchants), a.match)
    if a.max_items:
        ids = ids[:a.max_items]
    if not ids:
        sys.exit("No items matched your filters.")
    print(f"Scanning {len(ids)} items across {len(a.cities)} locations (Asia server)...",
          file=sys.stderr)

    rows = fetch_prices(ids, a.cities, a.qualities)
    now = datetime.now(timezone.utc)
    flips = []
    if a.mode in ("cross", "both"):
        flips += find_flips(rows, items, a.sell, not a.no_premium, a.max_age,
                            a.min_profit, a.min_roi, a.max_roi, now)
    if a.mode in ("same", "both"):
        flips += find_same_city_flips(rows, items, not a.no_premium, a.max_age,
                                      a.min_profit, a.min_roi, a.max_roi, now)
    flips.sort(key=lambda f: sort_value(f, "profit" if a.sort == "sold" else a.sort),
               reverse=True)

    if flips and a.history_top > 0:
        flips = add_volume(flips, a.history_top, a.min_sold, a.volume_days, a.qualities, now)
        flips.sort(key=lambda f: sort_value(f, a.sort), reverse=True)

    print_table(flips, a.top)
    if a.csv:
        save_csv(flips, a.csv)


if __name__ == "__main__":
    main()
