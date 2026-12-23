# YRadar

![YRadar banner](assets/yradar-banner.svg)

**Inventory alerts and configuration evidence for Tesla's official Model Y and Model 3 listings.**

[**Try the interactive demo**](https://jiehou3.github.io/YRadar/) · [中文说明](README.zh-CN.md) · [Buyer's guide](docs/buyers-guide.md) · [Filters and evidence](docs/filters.md) · [Contributing](CONTRIBUTING.md)

YRadar watches Tesla's official used inventory, enriches each listing with page evidence and model-specific VIN heuristics, records changes, and alerts you after a completed scan. Model Y has deeper hardware analysis today; Model 3 is supported without reusing Model Y-specific 2023 thresholds.

Its private predecessor helped the author buy a car they wanted. This public package contains no purchase VIN, listing, price, location, browser profile, database, logs, or credentials.

## Explore without installing

Set a $32,000 budget with transport, select two vehicles and replay the example price drop. All 300 listings are synthetic. No sign-in or notification credentials are needed. Use the desktop app for real inventory and Telegram alerts.

To run locally with Python 3.10+ and Node 24, enter `web`, run `npm ci --ignore-scripts`, `npm run build`, then `npm run preview`. Open the printed URL under `/YRadar/`. Run `npx playwright install chromium --only-shell` and `npm test` for browser checks.

## Highlights

| | Capability |
|---|---|
| 🛰️ | **Configurable scans and durable alerts.** New listings, price drops, relists, and listings no longer observed go to Telegram or the console after a scan. Default interval: 15 minutes. |
| 🧾 | **Page evidence plus VIN analysis.** Evidence keeps its source; VIN heuristics add year and likely hardware, lights, wheels, and seats. Page evidence wins when sources disagree. |
| 🛡️ | **Block-aware recovery.** A 403 or Access Denied response triggers backoff and retry. An incomplete scan cannot make the entire inventory appear gone. This does not promise automatic repair for every future Tesla change. |
| 🚚 | **Transport fee with honest unknowns.** YRadar uses Tesla's direct fee when present or estimates from Tesla mileage bands. Show sticker plus fee or a combined estimate; unknown stays unknown. |
| 📍 | **Straight-line distance.** Bundled Southern California coordinates provide great-circle distance from your pin. `92092` is an example ZIP; this is not driving distance. |

![Scan Tesla used inventory, analyze each listing, then send change alerts. An incomplete scan preserves existing listings and retries.](assets/flow-overview.svg)

## Is a used listing priced below its peers?

The desktop watch compares sticker prices across the last 30 days of your saved search. Each other vehicle counts once, at its latest eligible observation. A relist does not create another vote. Peers match model, year, trim, drive and reported history within 10,000 miles. Unknown history stays separate. Search limits and budget caps can skew the sample. Some cars may have left inventory. Midyear hardware changes may be missing from trim labels.

With 10 peers, the app and Telegram alerts show the difference from the median. The analysis also computes interpolated quartiles and, at 30 peers, the share strictly cheaper. In the synthetic example, $31,200 is $1,600 (4.9%) below the $32,800 median of 18 peers. A $500 quote brings the budget total to $31,700. This statistic describes asking prices only. It cannot predict a sale price. Alerts use prior successful scans and still work when analysis is unavailable.

## Desktop app

![YRadar desktop showing search criteria, two fictional matches and Model Y hardware evidence](assets/desktop-preview.png)

After installing the dependencies below, run `python desktop.py` (Windows: double-click `desktop.bat`). The app opens with fictional listings. Choose a model, budget, mileage, interior and optional requirements, then click **Preview with sample cars**. Select a row to inspect transport, distance, wheels and the evidence behind HW4 and matrix headlights.

For live inventory, open **Location & alerts**, enter your US ZIP and state, and use **Open setup browser** to verify the Tesla page. Close that Chrome window, then click **Start live monitoring**. Alerts appear in the window. For phone alerts choose **Telegram + window** and enter your bot token and chat ID, or use credentials already in your local `.env`. Credentials typed into the window last for the session. Keep YRadar open while monitoring. **Stop monitoring** finishes the current scan.

The desktop uses one budget across models and trims. In transport-inclusive mode, listings with an unknown fee are provisional and can be hidden. Each distinct search keeps its own local history and pending alerts under `.yradar-local/`. Outside the example ZIP, enter both origin coordinates to enable distance-based estimates. Live scans need system Chrome. On Linux the desktop also needs Tkinter (often packaged as `python3-tk`).

**Scan coverage** appears above the table for each model. A partial response, budget cutoff or unknown total can still yield new matches. YRadar preserves the last observations for missing vehicles in those cases. Confirmed empty means Tesla explicitly returned zero for that search. A list with no matches can also mean your filters excluded all observed cars.

### New & Demo (experimental)

In **Criteria**, select **New & Demo (experimental)** and set a cash-price budget. Turn off the clean-history and transport-budget filters if selected. **Preview with sample cars** works offline. To watch for listings and price drops, enter your US ZIP in **Location & alerts** and click **Start live monitoring**. Alerts appear in the window and can also go to Telegram. Year and mileage filters apply to values Tesla supplies.

Chrome loads the official inventory page on each scan. This mode reads the first matching response for each selected model and retains the last observed listings. It reports zero inventory only when Tesla's response contains an empty list and an explicit zero count. A blocked page, timeout, or unrecognized response leaves the scan incomplete. Prices use the cash figure reported in the response, with additional fees left for Tesla's checkout.

On November 25, 2026, a manual check opened both US new-inventory pages and found no listings in the checked area. Automated parsing and alerts were exercised with synthetic records. The first live scan with actual listings is still pending.

### Reproduce the dashboard sample

Generate 90 days of fictional inventory for 300 vehicles with `python tools/build_demo.py --seed 42 --out dist/demo.json`. The first Model Y crosses a $32,000 budget after a $700 price drop. [Data contract](contracts/dashboard-v1.schema.json)

## Quick start

Requires Python 3.10+ and Google Chrome.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env`, then edit it. The example uses `92092`; provide coordinates for distance and fee estimates.

```bash
python monitor.py --demo    # offline synthetic output; no browser, network, secrets, or user DB
python monitor.py           # one live scan
python monitor.py --loop    # continuous scans
python monitor.py --review  # send the current review
```

Before the first live scan, run `python warmup_tesla.py`. In the visible system-Chrome window, confirm the used-inventory list loads, complete any challenge manually, then close that Chrome window so its cookies remain in YRadar's dedicated profile. Start the monitor afterward. YRadar connects Playwright to installed Google Chrome; it does not use Playwright's downloaded Chromium.

`start.bat` starts loop mode on Windows. On macOS/Linux use `bash start.sh` (or `chmod +x start.sh` once, then `./start.sh`).

```dotenv
TESLA_MODELS=my,m3
TESLA_ZIP=92092
TARGET_LAT=32.8458529
TARGET_LNG=-117.2575702
TESLA_INTERVAL_MINS=15
MAX_MILEAGE=75000
PRICE_DISPLAY_MODE=net_plus_fee
INCLUDE_TRANSPORT_IN_SORT=false
```

The current default tiers compare sticker price. They are independent alert routes, so YRadar is not limited to white-interior cars:

| Tier | Default rule | Sticker ceiling |
|---|---|---:|
| Watch | Long Range AWD + White Interior + observed Clean state | $38,000 |
| Focus | Long Range AWD + HW4 signal | $33,000 |
| HW4 | Other vehicle with an HW4 signal | $32,000 |
| Base | Other/non-HW4 candidates retained for comparison | $32,000 |

Treat these as implementation defaults, not recommendations; edit the environment values for your market and budget.

`PRICE_DISPLAY_MODE=total` combines sticker and known/estimated transport. It is not an out-the-door price: tax, registration, order fees, insurance, finance charges, and other costs remain outside its scope.

Choose alert groups with `ALERT_TIERS=favorite,focus,hw4,other`; use `favorite` alone for the white-interior watch profile. `BASE_MAX_PRICE=32000` controls the general comparison group. Outside California, set `TESLA_REGION` and your ZIP; provide both coordinates for distance estimates. Blank coordinates use the built-in example only for ZIP 92092.

## Evidence and VIN limits

Values carry a source and, where possible, `confirmed`, `likely`, or `unknown`. A VIN cannot prove every installed component.

- VIN position 10 code `S` means model year 2025. It does **not by itself confirm** HW4 or matrix headlights.
- For 2023 Austin-built Model Y below `PA160000`, the author's shopping observations suggest roughly 20% may still have matrix headlights. This is not a validated population statistic and is never a hard exclusion rule.
- Model Y 2023 serial thresholds must not be applied to Model 3.
- Photos, listing details, service information, and inspection should override a VIN heuristic.

See [Filters and evidence](docs/filters.md) for the decision table.

For the storage, partial-scan, evidence, and notification design, see [Architecture](docs/architecture.md).

[Alert reliability, replay results and batch timing](docs/reliability.md)

## How inventory history affects desktop performance

The desktop uses Tkinter to show current matches. SQLite keeps older listings and pending Telegram alerts across restarts. As history grows, the list still needs only the active cars, sorted by price. The benchmark runs that same SQL against synthetic history and lets you change how many cars are still active. A second experiment measures the cost of saving 100 VIN updates one transaction at a time. [Measurements, query plans and reproduction commands](docs/sqlite-benchmark.md)

[Optional AWS SAM lab](docs/cloud.md) · Replay duplicate and out-of-order synthetic events locally with a Lambda package, S3 conditional writes and a simulated receiving store.

[Reproduce the 90-day price backtest](docs/backtest.md) to compare error and coverage on synthetic or local history.

## Local history export

Open **Search history → Refresh history** in the desktop app to check the current criteria without contacting Tesla. The 30-day summary separates failed, incomplete and budget-limited scans. Vehicle counts and missing transport rates use complete scans only. A zero-dollar quote counts as known. Changes to the search can select a different local database.

After running the desktop app, use `python tools/export_day.py 2026-06-30` with the desired UTC date. It writes a JSONL partition under the current search's ignored `.yradar-local` directory. The command prints the row count, SHA-256 digest and history counts by model. Successful observations retain their coverage labels. The same search key produces stable pseudonyms across days. Keep the exports and `export.key` private.

The preliminary data check counts unique used vehicles from complete scans, 90 observation days, 1,000 vehicles and 200 first seen in the last 15 observation days. Passing counts alone does not validate a model. The app uses statistical comparisons only.

## Default watch profile

The editable starting profile is **Long Range AWD / White Interior / Clean**, model year 2023+, up to 75,000 miles. `Clean` means the Tesla query/report did not report accident or repaired status in fields YRadar observed. It is not proof of condition, title history, or absence of prior damage.

## Scope and responsible use

YRadar searches **Tesla official inventory** for Model Y and Model 3. Use a reasonable interval and comply with Tesla's applicable terms and access controls. Tesla may change its pages and endpoints at any time.

This unofficial personal-research tool is not affiliated with Tesla. Hardware labels, fee estimates, inventory state, and buyer notes can be wrong or stale. Verify the vehicle and purchase terms yourself.

Live Tesla verification was not performed while preparing this public package. Run `python monitor.py --demo` first, then warm up the browser and validate a live scan locally.

## Project map

```text
monitor.py          CLI, loop, recovery, and notification orchestration
fetchers/           Tesla official inventory and page evidence
vin_hw.py           model-specific VIN heuristics
vehicle_tiers.py    configurable watch profiles
geo.py              straight-line distance
notifier.py         console and Telegram delivery
docs/               bilingual buyer and filter guides
tests/              unittest suite
```

MIT licensed; see [LICENSE](LICENSE). Coordinate attribution: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Security reports: [SECURITY.md](SECURITY.md).
