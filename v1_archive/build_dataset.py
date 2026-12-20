"""Build the evaluation dataset from Wikipedia and Wikidata.

Run:  pip install requests
      CONTACT="your email or GitHub URL" python build_dataset.py
Writes scientists.csv. Responses are saved in wiki_cache.json, so if it stops,
run it again and it picks up where it left off.
"""
import csv
import datetime
import json
import os
import random
import sys
import time

import requests

# ---------- The rules (decided BEFORE running the experiment) ----------
WELL_KNOWN_MIN = 100     # languages
LESSER_KNOWN_MAX = 40    # languages
PER_GROUP = 20
SEED = 42
SCIENCE_WORDS = ["physicist", "chemist", "biologist", "astronomer", "naturalist",
                 "botanist", "geologist", "physiologist", "mathematician",
                 "scientist"]

# ---------- Candidates: the rules above decide who gets in ----------
CANDIDATES = [
    # likely well-known
    "Albert Einstein", "Isaac Newton", "Galileo Galilei", "Marie Curie",
    "Charles Darwin", "Nikola Tesla", "Louis Pasteur", "Benjamin Franklin",
    "Johannes Kepler", "Nicolaus Copernicus", "Michael Faraday",
    "James Clerk Maxwell", "Niels Bohr", "Stephen Hawking", "Alexander Fleming",
    "Gregor Mendel", "Max Planck", "Ernest Rutherford", "Dmitri Mendeleev",
    "Alessandro Volta", "André-Marie Ampère", "Erwin Schrödinger",
    "Werner Heisenberg", "Richard Feynman", "Blaise Pascal", "Carl Linnaeus",
    "Antoine Lavoisier", "Wilhelm Röntgen", "Enrico Fermi",
    # likely lesser-known
    "Stephen Gray (scientist)", "John Michell", "John Canton",
    "William Watson (scientist)", "William Sturgeon", "George Johnstone Stoney",
    "William Prout", "William Odling", "Alexander William Williamson",
    "George Gore (electrochemist)", "Balfour Stewart",
    "Frederick Guthrie", "John Hall Gladstone", "William Allen Miller",
    "John Stenhouse", "Thomas Andrews (scientist)", "William Nicholson (chemist)",
    "Smithson Tennant", "Charles Hatchett", "John James Waterston",
    "Warren De la Rue", "William Lassell", "Richard Christopher Carrington",
    "N. R. Pogson", "John Russell Hind", "Abraham Sharp",
    "Johan Wilcke", "Georg Matthias Bose", "Ewald Georg von Kleist",
    "Jean Jallabert", "César-Mansuète Despretz", "Alexis Thérèse Petit",
    "Macedonio Melloni", "Leopoldo Nobili", "Johann Wilhelm Hittorf",
    "Eugen Goldstein", "Gustav Heinrich Wiedemann", "Charles-Bernard Desormes",
]

# Wikipedia asks scripts to say who is running them
CONTACT = os.environ.get("CONTACT", "").strip()
HEADERS = {"User-Agent": f"StudentGenAIEval/1.0 ({CONTACT}) python-requests"}
WIKI = "https://en.wikipedia.org/w/api.php"
WIKIDATA = "https://www.wikidata.org/w/api.php"
CACHE_FILE = "wiki_cache.json"
DELAY = 1.5  # seconds between requests

cache = {}
if os.path.exists(CACHE_FILE):
    with open(CACHE_FILE, encoding="utf-8") as f:
        cache = json.load(f)


def get(url, params):
    params = {**params, "format": "json"}
    key = url + json.dumps(params, sort_keys=True)
    if key in cache:
        return cache[key]
    for attempt in range(6):
        time.sleep(DELAY)
        r = requests.get(url, params=params, headers=HEADERS, timeout=30)
        if r.status_code == 429:
            retry = r.headers.get("Retry-After", "")
            wait = int(retry) if retry.isdigit() else 15 * (attempt + 1)
            print(f"      (asked to slow down, waiting {wait}s)")
            time.sleep(wait)
            continue
        r.raise_for_status()
        cache[key] = r.json()
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f)
        return cache[key]
    raise RuntimeError("Still rate limited. Wait a few minutes and run it again.")


def page(title, **extra):
    data = get(WIKI, {"action": "query", "titles": title, "redirects": 1,
                      "formatversion": 2, **extra})
    return data["query"]["pages"][0]


def birth_year(qid):
    """Return the birth year, or None if missing or the sources disagree."""
    data = get(WIKIDATA, {"action": "wbgetclaims", "entity": qid, "property": "P569"})
    claims = data.get("claims", {}).get("P569", [])
    best = ([c for c in claims if c["rank"] == "preferred"]
            or [c for c in claims if c["rank"] == "normal"])
    years = set()
    for c in best:
        value = c["mainsnak"].get("datavalue", {}).get("value")
        if value and value["precision"] >= 9 and value["time"].startswith("+"):
            years.add(int(value["time"][1:5]))
    return years.pop() if len(years) == 1 else None


def check(name):
    """Return (row, None) if the person passes the rules, else (None, reason)."""
    info = page(name, prop="pageprops|langlinks", lllimit="max")
    if info.get("missing"):
        return None, "no page with that title"
    props = info.get("pageprops", {})
    if "disambiguation" in props:
        return None, "title is a disambiguation page"

    languages = len(info.get("langlinks", []))
    if languages >= WELL_KNOWN_MIN:
        group = "well_known"
    elif languages <= LESSER_KNOWN_MAX:
        group = "lesser_known"
    else:
        return None, f"{languages} languages, in the gap"

    first = page(name, prop="extracts", exintro=1, explaintext=1, exsentences=1)
    if not any(w in first.get("extract", "").lower() for w in SCIENCE_WORDS):
        return None, "first sentence does not call them a scientist"

    year = birth_year(props.get("wikibase_item"))
    if year is None:
        return None, "birth year missing or disputed"

    intro = page(name, prop="extracts", exintro=1, explaintext=1, exsentences=3)
    background = " ".join(intro.get("extract", "").split())
    if str(year) not in background:
        return None, f"background does not mention {year}"
    # Old Style vs New Style calendar can give two different birth years
    if "O.S." in background and any(str(y) in background for y in (year - 1, year + 1)):
        return None, "birth year depends on which calendar is used"

    title = info["title"]
    return {
        "name": title.split(" (")[0],
        "group": group,
        "languages": languages,
        "birth_year": year,
        "background": background,
        "source_url": "https://en.wikipedia.org/wiki/" + title.replace(" ", "_"),
        "date_collected": datetime.date.today().isoformat(),
    }, None


def main():
    if not CONTACT:
        sys.exit('Run it like this:  CONTACT="your email or GitHub URL" python build_dataset.py')
    passed = {"well_known": [], "lesser_known": []}
    for name in CANDIDATES:
        row, reason = check(name)
        if row:
            passed[row["group"]].append(row)
            print(f"OK    {name}: {row['group']}, {row['languages']} languages, born {row['birth_year']}")
        else:
            print(f"SKIP  {name}: {reason}")

    rng = random.Random(SEED)
    rows = []
    for group, found in passed.items():
        print(f"\n{group}: {len(found)} passed (need {PER_GROUP})")
        rows += rng.sample(found, min(PER_GROUP, len(found)))

    if not rows:
        print("Nobody passed, nothing written.")
        return
    with open("scientists.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to scientists.csv")


if __name__ == "__main__":
    main()
