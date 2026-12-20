"""This files builds the evaluation dataset automatically from Wikidata and Wikipedia.

Difference from version 1 is theres no handpicking the scientists. Wikidata returns every
scientist that matches the rules, we shuffle that pool with a fixed seed, and we
walk it until we have enough people per group.

Run:  CONTACT="your email or GitHub URL" python build_dataset_v2.py
Writes to scientists_v2.csv. Responses are cached in wiki_cache_v2.json, so if it
stops, run it again and it picks up where it left off.
"""
import csv
import datetime
import json
import os
import random
import re
import sys
import time
import requests

# The rules decided BEFORE running the experiment
WELL_KNOWN_MIN = 100      # Wikipedia languages (sitelinks)
LESSER_KNOWN_MAX = 40
LESSER_KNOWN_MIN = 8      # below this the article is usually a stub
PER_GROUP = 50            # 50 + 50 = 100 scientists
SEED = 42
PER_OCCUPATION = 300      # candidates asked for per occupation, per group

# Wikidata ids for science occupations
OCCUPATIONS = {
    "Q169470": "physicist",
    "Q593644": "chemist",
    "Q864503": "biologist",
    "Q170790": "mathematician",
    "Q11063": "astronomer",
    "Q520549": "geologist",
    "Q2374149": "botanist",
    "Q350979": "physiologist",
}

CONTACT = os.environ.get("CONTACT", "").strip()
HEADERS = {"User-Agent": f"StudentGenAIEval/2.0 ({CONTACT}) python-requests"}
WIKI = "https://en.wikipedia.org/w/api.php"
WIKIDATA = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
CACHE_FILE = "wiki_cache_v2.json"
DELAY = 1.5

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
LOWER = [m.lower() for m in MONTHS]
M = "(" + "|".join(LOWER) + ")"
SCIENCE_WORDS = ["physicist", "chemist", "biologist", "astronomer", "naturalist",
                 "botanist", "geologist", "physiologist", "mathematician",
                 "zoologist", "geographer", "glaciologist", "entomologist",
                 "scientist"]

cache = {}
if os.path.exists(CACHE_FILE):
    with open(CACHE_FILE, encoding="utf-8") as f:
        cache = json.load(f)


def save_cache():
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f)


def get(url, params):
    """GET with caching, a delay, and backoff when asked to slow down."""
    params = {**params, "format": "json"}
    key = url + json.dumps(params, sort_keys=True)
    if key in cache:
        return cache[key]
    for attempt in range(6):
        time.sleep(DELAY)
        r = requests.get(url, params=params, headers=HEADERS, timeout=60)
        if r.status_code == 429:
            retry = r.headers.get("Retry-After", "")
            wait = int(retry) if retry.isdigit() else 15 * (attempt + 1)
            print(f"      (asked to slow down, waiting {wait}s)")
            time.sleep(wait)
            continue
        r.raise_for_status()
        cache[key] = json.loads(r.text, strict=False)
        save_cache()
        return cache[key]
    raise RuntimeError("Still rate limited. Wait a few minutes and run it again.")


def build_query(qid, low, high, limit):
    """SPARQL for ONE occupation. Several small queries beat one huge one:
    the query service has a 60-second limit and cuts the answer off if
    asked for too much at once."""
    return f"""
SELECT ?person ?personLabel ?links ?article WHERE {{
  ?person wdt:P31 wd:Q5 ;
          wdt:P106 wd:{qid} ;
          wdt:P569 ?dob ;
          wikibase:sitelinks ?links .
  FILTER(?links >= {low} && ?links <= {high})
  ?article schema:about ?person ;
           schema:isPartOf <https://en.wikipedia.org/> .
  ?person rdfs:label ?personLabel .
  FILTER(LANG(?personLabel) = "en")
}}
LIMIT {limit}
"""


def run_query(qid, low, high):
    """Ask Wikidata about one occupation. Returns [] if that one query fails."""
    key = f"sparql:{qid}:{low}-{high}:{PER_OCCUPATION}"
    if key in cache:
        data = cache[key]
    else:
        time.sleep(DELAY)
        r = requests.get(SPARQL,
                         params={"query": build_query(qid, low, high, PER_OCCUPATION)},
                         headers={**HEADERS,
                                  "Accept": "application/sparql-results+json"},
                         timeout=180)
        if r.status_code != 200:
            print(f"    ({OCCUPATIONS[qid]}: server said {r.status_code}, skipping)")
            return []
        try:
            data = json.loads(r.text, strict=False)
        except json.JSONDecodeError:
            # A timed-out query sends half an answer, so the JSON just stops
            print(f"    ({OCCUPATIONS[qid]}: answer was cut off, skipping)")
            return []
        cache[key] = data
        save_cache()

    out = []
    for row in data["results"]["bindings"]:
        person = row["person"]["value"].rsplit("/", 1)[-1]
        title = row["article"]["value"].rsplit("/", 1)[-1].replace("_", " ")
        out.append((person, row["personLabel"]["value"], title,
                    int(row["links"]["value"])))
    return out


