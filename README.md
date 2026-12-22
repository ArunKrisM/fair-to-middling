# Fair to middling

The clouds over Britain on one slider: the last 24 hours as real satellite photos, then 48 hours of the Met Office forecast drawn as it would look from above. Zoom in, tap anywhere for its forecast, or see it from space.

- `site/index.html` is the sky. `scripts/sky.py` builds its pictures every hour into `site/sky/`, which is published but never committed: each run copies what it can from the live site and only fetches what is new.
- `site/guess.html` is the guessing game. `scripts/update.mjs` feeds it once a day.

## Where the sky comes from

| From | What | How often |
| --- | --- | --- |
| EUMETSAT EUMETView | One Meteosat-12 picture | Hourly |
| Met Office UK 2 km model, open data on AWS, no key | Cloud, rain and temperature, 48 hours | When there is a new long run |
| NASA GIBS | Clear map and city lights | Once |
| Microsoft Planetary Computer | Sentinel-2 close-ups | Fetched by the visitor's browser when they press the button |

The Met Office's open data reaches AWS a few hours after each run. It is Crown copyright, so keep the credit line.

## Put it live

1. Create a GitHub repository with these files on `main`.
2. Settings > Pages > Source: **GitHub Actions**.
3. Get a free Met Office key: register at https://datahub.metoffice.gov.uk and subscribe to **Site Specific > Global Spot** (free plan). Add it under Settings > Secrets and variables > Actions as `METOFFICE_API_KEY`. Without it everything works except the Met Office's own score.
4. Actions > *Daily picture and publish* > Run workflow.

## What the game asks for each day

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
