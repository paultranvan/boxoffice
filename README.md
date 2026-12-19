# Box Office

Tracks a film's worldwide box office on [Box Office Mojo](https://www.boxofficemojo.com/)
and draws it against the thresholds of a bet. One folder per film on the web
server, one codebase for all of them. No dependencies: Python's standard
library for the scraper, plain HTML and SVG for the page (in French).

Example films: `films/odyssey.json` (*The Odyssey*, two named predictions)
and `films/dune3.json` (*Dune: Part Three*, one threshold splitting two zones).

## Add a film

1. Find the film's IMDb id on Mojo (`https://www.boxofficemojo.com/title/tt…/`).
2. Copy a file of `films/` and fill it in:

   | Key | Meaning |
   |---|---|
   | `title`, `subtitle`, `page_title` | page title, subtitle, browser tab title |
   | `emoji` | tab icon |
   | `ornament` | `meander`, `dunes`, or absent |
   | `accent` | optional: colour of the curve (ink by default) |
   | `mojo_title` | the film's `tt…` id |
   | `mojo_release` | optional: the `rl…` release id; otherwise found on the title page as soon as Mojo publishes it |
   | `release_date` | release date (`YYYY-MM-DD`): the curve starts from zero on that day |
   | `thresholds` | the bet's thresholds: `{ "value": 850000000, "label": "Threshold" }` |
   | `zones` | optional: one name per band, from the bottom up (one more than thresholds) |
   | `y_max` | optional: top of the vertical axis |

   Named predictions (*The Odyssey*): each threshold is a labelled line.
   Zones (*Dune*): `"zones": ["Alice", "Bob"]` with a single threshold colours
   the area below for Alice and above for Bob.

   Configs you do not want to publish can live in `private/`, which git ignores.

3. Deploy:

   ```sh
   ./deploy.sh films/<film>.json user@server:/var/www/html/<film>boxoffice
   ```

   This copies the page, the script and the config, then fetches the data
   once. `data.json`, which keeps the history of snapshots, is never
   overwritten.

4. Refresh every morning with a cron entry on the server, for example
   `/etc/cron.d/<film>boxoffice`:

   ```
   0 6 * * * root cd /var/www/html/<film>boxoffice && /usr/bin/python3 update.py >> /var/log/<film>boxoffice-update.log 2>&1
   ```

## Try it locally

```sh
cp films/dune3.json config.json && python3 update.py && xdg-open index.html
```

## How it works

- Mojo publishes a daily history for the domestic market only; worldwide is
  a single current figure. The past curve is therefore **estimated** from the
  domestic cumulative, anchored on the real worldwide snapshots taken each
  morning.
- Before release, the page shows the release date (`pending` state).
- Mojo serves two variants of the release page (bare `<tr>` or
  `<tr data-mojo-link=…>`): the daily table is read in both.
- `data.js` is loaded with a cache-busting query string, since a plain web
  server sends no cache headers for it.