def pool(low, high):
    """Candidates for one group, gathered one occupation at a time."""
    seen, out = set(), []
    for qid, job in OCCUPATIONS.items():
        rows = run_query(qid, low, high)
        fresh = [r for r in rows if r[0] not in seen]
        seen.update(r[0] for r in fresh)
        out += fresh
        print(f"    {job}: {len(rows)} found, {len(fresh)} new")
    return out


def find_dates(text):
    """Every full date in the text, in order, as (year, month, day)."""
    found = []
    pattern = rf"\b(\d{{1,2}})\s+{M}\s+(\d{{4}})\b|\b{M}\s+(\d{{1,2}}),?\s+(\d{{4}})\b"
    for m in re.finditer(pattern, text.lower()):
        d1, m1, y1, m2, d2, y2 = m.groups()
        day, month, year = (d1, m1, y1) if d1 else (d2, m2, y2)
        found.append((int(year), LOWER.index(month) + 1, int(day)))
    return found


def page(title, **extra):
    data = get(WIKI, {"action": "query", "titles": title, "redirects": 1,
                      "formatversion": 2, **extra})
    return data["query"]["pages"][0]


def birth_date(qid):
    """Return 'D Month YYYY' when Wikidata has exactly one day-precision date."""
    data = get(WIKIDATA, {"action": "wbgetclaims", "entity": qid,
                          "property": "P569"})
    claims = data.get("claims", {}).get("P569", [])
    best = ([c for c in claims if c["rank"] == "preferred"]
            or [c for c in claims if c["rank"] == "normal"])
    dates = set()
    for c in best:
        value = c["mainsnak"].get("datavalue", {}).get("value")
        if not value or value["precision"] != 11:     # 11 = day precision
            continue
        stamp = value["time"]
        if not stamp.startswith("+"):                  # BCE
            continue
        year, month, day = int(stamp[1:5]), int(stamp[6:8]), int(stamp[9:11])
        if not (1 <= month <= 12 and day >= 1):
            continue
        dates.add((year, month, day))
    if len(dates) != 1:            # missing, or two calendars disagree
        return None
    year, month, day = dates.pop()
    return f"{day} {MONTHS[month - 1]} {year}", year, month, day


def check(qid, name, title, languages, group):
    """Return (row, None) if the person passes every rule, else (None, reason)."""
    found = birth_date(qid)
    if found is None:
        return None, "birth date missing, not day-precise, or disputed"
    date_text, year, month, day = found

    info = page(title, prop="pageprops")
    if info.get("missing"):
        return None, "no English page"
    if "disambiguation" in info.get("pageprops", {}):
        return None, "disambiguation page"

    # Wikidata occupations are loose: plenty of philosophers and politicians are
    # tagged "mathematician". The opening sentence decides.
    first = page(title, prop="extracts", exintro=1, explaintext=1, exsentences=1)
    opening = first.get("extract", "").lower()
    if not any(w in opening for w in SCIENCE_WORDS):
        return None, "opening sentence does not call them a scientist"

    intro = page(title, prop="extracts", exintro=1, explaintext=1, exsentences=3)
    background = " ".join(intro.get("extract", "").split())
    if not background:
        return None, "no intro text"

    # Wikipedia itself must state one unambiguous date, and it must be the
    # same date Wikidata gave, or the answer key contradicts the background
    if re.search(r"\d\s*,?\s*or\s+\d", background):
        return None, "Wikipedia gives two possible dates"
    if "O.S." in background or "N.S." in background:
        return None, "birth date depends on which calendar is used"
    dates = find_dates(background)
    if not dates:
        return None, "background states no full date"
    if dates[0] != (year, month, day):
        return None, f"background says {dates[0]} but Wikidata says {(year, month, day)}"

    return {
        "name": title.split(" (")[0],   # the article title, not the Wikidata label
        "group": group,
        "languages": languages,
        "birth_date": date_text,
        "birth_year": year,
        "background": background,
        "qid": qid,
        "source_url": "https://en.wikipedia.org/wiki/" + title.replace(" ", "_"),
        "date_collected": datetime.date.today().isoformat(),
    }, None


def collect(group, low, high):
    """Shuffle the pool with the seed, then take the first PER_GROUP that pass."""
    candidates = pool(low, high)
    print(f"\n{group}: Wikidata returned {len(candidates)} candidates")
    random.Random(SEED).shuffle(candidates)

    rows, checked = [], 0
    for qid, name, title, languages in candidates:
        if len(rows) >= PER_GROUP:
            break
        checked += 1
        row, reason = check(qid, name, title, languages, group)
        if row:
            rows.append(row)
            print(f"  OK    {len(rows):>3}/{PER_GROUP}  {name} "
                  f"({languages} languages, born {row['birth_date']})")
        else:
            print(f"  skip        {name}: {reason}")
    print(f"{group}: kept {len(rows)} after checking {checked}")
    return rows


def main():
    if not CONTACT:
        sys.exit('Run it like this:  CONTACT="your email or URL" python build_dataset_v2.py')

    rows = (collect("well_known", WELL_KNOWN_MIN, 100000)
            + collect("lesser_known", LESSER_KNOWN_MIN, LESSER_KNOWN_MAX))

    if not rows:
        print("Nobody passed, nothing written.")
        return
    with open("scientists_v2.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nWrote {len(rows)} rows to scientists_v2.csv")


if __name__ == "__main__":
    main()
