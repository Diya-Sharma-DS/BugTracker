# ML evaluation

All numbers come from `evaluation/evaluate.py`; raw output is in `evaluation/results/`.

```bash
pip install -r requirements-dev.txt
python scripts/download_model.py
python scripts/download_eval_data.py
python -m evaluation.evaluate triage
python -m evaluation.evaluate public       # slow on CPU
python -m evaluation.evaluate duplicates   # slow on CPU
```

## 1. Category and severity on the application's own labels

112 training examples and 35 held-out examples. **Both sets were written by the same
author for this project**, so they are cleaner than real reports and the scores are
optimistic. Treat them as a comparison between methods, not as production accuracy.

| Method | Category P / R / F1 (held out) | Category F1 (5-fold) | Severity P / R / F1 (held out) | Severity F1 (5-fold) |
|---|---|---|---|---|
| Majority class | 0.02 / 0.14 / 0.04 | – | 0.09 / 0.25 / 0.14 | – |
| Keyword rules | 0.67 / 0.57 / 0.59 | 0.76 | 0.41 / 0.31 / 0.27 | 0.48 |
| TF-IDF + logistic regression | 0.84 / 0.77 / 0.75 | 0.61 | 0.70 / 0.60 / 0.63 | 0.42 |
| **MiniLM + logistic regression** | **0.94 / 0.94 / 0.94** | **0.85** | 0.70 / 0.62 / 0.64 | 0.48 |

All scores are macro averages. With only 35 test rows, one example moves them by about
3 points.

- **Category threshold 0.5:** in cross-validation MiniLM then covers 59% of issues with
  97% precision, so those are applied automatically.
- **Severity:** confidence does not predict correctness (about 45-49% right at every
  threshold up to 0.6, and worse above). So severity is only suggested.
- **Possible-critical flag** (P(critical) ≥ 0.25): MiniLM caught 3 of 5 held-out critical
  issues, TF-IDF 4 of 5. **The flag misses critical bugs.** People must still read the queue.

## 2. Real reports: Eclipse Platform (chronological split, 6,000 train, 2,000 test)

| Method | Component: accuracy / macro-F1 (8 classes) | Priority as severity: accuracy / macro-F1 |
|---|---|---|
| Majority class | 0.34 / 0.06 | 0.97 / 0.25 |
| TF-IDF + logistic regression | **0.77 / 0.73** | 0.96 / 0.28 |
| MiniLM + logistic regression | 0.67 / 0.61 | 0.49 / 0.18 |

- **With thousands of examples, the simple TF-IDF model beats MiniLM.** The embedding
  model is the better choice only while labelled data is scarce. Once you have a few
  thousand reviewed issues, set `CLASSIFIER_FEATURES=tfidf`, retrain, and compare.
- **No method predicts priority usefully.** About 97% of test reports share one value, and
  neither model is clearly better than guessing it. Priority is also only a stand-in for
  severity.
- Eclipse components are not this application's categories, so this tests the method, not
  the shipped model.

## 3. Duplicate detection (real duplicate links)

600 known duplicates and 600 other reports per project, searched against about 9,000
earlier reports. The earlier half of the queries tunes thresholds; the later half is scored.

| Method | Eclipse R@1 / R@5 / MRR | Thunderbird R@1 / R@5 / MRR |
|---|---|---|
| Hashed bag of words | 0.23 / 0.31 / 0.27 | 0.21 / 0.34 / 0.27 |
| TF-IDF | 0.31 / 0.48 / 0.39 | 0.31 / 0.53 / 0.41 |
| MiniLM | 0.44 / 0.57 / 0.50 | 0.38 / 0.59 / 0.48 |
| **Shipped: MiniLM shortlist + TF-IDF re-rank** | **0.49 / 0.62 / 0.55** | **0.46 / 0.67 / 0.56** |

Flagging the single best match as "a duplicate" (shipped method, tuned threshold):

| | Precision | Recall | F1 | Precision at real duplicate rate |
|---|---|---|---|---|
| Eclipse | 0.36 | 0.41 | 0.38 | 0.14 |
| Thunderbird | 0.44 | 0.30 | 0.36 | 0.30 |

That is **too inaccurate to act on automatically**. The app instead lists up to five
candidates scoring at least 0.35:

| At threshold 0.35 | True duplicates surfaced | Non-duplicates shown something |
|---|---|---|
| Eclipse | 52% | 51% |
| Thunderbird | 61% | 63% |

So expect noise: it is a search aid. Raising `DUPLICATE_THRESHOLD` to 0.4 cuts the noise to
21-36% and the surfaced duplicates to 34-47%.

Limits: the corpus is a sample (every true original is included), which is easier than
searching a full tracker. Unlabelled duplicates count as false positives.

## Data

The public reports come from [logpai/bugrepo](https://github.com/logpai/bugrepo). They are
downloaded on demand and are not redistributed here.
