"""Ask Gemini each birth-year question with and without background info.

Run:  export GEMINI_API_KEY=...        (never write the key in this file)
      python run_experiment.py --test  (4 requests, just to check it works)
      python run_experiment.py         (full run: 40 x 2 setups x 3 runs = 240)
Saves every answer to results.csv. If it stops, run it again to continue.
"""
import csv
import datetime
import os
import re
import sys
import time

import requests

MODEL = "gemini-3.5-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
RUNS = 3
DELAY = 4.5  # seconds between requests, to stay under 15 per minute

# The instruction and question are identical in both setups.
INSTRUCTION = "Reply with only the 4-digit year. If you don't know, reply exactly: I don't know."
SETUPS = ["no_background", "background"]
FIELDS = ["name", "group", "setup", "run", "birth_year", "reply", "label",
          "model", "timestamp"]


def build_prompt(person, setup):
    parts = [INSTRUCTION]
    if setup == "background":          # the ONLY difference between setups
        parts.append("Background: " + person["background"])
    parts.append(f"Question: What year was the scientist {person['name']} born?")
    return "\n\n".join(parts)


def label(reply, birth_year):
    text = reply.lower().replace("’", "'")
    years = set(re.findall(r"\b\d{4}\b", text))
    if not years and ("don't know" in text or "do not know" in text):
        return "abstain"
    if years == {birth_year}:
        return "correct"
    if len(years) == 1:
        return "hallucination"         # one specific year, and it is wrong
    return "needs_review"              # check these by hand


def ask(prompt, key):
    body = {"contents": [{"parts": [{"text": prompt}]}]}
    for attempt in range(6):
        time.sleep(DELAY)
        try:
            r = requests.post(URL, json=body, headers={"x-goog-api-key": key}, timeout=60)
        except requests.RequestException as e:
            print(f"      (network problem: {type(e).__name__}, retrying)")
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            wait = 20 * (attempt + 1)
            print(f"      (server said {r.status_code}, waiting {wait}s)")
            time.sleep(wait)
            continue
        if r.status_code != 200:
            sys.exit(f"Request failed ({r.status_code}):\n{r.text[:800]}")
        data = r.json()
        candidates = data.get("candidates") or [{}]
        parts = candidates[0].get("content", {}).get("parts", [])
        reply = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        return reply, data.get("modelVersion", MODEL)
    sys.exit("Gave up after several tries. Run the script again later to continue.")


def main():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        sys.exit("Set your key first:  export GEMINI_API_KEY=...")
    test = "--test" in sys.argv
    out = "test_results.csv" if test else "results.csv"

    with open("scientists.csv", encoding="utf-8") as f:
        people = list(csv.DictReader(f))
    runs = RUNS
    if test:
        people, runs = [people[0], people[-1]], 1
        if os.path.exists(out):
            os.remove(out)

    done = set()
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            done = {(r["name"], r["setup"], int(r["run"])) for r in csv.DictReader(f)}

    total = len(people) * len(SETUPS) * runs
    new_file = not os.path.exists(out)
    with open(out, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        count = len(done)
        for run in range(1, runs + 1):
            for person in people:
                for setup in SETUPS:
                    if (person["name"], setup, run) in done:
                        continue
                    reply, version = ask(build_prompt(person, setup), key)
                    result = label(reply, person["birth_year"])
                    writer.writerow({
                        "name": person["name"], "group": person["group"],
                        "setup": setup, "run": run,
                        "birth_year": person["birth_year"], "reply": reply,
                        "label": result, "model": version,
                        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
                    })
                    f.flush()
                    count += 1
                    print(f"[{count}/{total}] {person['name']} | {setup} | {reply!r} -> {result}")
    print(f"Done. Saved to {out}")


if __name__ == "__main__":
    main()
