# Fair to middling

A forecasting game on a real satellite photo of Britain. `site/` is the whole website; `scripts/update.mjs` is the daily job that feeds it.

## Put it live

1. Create a GitHub repository with these files on `main`.
2. Settings > Pages > Source: **GitHub Actions**.
3. Get a free Met Office key: register at https://datahub.metoffice.gov.uk and subscribe to **Site Specific > Global Spot** (free plan). Add it under Settings > Secrets and variables > Actions as `METOFFICE_API_KEY`. Without it everything works except the Met Office's own score.
4. Actions > *Daily picture and publish* > Run workflow.

## What it asks for each day

| From | What | Requests |
| --- | --- | --- |
| EUMETSAT EUMETView | One midday Meteosat-12 picture | 1 (2 on the first day) |
| Met Office DataHub | Tomorrow's midday forecast, 8 cities | 8 |
| CelesTrak | Sentinel-2 orbits | 1 |

Visitors only read the copies in `site/`, so traffic never reaches those services and the key is never public.

## Rules worth knowing

- Cloud is the share of bright pixels within about 15 km of a city. Under 25% is clear, over 75% is cloudy. The brightness limits are `THRESH` in `scripts/lib.mjs`. They were set by eye on winter pictures: check them again in summer. Snow counts as cloud.
- The Met Office's weather codes are turned into the same three magnets by `codeToMagnet`.
- Forecasts close at 12:00 UTC on the day being forecast. The Met Office is marked on what it said the day before.
- Scores live in each player's browser. There are no accounts and no tracking.
- The last 30 days are kept, plus the three November days (`keep: true`) that shipped with it.

## Credits it must keep

"Contains modified EUMETSAT Meteosat data" and the year; "Powered by Met Office data" once the key is in use; NASA GIBS for the November photos; CelesTrak; Natural Earth. Fonts: Bowlby One, Instrument Sans and VT323, all SIL Open Font License. The magnets are original drawings.
