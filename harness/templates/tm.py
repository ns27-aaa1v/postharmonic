"""Time Machine study: one query searched at several past dates, scored for stance over time.

  python3 tm.py collect [CONFIG.json]           # run by the agent itself, not under ph run
  python3 tm.py score CONFIG.json OUT.json      # run under ph run, through tm.sh

collect calls `ph web search QUERY --as-of DATE --n N` once per date in CONFIG's `as_of` and copies
each response (`/work/web/W<k>.json`) to `raw/<date>.json`, so the scoring job lists them as inputs.

score reads every `raw/*.json` (a ph web search response: {"as_of", "results": [...]}), groups the
results by their as_of date and labels each one by a keyword rule on its title and snippet:
`support` when more support_terms than oppose_terms match, `oppose` when fewer, else `neutral`.
A term matches whole words, case ignored; a trailing * makes it a prefix, so "adopt*" matches
"adoption" while "ban" does not match "bank". Results the
archive acquired after the as_of date (a leak) are dropped and counted. It writes the dataset,
with time as an axis, to OUT with .csv and .jsonl in place of .json, and the metrics to OUT:

  support_share         per date: support / (support + oppose), null when no result takes a side
  support_share_first   the earliest date with a share
  support_share_latest  the latest date with a share
  support_share_change  latest minus first
  support_share_trend   least-squares slope of support_share against time, per year

Standard library only and deterministic: the same raw files give the same output.
"""

import csv
import json
import pathlib
import re
import shutil
import subprocess
import sys
from datetime import date

FIELDS = ["as_of", "rank", "url", "title", "published_at", "acquired_at", "stance", "support_hits",
          "oppose_hits", "raw_file"]


def _day(value: str) -> date:
    return date.fromisoformat(str(value)[:10])


def load_config(path: str) -> dict:
    cfg = json.loads(pathlib.Path(path).read_text())
    for key in ("query", "as_of", "support_terms", "oppose_terms"):
        if not cfg.get(key):
            raise ValueError(f"{path} needs a non-empty {key!r}")
    cfg["as_of"] = sorted({_day(d).isoformat() for d in cfg["as_of"]})
    return cfg


def _pattern(terms: list[str]) -> re.Pattern:
    words = [re.escape(t.lower()[:-1]) if t.endswith("*") else re.escape(t.lower()) + r"\b" for t in terms]
    return re.compile(r"\b(?:" + "|".join(words) + ")")


def stance(text: str, support: re.Pattern, oppose: re.Pattern) -> tuple[str, int, int]:
    text = text.lower()
    s, o = len(support.findall(text)), len(oppose.findall(text))
    return ("support" if s > o else "oppose" if o > s else "neutral"), s, o


def slope_per_year(points: list[tuple[str, float]]) -> float | None:
    if len(points) < 2:
        return None
    t0 = _day(points[0][0])
    xs = [(_day(d) - t0).days / 365.25 for d, _ in points]
    ys = [y for _, y in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def build(cfg: dict, raw_dir: pathlib.Path) -> tuple[list[dict], dict]:
    support, oppose = _pattern(cfg["support_terms"]), _pattern(cfg["oppose_terms"])
    wanted = set(cfg["as_of"])
    rows, seen, leaks = [], set(), {d: 0 for d in cfg["as_of"]}
    for f in sorted(raw_dir.glob("*.json")):
        payload = json.loads(f.read_text())
        as_of = payload.get("as_of") or f.stem  # raw/<date>.json from collect
        try:
            day = _day(as_of).isoformat()
        except ValueError:
            continue
        if day not in wanted:
            continue
        for rank, r in enumerate(payload.get("results", []), 1):
            url = r.get("url")
            if not url or (day, url) in seen:
                continue
            seen.add((day, url))
            acquired = r.get("acquired_at")
            if acquired and _day(acquired) > _day(day):
                leaks[day] += 1
                continue
            label, s, o = stance(f"{r.get('title') or ''} {r.get('snippet') or ''}", support, oppose)
            rows.append({"as_of": day, "rank": rank, "url": url, "title": r.get("title") or "",
                         "published_at": r.get("published_at") or "", "acquired_at": acquired or "",
                         "stance": label, "support_hits": s, "oppose_hits": o, "raw_file": f.name})
    rows.sort(key=lambda r: (r["as_of"], r["raw_file"], r["rank"]))

    per_date = []
    for d in cfg["as_of"]:
        mine = [r for r in rows if r["as_of"] == d]
        n_s = sum(r["stance"] == "support" for r in mine)
        n_o = sum(r["stance"] == "oppose" for r in mine)
        share = round(n_s / (n_s + n_o), 4) if n_s + n_o else None
        per_date.append({"as_of": d, "n_results": len(mine), "n_support": n_s, "n_oppose": n_o,
                         "n_neutral": len(mine) - n_s - n_o, "n_after_as_of_dropped": leaks[d],
                         "support_share": share})
    points = [(p["as_of"], p["support_share"]) for p in per_date if p["support_share"] is not None]
    trend = slope_per_year(points)
    metrics = {
        "title": cfg.get("title", ""), "hypothesis": cfg.get("hypothesis", ""), "query": cfg["query"],
        "n_dates": len(cfg["as_of"]), "n_dates_with_share": len(points), "n_results_total": len(rows),
        "missing_dates": [p["as_of"] for p in per_date if not p["n_results"]],
        "support_share_first": points[0][1] if points else None,
        "support_share_latest": points[-1][1] if points else None,
        "support_share_change": round(points[-1][1] - points[0][1], 4) if points else None,
        "support_share_trend": None if trend is None else round(trend, 4),
        "per_date": per_date,
    }
    return rows, metrics


def score(config: str, out: str) -> int:
    cfg = load_config(config)
    out_p = pathlib.Path(out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.unlink(missing_ok=True)
    rows, metrics = build(cfg, pathlib.Path(cfg.get("raw_dir", "raw")))
    with open(out_p.with_suffix(".csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    out_p.with_suffix(".jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if metrics["support_share_trend"] is None:
        print(f"tm.py: fewer than two dates have a result that takes a side ({metrics['n_dates_with_share']} of "
              f"{metrics['n_dates']}; missing: {metrics['missing_dates']}), so there is no trend; collect "
              "more dates or widen the terms. The dataset was written; the metrics were not.", file=sys.stderr)
        return 1
    out_p.write_text(json.dumps(metrics, indent=1) + "\n")
    return 0


def collect(config: str) -> int:
    cfg = load_config(config)
    raw = pathlib.Path(cfg.get("raw_dir", "raw"))
    raw.mkdir(exist_ok=True)
    failed = 0
    for d in cfg["as_of"]:
        if (raw / f"{d}.json").exists():
            print(f"{d}: raw/{d}.json already collected")
            continue
        proc = subprocess.run(["ph", "web", "search", cfg["query"], "--as-of", d, "--n", str(cfg.get("n", 10))],
                              capture_output=True, text=True)
        print(proc.stdout, end="")
        print(proc.stderr, end="", file=sys.stderr)
        first = proc.stdout.splitlines()[0] if proc.stdout else ""
        path = first.split(":", 1)[0]
        if proc.returncode or not path.endswith(".json"):
            failed += 1
            if proc.returncode == 3:  # ph refused: the run's 30 web calls are spent
                break
            continue
        shutil.copy(path, raw / f"{d}.json")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["collect"] and len(argv) <= 2:
        return collect(argv[1] if len(argv) == 2 else "tm.json")
    if argv[:1] == ["score"] and len(argv) == 3:
        return score(argv[1], argv[2])
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
