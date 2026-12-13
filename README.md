# Albion Flipper

A command-line market flip finder for **Albion Online (Asia server)**. It pulls
community-sourced prices from the [Albion Online Data Project](https://www.albion-online-data.com/)
and ranks trades by profit after market tax and fees.

## Features

- **Cross-city flips:** buy in one city, sell in another (list or instant sell)
- **Black Market flips:** instant sells into buy orders
- **Same-city flips:** buy order, then relist, within one city
- **Freshness filter:** ignores stale prices (`--max-age`)
- **Sales volume:** average units sold per day at the destination (`--min-sold`)
- **Premium and non-premium tax:** 4% sales tax with Albion Premium, 8% without (`--no-premium`)
- CSV export, tier/enchant/keyword filters

## Quick start

```
pip install -r requirements.txt
python albion_flipper.py --min-sold 3 --max-age 6 --csv flips.csv
```

Run `python albion_flipper.py -h` for all options. On Windows, use `py` instead of `python`.
If your file name contains spaces or brackets, put it in quotes: `py "albion_flipper (2).py"`.

## Which commands should I use?

Sales tax depends on your account, and the script assumes premium unless you tell it otherwise.

- **I have Albion Premium:** use [Commands with Premium](#commands-with-premium) (4% sales tax).
- **I don't have Albion Premium:** use [Commands without Premium](#commands-without-premium) (8% sales tax).

The two sets are identical except that the non-premium set adds `--no-premium`. Using the wrong set makes every
profit figure off by about 4% of the sell price, and flips near your `--min-profit` or `--min-roi` filters can
appear or disappear.

The order setup fee (2.5% for a sell order and 2.5% for a buy order) is the same either way in the script. The rates
are constants at the top of `albion_flipper.py`. When you create an order in game, the window shows the tax and fee it
will charge, so compare them with the script's numbers.

## Commands with Premium

Sales tax: **4%**.

**Quick test** to check it works:
```
py albion_flipper.py --match bag,cape --max-items 200
```

**Wide scan**: cross-city, Black Market, Caerleon and same-city flips, with sales volume for the whole list:
```
py albion_flipper.py --max-age 48 --history-top 1000 --top 500 --csv flips.csv
```

**Black Market instant flips**: buy in a city, sell instantly into a Black Market buy order:
```
py albion_flipper.py --mode cross --sell instant --max-age 24 --min-profit 5000 --history-top 0 --top 500 --csv bm.csv
```
Filter `sell_city` to Black Market in the CSV, or add `| findstr /C:"Black Market"` to the end of the command on Windows.

**Flips that actually sell**, using sales volume:
```
py albion_flipper.py --min-sold 3 --max-age 12 --history-top 1000 --csv flips.csv
```

**Same-city flips only** (buy order, then relist):
```
py albion_flipper.py --mode same --min-sold 3 --max-age 12 --csv same.csv
```

**Buy elsewhere, post a sell order in another city**:
```
py albion_flipper.py --mode cross --sell list --min-sold 3 --max-age 12 --csv cross.csv
```

**Instant sells into any city's buy orders**:
```
py albion_flipper.py --mode cross --sell instant --max-age 12 --history-top 0 --csv instant.csv
```

**Selling in Caerleon**: use the wide scan or the cross-city command above, then open the CSV and filter `sell_city` to Caerleon. The `buy_city` column says where to buy.

**Verify one flip** after checking it in game (only shows prices from the last hour):
```
py albion_flipper.py --match clarent --max-age 1
```

**Only the freshest data**, right after a browsing session:
```
py albion_flipper.py --max-age 2 --min-sold 2
```

## Commands without Premium

Sales tax: **8%**. Every command below has `--no-premium` added.

**Quick test** to check it works:
```
py albion_flipper.py --no-premium --match bag,cape --max-items 200
```

**Wide scan**: cross-city, Black Market, Caerleon and same-city flips, with sales volume for the whole list:
```
py albion_flipper.py --no-premium --max-age 48 --history-top 1000 --top 500 --csv flips.csv
```

**Black Market instant flips**: buy in a city, sell instantly into a Black Market buy order:
```
py albion_flipper.py --no-premium --mode cross --sell instant --max-age 24 --min-profit 5000 --history-top 0 --top 500 --csv bm.csv
```
Filter `sell_city` to Black Market in the CSV, or add `| findstr /C:"Black Market"` to the end of the command on Windows.

**Flips that actually sell**, using sales volume:
```
py albion_flipper.py --no-premium --min-sold 3 --max-age 12 --history-top 1000 --csv flips.csv
```

**Same-city flips only** (buy order, then relist):
```
py albion_flipper.py --no-premium --mode same --min-sold 3 --max-age 12 --csv same.csv
```

**Buy elsewhere, post a sell order in another city**:
```
py albion_flipper.py --no-premium --mode cross --sell list --min-sold 3 --max-age 12 --csv cross.csv
```

**Instant sells into any city's buy orders**:
```
py albion_flipper.py --no-premium --mode cross --sell instant --max-age 12 --history-top 0 --csv instant.csv
```

**Selling in Caerleon**: use the wide scan or the cross-city command above, then open the CSV and filter `sell_city` to Caerleon. The `buy_city` column says where to buy.

**Verify one flip** after checking it in game (only shows prices from the last hour):
```
py albion_flipper.py --no-premium --match clarent --max-age 1
```

**Only the freshest data**, right after a browsing session:
```
py albion_flipper.py --no-premium --max-age 2 --min-sold 2
```

## Options

| Option | What it does |
|---|---|
| `--match bag,sword` | Only items whose name or ID contains these words |
| `--tiers 6 7 8` | Only these tiers (default 4-8) |
| `--enchants 0 1` | Only these enchant levels (default 0-4) |
| `--qualities 2` | Another quality: 1 Normal, 2 Good, 3 Outstanding, 4 Excellent, 5 Masterpiece |
| `--cities Caerleon Martlock` | Only these cities. Use quotes for `"Fort Sterling"` and `"Black Market"` |
| `--mode cross / same / both` | Which kind of flip to show (default both) |
| `--sell list / instant` | Cross-city only: post a sell order, or sell instantly (default list) |
| `--max-age 12` | Ignore prices older than this many hours (default 12) |
| `--min-profit 5000` | Only flips with at least this profit (default 1,000) |
| `--min-roi 10` / `--max-roi 100` | Keep ROI within this range. A lower max drops suspiciously good flips (default 5 to 300) |
| `--min-sold 3` | At least this many units a day sold at the destination |
| `--sort roi` / `--sort sold` | Sort by ROI or sales volume instead of profit |
| `--top 100` | Rows shown in the window (default 40) |
| `--csv file.csv` | Save results to a file |
| `--no-premium` | Use the 8% sales tax if you don't have Albion Premium (default assumes premium, 4%) |
| `--history-top 1000` | How many top flips get a sales-volume lookup (default 100, `0` skips it) |
| `--volume-days 14` | Average sales over more days (default 7) |
| `--refresh-items` | Redownload the item list after a game update |

## How flips are priced

Sales tax is 4% with premium, 8% with `--no-premium`. Posting a sell order also costs a 2.5% setup fee, and posting a buy order costs 2.5%.

- **Cross-city, `list`:** buy at the lowest sell order in the source city, post a sell order at the destination's lowest sell price (sales tax plus setup fee).
- **Cross-city, `instant`:** buy at the lowest sell order, sell into the destination's highest buy order (sales tax only). The Black Market only has buy orders, so it is always instant.
- **Same-city (`same`):** post a buy order just above the top buy order, then relist just under the lowest sell order (two setup fees plus sales tax).

## Rules to remember

- `--min-sold` and `--sort sold` don't work with `--history-top 0`.
- `--min-sold` only filters among the top N flips set by `--history-top`, so raise that number for wide results.
- Black Market rows show `n/a` for Sold/d, and `--min-sold` keeps them anyway.
- `n/a` means no history data, not zero sales.
- No results? Loosen `--max-age` to 48, or lower `--min-profit` or `--min-sold`.

## Notes

- Prices are only as fresh as the last player scan. Running the
  [Albion Data Client](https://www.albion-online-data.com/client) while you play
  keeps them up to date. Always verify a price in game before buying.
- Tax and setup-fee rates are constants at the top of the script. Check them
  against the game, as they may change.
- Not affiliated with Albion Online or Sandbox Interactive GmbH.
