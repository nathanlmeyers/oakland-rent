# oakland/rent

Per-unit asking rents for apartment buildings in Downtown, Uptown, KONO, Old Oakland, Chinatown,
the west side of Lake Merritt, and Jack London, plus West Oakland and the MacArthur area (29th St
to just past 40th St) — snapshotted **once a week** and published as a static dashboard. Think [transparentrent.com](https://www.transparentrent.com/) for Oakland, at a
weekly cadence.

![Homepage: median asking rent and a map of listed buildings for the selected area and apartment size](docs/screenshots/home.png)

![Map: every tracked building, labelled red where rents are falling](docs/screenshots/map.png)

What it shows: median asking rent over time (by size, for the downtown core, everything tracked,
or any one neighborhood), a map of every tracked building labelled red where rents are falling, 30-day counts of price cuts / increases /
rentals, a dated feed of every price change with "lowest price yet" flags, medians by
neighborhood, and a page per building and per unit with full price history.

## How it works

1. **Discover** — `scraper/zillow.py` runs a Zillow rentals search over each search box in
   `scraper/geo.py` (downtown core, West Oakland, MacArthur) and collects building pages plus single listings. Zillow blocks plain
   requests, so pages are fetched through [Firecrawl](https://firecrawl.dev) (`scraper/firecrawl.py`).
2. **Snapshot** — each building page embeds the landlord's unit feed (unit number, asking rent,
   base rent, sqft, beds, availability, specials). `scraper/snapshot.py` writes one row per unit to
   `data/snapshots/YYYY-MM-DD.jsonl` and keeps the building registry in `data/buildings.json`.
   Anything outside the neighborhood boxes in `geo.py` is dropped.
3. **Diff + build** — `scraper/events.py` compares consecutive snapshots per unit (cut, increase,
   new, rented, unlisted, relisted) and `scraper/build.py` writes everything the site needs to
   `site/data/db.json`.
4. **Publish** — `.github/workflows/weekly.yml` runs Monday mornings, commits the new snapshot, and
   deploys `site/` to GitHub Pages. The site is plain HTML/JS with no build step.

## Running locally

```bash
pip install -r requirements.txt
firecrawl env            # or: echo FIRECRAWL_API_KEY=... > .env
python -m scraper all    # scrape (~170 Firecrawl credits) + build
python -m scraper build  # rebuild db.json from existing snapshots only
python -m pytest -q
cd site && python -m http.server 8000   # open http://localhost:8000
```

`python -m scraper scrape --cache` reuses fetched pages from `.cache/` so you can iterate on the
parser without spending credits.

## Setup on GitHub

- Add the repo secret `FIRECRAWL_API_KEY` (`gh secret set FIRECRAWL_API_KEY`).
- Settings → Pages → Source: **GitHub Actions**.
- Trigger the first run with `gh workflow run weekly.yml`.

## Notes

- A recent run requested 9 search pages and 159 building pages. Retries may cost extra.
- A failed fetch is retried. If a building listed in the previous snapshot or an earlier run
  that day cannot be fetched or parsed, the scraper stops before writing any data.
- The builder reconciles feed IDs using building, unit number, beds, baths and square footage.
  It counts duplicate offers once and logs conflicting attributes. A changed number, bedroom
  count or bathroom count starts a separate history. A square-footage correction alone keeps
  the history for a numbered unit. The original snapshots remain available for auditing.
- Initial observations stay in unit histories and are excluded from the change feed. Weekly
  building comparisons require a snapshot exactly seven days earlier.
- The headline median covers the seven core neighborhoods only (`CORE_NEIGHBORHOODS` in `geo.py`).
  West Oakland and MacArthur were added on 2026-12-14 and show up in the neighborhood medians,
  filters, change feed and building list; their first snapshot is a baseline, not "new listings".
- `data/archive/` holds sparse price points from Internet Archive captures: a Zillow search page
  (2026-11-04), Trulia search pages (2026-10-17, 10-27, 11-09, 11-11, 11-18, 11-19; Trulia shows
  the same Zillow listings) and one building's RentCafe page (2026-11-24). They appear in each
  building's "Lowest asking by size" chart and table and never enter the measured medians or the
  change feed. A Trulia card gives one price for a range of sizes; it is filed under the smallest
  size, and skipped for buildings whose cheapest apartment has not always been their smallest.
- An archived date with at least 10 matched buildings also gets an estimated median on the trend
  chart (`series_est` in `db.json`, `estimates()` in `build.py`), drawn as a hollow point. The nearest
  snapshot's median is scaled by how far those buildings' lowest rents moved, once from the snapshot
  before and once from the one after; the point is the mean and its bar spans the two.
  An archive file with `"median_estimate": false` is left out. The Trulia files are: predicting the
  2026-12-10 median from 2026-10-15 with only their buildings and sizes gave no change, against a
  real fall of $206, so they cannot carry the median.
- "Rented" means a unit disappeared from the feed between snapshots. It may also have been pulled.
- "Unlisted" means a building with at least two listed units dropped to none while its Zillow page was still
  advertising floor plans, so the landlord stopped publishing units and nothing is known about whether they
  rented. The dates are kept as `unlisted_dates` in `data/buildings.json`, recorded from 2026-12-21 on; these
  units are not counted as rented.
- `feed` in `data/buildings.json` is the leasing platform Zillow names as the source of a building's
  listing (`RentCafe`, `PropertySolutions` for Entrata, `Appfolio`, `Postlets` for Zillow's own tool),
  recorded from 2026-12-28 on. The site does not use it; it is there to size up reading landlords' own pages.
- Prices are the advertised asking rent including required monthly fees where Zillow reports
  them; the base rent is kept alongside.
