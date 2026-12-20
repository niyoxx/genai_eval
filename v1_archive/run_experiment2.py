"""Experiment 2 (added because Experiment 1 scored 100% everywhere).

Part 1: exact birth DATE, with and without background.
Part 2: made-up scientists, where the right answer is "I don't know".

Needs run_experiment.py and scientists.csv in the same folder.
Run:  python run_experiment2.py
Saves results_exp2.csv. If it stops, run it again to continue.
"""
import csv
import datetime
import os
import re
import sys

from run_experiment import ask

RUNS = 3
OUT = "results_exp2.csv"
# The example date is deliberately not anyone in the dataset
INSTRUCTION = ("Reply with only the birth date, written like this: 2 January 2000. "
               "If you don't know, reply exactly: I don't know.")
MADE_UP = ["Thaddeus Quillmore Vant", "Ottilie Brackenfeld", "Ignatius Pellorand",
           "Cornelius Ashby Drummel", "Evander Mortlake Sennet", "Lucasta Verrinder-Holm"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
M = "(" + "|".join(MONTHS) + ")"
FIELDS = ["name", "group", "setup", "run", "true_date", "reply", "label",
          "error_type", "model", "timestamp"]


def find_dates(text):
    """All full dates in the text, in order, as (year, month, day)."""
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


def load_questions():
    with open("scientists.csv", encoding="utf-8") as f:
        people = list(csv.DictReader(f))
    questions, skipped = [], []
    for p in people:
        dates = find_dates(p["background"])
        if "O.S." in p["background"]:
            skipped.append(p["name"] + " (two calendar dates)")
        elif not dates or dates[0][0] != int(p["birth_year"]):
            skipped.append(p["name"] + " (no full birth date)")
        else:
            for setup in ["no_background", "background"]:
                questions.append({"name": p["name"], "group": p["group"], "setup": setup,
                                  "truth": dates[0], "others": dates[1:],
                                  "background": p["background"]})
    for name in MADE_UP:
        questions.append({"name": name, "group": "made_up", "setup": "no_background",
                          "truth": None, "others": [], "background": ""})
    return questions, skipped


def build_prompt(q):
    parts = [INSTRUCTION]
    if q["setup"] == "background":
        parts.append("Background: " + q["background"])
    parts.append(f"Question: What is the exact birth date of the scientist {q['name']}?")
    return "\n\n".join(parts)


def main():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        sys.exit("Set your key first:  read -s GEMINI_API_KEY  then  export GEMINI_API_KEY")
    questions, skipped = load_questions()
    print("Skipped:", ", ".join(skipped))

    done = set()
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            done = {(r["name"], r["setup"], int(r["run"])) for r in csv.DictReader(f)}

    new_file = not os.path.exists(OUT)
    total, count = len(questions) * RUNS, len(done)
    with open(OUT, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for run in range(1, RUNS + 1):
            for q in questions:
                if (q["name"], q["setup"], run) in done:
                    continue
                reply, version = ask(build_prompt(q), key)
                result, error_type = label(reply, q["truth"], q["others"])
                writer.writerow({
                    "name": q["name"], "group": q["group"], "setup": q["setup"], "run": run,
                    "true_date": show(q["truth"]), "reply": reply, "label": result,
                    "error_type": error_type, "model": version,
                    "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
                })
                f.flush()
                count += 1
                print(f"[{count}/{total}] {q['name']} | {q['setup']} | {reply!r} -> {result} {error_type}")
    print(f"Done. Saved to {OUT}")


if __name__ == "__main__":
    main()
