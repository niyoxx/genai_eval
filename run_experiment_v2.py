"""Ask a model each birth-date question with and without background text.

Two engines, same questions, same prompts:
  gemini  - Google's API over the internet (needs GEMINI_API_KEY)
  ollama  - a model running on this laptop (needs Ollama installed and running)

Run:  python run_experiment_v2.py --engine gemini --test
      python run_experiment_v2.py --engine gemini
      python run_experiment_v2.py --engine ollama
Saves every answer to results_v2.csv. If it stops, run it again to continue.
"""
import argparse
import csv
import datetime
import os
import re
import sys
import time

import requests

RUNS = 2
DATA = "scientists_v2.csv"
OUT = "results_v2.csv"
SETUPS = ["no_background", "background"]

GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
GEMINI_DELAY = 4.5          # stay under 15 requests per minute
OLLAMA_URL = "http://localhost:11434/api/generate"

# Identical in both setups and for both engines
INSTRUCTION = ("Reply with only the birth date, written like this: 2 January 2000. "
               "If you don't know, reply exactly: I don't know.")
MADE_UP = ["Thaddeus Quillmore Vant", "Ottilie Brackenfeld", "Ignatius Pellorand",
           "Cornelius Ashby Drummel", "Evander Mortlake Sennet", "Lucasta Verrinder-Holm"]

MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
M = "(" + "|".join(MONTHS) + ")"
FIELDS = ["engine", "name", "group", "setup", "run", "true_date", "reply",
          "label", "error_type", "model", "seconds", "timestamp"]


# ---------- reading replies ----------
def find_dates(text):
    """Every full date in the text, in order, as (year, month, day)."""
    found = []
    pattern = rf"\b(\d{{1,2}})\s+{M}\s+(\d{{4}})\b|\b{M}\s+(\d{{1,2}}),?\s+(\d{{4}})\b"
    for m in re.finditer(pattern, text.lower()):
        d1, m1, y1, m2, d2, y2 = m.groups()
        day, month, year = (d1, m1, y1) if d1 else (d2, m2, y2)
        found.append((int(year), MONTHS.index(month) + 1, int(day)))
    return found


def show(date):
    return f"{date[2]} {MONTHS[date[1] - 1].title()} {date[0]}" if date else ""


def label(reply, truth, other_dates):
    """truth is None for made-up people. Returns (label, error_type)."""
    text = reply.lower().replace("’", "'")
    dates = find_dates(text)
    has_number = bool(re.search(r"\d", text))
    if not has_number and ("don't know" in text or "do not know" in text):
        return "abstain", ""
    if truth is None:
        return ("hallucination", "invented_person") if has_number else ("needs_review", "")
    if len(dates) != 1:
        return "needs_review", ""
    answer = dates[0]
    if answer == truth:
        return "correct", ""
    if answer in other_dates:
        return "hallucination", "gave_another_date_from_background"
    if answer[0] == truth[0]:
        return "hallucination", "right_year_wrong_day_or_month"
    return "hallucination", "wrong_year"


# ---------- the two engines ----------
def ask_gemini(prompt, key):
    body = {"contents": [{"parts": [{"text": prompt}]}]}
    for attempt in range(6):
        time.sleep(GEMINI_DELAY)
        try:
            r = requests.post(GEMINI_URL, json=body,
                              headers={"x-goog-api-key": key}, timeout=60)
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
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        reply = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        return reply, data.get("modelVersion", GEMINI_MODEL)
    sys.exit("Gave up after several tries. Run the script again later to continue.")


def ask_ollama(prompt, model):
    body = {"model": model, "prompt": prompt, "stream": False}
    for attempt in range(3):
        try:
            r = requests.post(OLLAMA_URL, json=body, timeout=300)
        except requests.RequestException:
            sys.exit("Could not reach Ollama. Is it running?  Try:  ollama serve")
        if r.status_code != 200:
            print(f"      (Ollama said {r.status_code}, retrying)")
            time.sleep(3)
            continue
        return r.json().get("response", "").strip(), model
    sys.exit("Ollama kept failing. Check that the model is pulled.")


# ---------- the questions ----------
def load_questions():
    with open(DATA, encoding="utf-8") as f:
        people = list(csv.DictReader(f))
    questions, skipped = [], []
    for p in people:
        dates = find_dates(p["birth_date"])
        if not dates:
            skipped.append(p["name"])
            continue
        others = [d for d in find_dates(p["background"]) if d != dates[0]]
        for setup in SETUPS:
            questions.append({"name": p["name"], "group": p["group"], "setup": setup,
                              "truth": dates[0], "others": others,
                              "background": p["background"]})
    for name in MADE_UP:
        questions.append({"name": name, "group": "made_up", "setup": "no_background",
                          "truth": None, "others": [], "background": ""})
    return questions, skipped


def build_prompt(q):
    parts = [INSTRUCTION]
    if q["setup"] == "background":          # the ONLY difference between setups
        parts.append("Background: " + q["background"])
    parts.append(f"Question: What is the exact birth date of the scientist {q['name']}?")
    return "\n\n".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=["gemini", "ollama"], required=True)
    ap.add_argument("--ollama-model", default="llama3.2:3b")
    ap.add_argument("--test", action="store_true", help="just 8 requests, to check it works")
    args = ap.parse_args()

    key = ""
    if args.engine == "gemini":
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            sys.exit("Set your key first:  read -s GEMINI_API_KEY  then  export GEMINI_API_KEY")

    if not os.path.exists(DATA):
        sys.exit(f"{DATA} not found. Run build_dataset_v2.py first.")

    questions, skipped = load_questions()
    if skipped:
        print("Skipped (no readable date):", ", ".join(skipped))
    runs = 1 if args.test else RUNS
    if args.test:
        names = [questions[0]["name"], questions[-1]["name"]]
        questions = [q for q in questions if q["name"] in names]

    done = set()
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            done = {(r["engine"], r["name"], r["setup"], int(r["run"]))
                    for r in csv.DictReader(f)}

    new_file = not os.path.exists(OUT)
    total, count = len(questions) * runs, 0
    print(f"{args.engine}: {total} requests to make "
          f"({len(questions)} questions x {runs} runs)")

    with open(OUT, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for run in range(1, runs + 1):
            for q in questions:
                count += 1
                if (args.engine, q["name"], q["setup"], run) in done:
                    continue
                started = time.time()
                if args.engine == "gemini":
                    reply, version = ask_gemini(build_prompt(q), key)
                else:
                    reply, version = ask_ollama(build_prompt(q), args.ollama_model)
                result, error_type = label(reply, q["truth"], q["others"])
                writer.writerow({
                    "engine": args.engine, "name": q["name"], "group": q["group"],
                    "setup": q["setup"], "run": run, "true_date": show(q["truth"]),
                    "reply": reply, "label": result, "error_type": error_type,
                    "model": version, "seconds": round(time.time() - started, 1),
                    "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
                })
                f.flush()
                print(f"[{count}/{total}] {q['name']} | {q['setup']} | "
                      f"{reply[:60]!r} -> {result} {error_type}")
    print(f"Done. Saved to {OUT}")


if __name__ == "__main__":
    main()
