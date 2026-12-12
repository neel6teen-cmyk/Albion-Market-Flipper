# Albion-Market-Flipper
A command-line market flip finder for **Albion Online (Asia server)**. It pulls community-sourced prices from the [Albion Online Data Project](https://www.albion-online-data.com/) and ranks trades by profit after market tax and fees# Albion Flipper

A command-line market flip finder for **Albion Online (Asia server)**. It pulls
community-sourced prices from the [Albion Online Data Project](https://www.albion-online-data.com/)
and ranks trades by profit after market tax and fees.

## Features
- **Cross-city flips:** buy in one city, sell in another (list or instant sell)
- **Black Market flips:** instant sells into buy orders
- **Same-city flips:** buy order, then relist, within one city
- **Freshness filter:** ignores stale prices (`--max-age`)
- **Sales volume:** average units sold per day at the destination (`--min-sold`)
- CSV export, tier/enchant/keyword filters, premium or non-premium tax

## Quick start
```
pip install requests
python albion_flipper.py --min-sold 3 --max-age 6 --csv flips.csv
```
Run `python albion_flipper.py -h` for all options.

## Notes
- Prices are only as fresh as the last player scan. Running the
  [Albion Data Client](https://www.albion-online-data.com/client) while you play
  keeps them up to date. Always verify a price in game before buying.
- Tax and setup-fee rates are constants at the top of the script. Check them
  against the game, as they may change.
- Not affiliated with Albion Online or Sandbox Interactive GmbH..
