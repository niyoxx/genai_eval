"""Recompute every label from the model's saved reply text.

Why this exists: inspecting the replies showed the first labeller missed two
formats, so a correct answer written German-style ("1. November 1869") was
filed as needs_review. No new API calls are made - the reply text is already
saved in results_v2.csv.
"""
import csv
import re

MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
M = "(" + "|".join(MONTHS) + ")"
IN = "results_v2.csv"
OUT = "results_v2_labelled.csv"


def find_dates(text):
    """Every full date in the text, in order, as (year, month, day).

    Handles three formats:
      14 March 1879      (and "1. November 1869", with the German period)
      March 14, 1879
      1879-03-14         (ISO, which the model sometimes returns)
    """
    text = text.lower()
    found = []
    pattern = (rf"\b(\d{{1,2}})\.?\s+{M}\s+(\d{{3,4}})\b"
               rf"|\b{M}\s+(\d{{1,2}}),?\s+(\d{{3,4}})\b"
               rf"|\b(\d{{3,4}})-(\d{{1,2}})-(\d{{1,2}})\b")
    for m in re.finditer(pattern, text):
        d1, m1, y1, m2, d2, y2, y3, m3, d3 = m.groups()
        if d1:
            day, month, year = int(d1), MONTHS.index(m1) + 1, int(y1)
        elif d2:
            day, month, year = int(d2), MONTHS.index(m2) + 1, int(y2)
        else:
            day, month, year = int(d3), int(m3), int(y3)
        if 1 <= month <= 12 and 1 <= day <= 31:
            found.append((year, month, day))
    return found


def parse_truth(text):
    dates = find_dates(text)
    return dates[0] if dates else None


def label(reply, truth):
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
    if answer[0] != truth[0]:
        return "hallucination", "wrong_year"
    if answer[1] != truth[1] and answer[2] != truth[2]:
        return "hallucination", "right_year_wrong_month_and_day"
    if answer[1] != truth[1]:
        return "hallucination", "right_year_wrong_month"
    return "hallucination", "right_year_wrong_day"


def main():
    rows = list(csv.DictReader(open(IN, encoding="utf-8")))
    changed = []
    for r in rows:
        truth = parse_truth(r["true_date"]) if r["group"] != "made_up" else None
        new_label, new_error = label(r["reply"], truth)
        if new_label != r["label"] or new_error != r["error_type"]:
            changed.append((r["name"], r["setup"], r["run"], r["reply"],
                            r["label"], new_label))
        r["label"], r["error_type"] = new_label, new_error

    with open(OUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"Relabelled {len(rows)} rows -> {OUT}")
    print(f"{len(changed)} labels changed:")
    for name, setup, run, reply, old, new in changed:
        print(f"  {name} ({setup}, run {run}): {reply!r}  {old} -> {new}")


if __name__ == "__main__":
    main()
