#!/usr/bin/env python3
"""Refresh data.json / data.js from Box Office Mojo for the film in config.json.

Usage: python3 update.py [config.json]
Standard library only. On failure (network, unexpected page structure) the
script exits with an error and leaves the files untouched.

Before release Mojo has no release page yet: unless config.json gives
`mojo_release`, the script finds it on the title page as soon as it appears,
and until then writes a "pending" state.
"""
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

MOJO = "https://www.boxofficemojo.com"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
ROOT = Path(__file__).resolve().parent
DATA_JSON = ROOT / "data.json"
DATA_JS = ROOT / "data.js"
CONFIG = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "config.json"


def fail(msg):
    sys.exit(f"ERREUR : {msg}\nLes fichiers data.json / data.js n'ont pas été modifiés.")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except OSError as e:
        fail(f"impossible de télécharger {url} ({e})")


def to_int(money):
    return int(money.replace(",", ""))


def flat_text(html):
    text = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def load_config():
    try:
        cfg = json.loads(CONFIG.read_text())
        date.fromisoformat(cfg["release_date"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        fail(f"configuration illisible : {CONFIG} ({e})")
    for key in ("title", "mojo_title", "thresholds"):
        if key not in cfg:
            fail(f"« {key} » manque dans {CONFIG}")
    return cfg


def title_url(cfg):
    return f"{MOJO}/title/{cfg['mojo_title']}/"


def find_release_url(cfg, old):
    """The release page: from the config, else cached in data.json, else from the title page."""
    if cfg.get("mojo_release"):
        return f"{MOJO}/release/{cfg['mojo_release']}/"
    if old.get("release_url"):
        return old["release_url"]
    m = re.search(r'href="(/release/rl\d+/)', fetch(title_url(cfg)))
    return MOJO + m.group(1) if m else None


def parse_totals(html):
    """Domestic / international / worldwide, or None while Mojo shows only dashes."""
    text = flat_text(html)
    totals = {}
    for label in ("Domestic", "International"):
        m = re.search(label + r" \( [\d.]+% \) \$([\d,]+)", text)
        totals[label.lower()] = to_int(m.group(1)) if m else 0
    m = re.search(r"Worldwide \$([\d,]+)", text)
    worldwide = to_int(m.group(1)) if m else 0
    totals["worldwide"] = worldwide or totals["domestic"] + totals["international"]
    return totals if totals["worldwide"] else None


def parse_daily(html):
    """Domestic cumulative gross per day: sorted list of (date, cumulative)."""
    rows = {}
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, flags=re.S):
        d = re.search(r'href="/date/(\d{4}-\d{2}-\d{2})/', tr)
        moneys = re.findall(r"\$([\d,]+)", tr)
        if d and moneys:
            rows[d.group(1)] = to_int(moneys[-1])  # last money cell = To Date
    return sorted(rows.items())


def load_existing():
    if not DATA_JSON.exists():
        return {}
    try:
        return json.loads(DATA_JSON.read_text())
    except ValueError:
        print("Avertissement : data.json existant illisible, relevés précédents ignorés.")
        return {}


def build_estimates(daily, snapshots, totals, release):
    """Estimate daily worldwide cumulative from Mojo's domestic cumulative.

    The domestic share drifts (international ramps up after release), so the
    estimate is anchored on real snapshots: between two anchors, worldwide is
    interpolated in proportion to domestic cumulative; past the last anchor,
    its ratio is carried forward.
    """
    # Mojo's daily cumulative is end of day: it belongs to the next morning,
    # like the snapshots taken by the morning cron.
    dom = {
        (date.fromisoformat(d) + timedelta(days=1)).isoformat(): cum
        for d, cum in daily
    }
    anchors = [(release, 0, 0)] + [
        (s, dom[s], w) for s, w in sorted(snapshots.items()) if s in dom
    ]

    estimated = [{"date": release, "value": 0}]
    for est_date in sorted(dom):
        cum = dom[est_date]
        prev = max((a for a in anchors if a[0] <= est_date), default=anchors[0])
        nxt = min((a for a in anchors if a[0] >= est_date), default=None)
        if nxt and nxt[0] == est_date:
            value = nxt[2]
        elif nxt and nxt[1] > prev[1]:
            value = prev[2] + (nxt[2] - prev[2]) * (cum - prev[1]) / (nxt[1] - prev[1])
        elif prev[1] > 0:
            value = cum * prev[2] / prev[1]
        elif totals["domestic"]:
            value = cum * totals["worldwide"] / totals["domestic"]
        else:
            value = cum
        estimated.append({"date": est_date, "value": round(value)})
    return estimated


def write(data):
    payload = json.dumps(data, indent=2, ensure_ascii=False)
    for path, content in (
        (DATA_JSON, payload + "\n"),
        (DATA_JS, "window.DATA = " + payload + ";\n"),
    ):
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(content)
        tmp.replace(path)


def main():
    cfg = load_config()
    release = cfg["release_date"]
    old = load_existing()
    if old.get("release_date") not in (None, release):
        # The release date moved: the curve must restart from it.
        old = {**old, "estimated_worldwide": []}
    release_url = find_release_url(cfg, old)
    data = {
        "config": cfg,
        "updated": datetime.now().isoformat(timespec="seconds"),
        "source": release_url or title_url(cfg),
        "release_url": release_url,
        "release_date": release,
        "status": "pending",
        "worldwide": 0,
        "domestic": 0,
        "international": 0,
        "domestic_share": None,
        "estimated_worldwide": old.get("estimated_worldwide", []),
        "snapshots": old.get("snapshots", []),
    }

    html = fetch(release_url) if release_url else None
    totals = parse_totals(html) if html else None
    if not totals:
        write(data)
        print(f"En attente — Mojo ne publie pas encore de chiffres pour {cfg['title']}.")
        return

    snapshots = {s["date"]: s["worldwide"] for s in data["snapshots"]}
    snapshots[date.today().isoformat()] = totals["worldwide"]

    daily = parse_daily(html)
    if daily:
        data["estimated_worldwide"] = build_estimates(daily, snapshots, totals, release)
    else:
        print("Avertissement : tableau quotidien introuvable, estimations précédentes conservées.")

    share = totals["domestic"] / totals["worldwide"]
    data.update(
        status="live",
        worldwide=totals["worldwide"],
        domestic=totals["domestic"],
        international=totals["international"],
        domestic_share=round(share, 4),
        snapshots=[{"date": d, "worldwide": w} for d, w in sorted(snapshots.items())],
    )
    write(data)
    print(
        f"OK — worldwide ${totals['worldwide']:,} "
        f"(domestic {share:.1%}), {len(data['estimated_worldwide'])} jours estimés, "
        f"{len(snapshots)} relevé(s) réel(s)."
    )


if __name__ == "__main__":
    main()
