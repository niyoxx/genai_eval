# Does background text reduce hallucination?

A controlled evaluation of two generative models on factual questions.

Each model is asked the birth date of 100 scientists, twice: once with the question
alone, and once with a short Wikipedia background pasted in front of it. Nothing else
changes between the two. Half the scientists are famous, half are obscure, and six do
not exist at all.

**Models compared**

| | Where it runs | Result without background | With background |
|---|---|---|---|
| Gemini 3.5 Flash-Lite | Google's API | 97% well-known, 70% lesser-known | 100% / 100% |
| Llama 3.1 8B | this laptop, via Ollama | 40% well-known, 1% lesser-known | 96% / 86% |

Both models said "I don't know" for all 12 questions about invented scientists.

## Files

| File | What it is |
|---|---|
| `demo.ipynb` | **The presentation.** Runs the live examples and draws every chart |
| `build_dataset_v2.py` | Builds the dataset from Wikidata and Wikipedia |
| `run_experiment_v2.py` | Asks a model all 412 questions. `--engine gemini` or `--engine ollama` |
| `relabel.py` | Re-scores the saved replies after a fix to the answer checker |
| `scientists_v2.csv` | The 100 scientists, their group, background text and true birth date |
| `results_v2.csv` | Every reply from both models, as first labelled (824 rows) |
| `results_v2_labelled.csv` | The same replies after `relabel.py`. **Use this one** |
| `requirements.txt` | Python packages |
| `figures/` | Charts saved by the notebook |
| `cache/` | Saved Wikipedia responses, so a rebuild does not re-download |
| `v1_archive/` | The first version of the project (40 scientists, one model) |

### Data dictionary: `scientists_v2.csv`

| Column | Meaning |
|---|---|
| `name` | Scientist's name, taken from the Wikipedia article title |
| `group` | `well_known` (100+ Wikipedia languages) or `lesser_known` (8-40) |
| `languages` | Number of Wikipedia language editions, used as the fame measure |
| `birth_date` | The answer key, from Wikidata, e.g. `18 December 1639` |
| `birth_year` | Year only, kept from the first version of the project |
| `background` | The Wikipedia opening text handed to the model in the background setup |
| `qid` | Wikidata identifier, e.g. `Q57246` |
| `source_url` | Wikipedia page the background came from |
| `date_collected` | When the row was built |

### Data dictionary: `results_v2_labelled.csv`

| Column | Meaning |
|---|---|
| `engine` | `gemini` or `ollama` |
| `name`, `group` | Which scientist was asked about |
| `setup` | `no_background` (the baseline) or `background` (the treatment) |
| `run` | 1 or 2. Every question is asked twice |
| `true_date` | The answer key. Empty for invented scientists |
| `reply` | Exactly what the model said |
| `label` | `correct`, `abstain`, `hallucination`, or `needs_review` |
| `error_type` | For a hallucination: `right_year_wrong_day`, `wrong_year`, and so on |
| `model` | The model version string the API reported |
| `seconds` | How long that one reply took |
| `timestamp` | When it was asked |

## Setup

Python 3.9 or newer.

```bash
cd ~/genai_eval
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

For the Gemini runs you need a free API key from Google AI Studio. **The key is not in
this repository and must never be put in a file.** The notebook asks for it with a
hidden prompt. For the command-line scripts, set it in the terminal:

```bash
read -s GEMINI_API_KEY     # paste the key, press Enter; nothing is shown
export GEMINI_API_KEY
```

For the local model, install Ollama from ollama.com, then:

```bash
ollama pull llama3.1:8b
```

## Reproducing the results

```bash
CONTACT="your-email-or-github-url" python build_dataset_v2.py   # -> scientists_v2.csv
python run_experiment_v2.py --engine gemini                     # -> results_v2.csv
python run_experiment_v2.py --engine ollama --ollama-model llama3.1:8b
python relabel.py                                               # -> results_v2_labelled.csv
```

Then open `demo.ipynb` and run it top to bottom.

Each model makes 412 requests: 100 scientists x 2 setups x 2 runs, plus 6 invented
scientists x 2 runs. The Gemini free tier allows 500 requests a day, so one model per
day. Both scripts save as they go, so a stopped run continues where it left off.

## What is and is not reproducible

- **Seed 42** fixes which 100 scientists are chosen and which rows the bootstrap draws,
  so the dataset is the same every time.
- **The models are not deterministic.** Asking again can produce a different answer.
  Gemini gave Gottfried Kirch two different wrong dates on two runs. The saved CSV files
  hold the exact replies the notebook's figures are based on.
- **Wikipedia changes.** A later rebuild may pull slightly different text. The
  `date_collected` column records when each row was made.
- **No API keys are stored anywhere in this project.**

## Known limitations

Two models, one prompt wording, 50 scientists per group. Wikipedia is both the answer key
and the source of the background text, and is almost certainly in both models' training
data, so the background setup tests whether a model can read a supplied fact, not whether
it can find one. Fame is measured by Wikipedia language count, which favours people who
are already well documented: only 5 of the 100 scientists are women. The invented
scientists were only ever asked with the "I don't know" option available, so the project
cannot say what either model would do without it. The notebook discusses these in more detail.

## Data sources and licence

The scientist list and birth dates come from [Wikidata](https://www.wikidata.org/) (CC0).
The `background` text and the `cache/` files contain extracts from
[Wikipedia](https://www.wikipedia.org/), which is available under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Each row's `source_url`
column links to the article it came from. Reuse of those extracts must keep that
attribution and licence.
