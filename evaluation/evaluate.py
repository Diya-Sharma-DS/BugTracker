#!/usr/bin/env python3
"""Reproducible comparison of the ML triage with simple baselines.

    python -m evaluation.evaluate triage       # seed data, the app's own labels
    python -m evaluation.evaluate public       # real Eclipse reports: component, priority
    python -m evaluation.evaluate duplicates   # real duplicate links, two projects

``public`` and ``duplicates`` need ``python scripts/download_eval_data.py`` first.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import classification_report, precision_recall_fscore_support
from sklearn.model_selection import StratifiedKFold

from bugtracker.ml.baseline import keyword_category, keyword_severity
from bugtracker.ml.classifier import build_head
from bugtracker.ml.dataset import load_split
from bugtracker.ml.duplicates import SHORTLIST, rerank
from bugtracker.ml.embeddings import get_embedder
from bugtracker.ml.taxonomy import CATEGORIES, SEVERITIES, issue_text

RESULTS = Path("evaluation/results")
DATA = Path("data/eval")
CACHE = DATA / "cache"
MODEL_DIR = "models/minilm"
SEED = 13


def scores(truth, predicted) -> dict:
    precision, recall, f1, _ = precision_recall_fscore_support(
        truth, predicted, average="macro", zero_division=0
    )
    return {
        "accuracy": round(float(np.mean(np.array(truth) == np.array(predicted))), 3),
        "macro_precision": round(float(precision), 3),
        "macro_recall": round(float(recall), 3),
        "macro_f1": round(float(f1), 3),
    }


def embed(texts: list[str], name: str) -> np.ndarray:
    """MiniLM embeddings, cached in chunks so that an interrupted run can resume."""
    CACHE.mkdir(parents=True, exist_ok=True)
    parts = []
    for number, start in enumerate(range(0, len(texts), 1000)):
        path = CACHE / f"{name}-{len(texts)}-{number}.npy"
        if not path.exists():
            np.save(path, get_embedder("minilm", MODEL_DIR).encode(texts[start : start + 1000]))
            print(f"  embedded {min(start + 1000, len(texts))}/{len(texts)} {name}", flush=True)
        parts.append(np.load(path))
    return np.vstack(parts)


def save(name: str, result: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


def evaluate_triage() -> None:
    texts, categories, severities = load_split("seed")
    held_texts, held_categories, held_severities = load_split("holdout")
    embedder = get_embedder("minilm", MODEL_DIR)
    features = {"tfidf": np.array(texts), "minilm": embedder.encode(texts)}
    held = {"tfidf": np.array(held_texts), "minilm": embedder.encode(held_texts)}
    result = {"train_size": len(texts), "holdout_size": len(held_texts)}

    for task, labels, held_labels, rule, names in (
        ("category", categories, held_categories, keyword_category, CATEGORIES),
        ("severity", severities, held_severities, keyword_severity, SEVERITIES),
    ):
        labels = np.array(labels)
        majority = Counter(labels).most_common(1)[0][0]
        rows = {
            "majority": {"holdout": scores(held_labels, [majority] * len(held_labels))},
            "keyword_rules": {
                "holdout": scores(held_labels, [rule(t) for t in held_texts]),
                "cross_validation": scores(labels, [rule(t) for t in texts]),
            },
        }
        for kind, x in features.items():
            out_of_fold = np.empty(len(labels), dtype=object)
            confidence = np.zeros(len(labels))
            folds = StratifiedKFold(5, shuffle=True, random_state=SEED)
            for train, test in folds.split(x, labels):
                head = build_head(kind).fit(x[train], labels[train])
                probabilities = head.predict_proba(x[test])
                out_of_fold[test] = head.classes_[probabilities.argmax(axis=1)]
                confidence[test] = probabilities.max(axis=1)
            head = build_head(kind).fit(x, labels)
            predicted = head.predict(held[kind])
            rows[f"{kind}_logreg"] = {
                "holdout": scores(held_labels, predicted),
                "cross_validation": scores(labels.tolist(), out_of_fold.tolist()),
                "per_class_holdout": {
                    label: {k: round(v, 3) for k, v in values.items()}
                    for label, values in classification_report(
                        held_labels,
                        predicted,
                        labels=list(names),
                        output_dict=True,
                        zero_division=0,
                    ).items()
                    if label in names
                },
                # How precise and how frequent is auto-apply at each threshold?
                "thresholds": {
                    str(t): {
                        "coverage": round(float((confidence >= t).mean()), 3),
                        "precision": round(
                            float((out_of_fold == labels)[confidence >= t].mean()), 3
                        )
                        if (confidence >= t).any()
                        else None,
                    }
                    for t in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)
                },
            }
            if task == "severity":
                probabilities = head.predict_proba(held[kind])
                column = list(head.classes_).index("critical")
                flagged = probabilities[:, column] >= 0.25
                critical = np.array(held_labels) == "critical"
                rows[f"{kind}_logreg"]["possible_critical_flag"] = {
                    "recall": round(float(flagged[critical].mean()), 3),
                    "flagged": int(flagged.sum()),
                    "true_critical": int(critical.sum()),
                }
        result[task] = rows
    save("triage_seed", result)


def load_reports(filename: str) -> pd.DataFrame:
    frame = pd.read_csv(DATA / filename, low_memory=False)
    frame["created"] = pd.to_datetime(frame["Created_time"], utc=True, errors="coerce")
    frame = frame.dropna(subset=["created", "Title"]).sort_values("created", kind="stable")
    frame["text"] = [
        issue_text(str(title), str(description or "")[:2000])
        for title, description in zip(
            frame["Title"], frame["Description"].fillna(""), strict=True
        )
    ]
    return frame.reset_index(drop=True)


def evaluate_public() -> None:
    frame = load_reports("eclipse_platform.csv")
    to_severity = {"P1": "critical", "P2": "high", "P3": "medium", "P4": "low", "P5": "low"}
    frame["severity"] = frame["Priority"].map(to_severity)
    top = frame["Component"].value_counts().head(8).index
    result = {"dataset": "Eclipse Platform (logpai/bugrepo), chronological split"}

    for task, column, subset in (
        ("component", "Component", frame[frame["Component"].isin(top)]),
        ("priority_as_severity", "severity", frame.dropna(subset=["severity"])),
    ):
        cut = int(len(subset) * 0.8)
        train = subset.iloc[:cut].sample(6000, random_state=SEED)
        test = subset.iloc[cut:].sample(2000, random_state=SEED)
        truth = test[column].tolist()
        majority = train[column].mode()[0]
        rows = {"majority": scores(truth, [majority] * len(truth))}
        tfidf = build_head("tfidf").fit(train["text"].tolist(), train[column])
        rows["tfidf_logreg"] = scores(truth, tfidf.predict(test["text"].tolist()))
        head = build_head("minilm").fit(
            embed(train["text"].tolist(), f"{task}-train"), train[column]
        )
        rows["minilm_logreg"] = scores(
            truth, head.predict(embed(test["text"].tolist(), f"{task}-test"))
        )
        result[task] = {"train": len(train), "test": len(test), **rows}
    save("triage_public", result)


def duplicate_groups(frame: pd.DataFrame) -> dict[int, int]:
    """Union-find over the 'duplicate of' links: issue id -> group id."""
    parent: dict[int, int] = {}

    def find(x: int) -> int:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for issue, other in zip(frame["Issue_id"], frame["Duplicated_issue"], strict=True):
        if pd.notna(other):
            for target in str(other).split(";"):
                if target.strip().replace(".0", "").isdigit():
                    parent[find(int(issue))] = find(int(float(target)))
    return {issue: find(issue) for issue in list(parent)}


def duplicate_benchmark(filename: str, queries_per_class: int, distractors: int):
    frame = load_reports(filename)
    groups = duplicate_groups(frame)
    ids = frame["Issue_id"].astype(int).tolist()
    members: dict[int, list[int]] = {}
    for position, issue in enumerate(ids):
        if issue in groups:
            members.setdefault(groups[issue], []).append(position)

    start = int(len(frame) * 0.8)
    positive, negative = [], []
    for position in range(start, len(frame)):
        group = members.get(groups.get(ids[position]), [])
        earlier = [m for m in group if m < position]
        if earlier:
            positive.append((position, set(earlier)))
        elif ids[position] not in groups:
            negative.append((position, set()))
    prevalence = len(positive) / (len(frame) - start)
    rng = np.random.default_rng(SEED)
    chosen = []
    for pool in (positive, negative):
        index = rng.choice(len(pool), min(queries_per_class, len(pool)), replace=False)
        chosen += [pool[i] for i in index]
    chosen.sort()
    corpus = set(rng.choice(start, min(distractors, start), replace=False).tolist())
    for _, truth in chosen:
        corpus |= truth
    return frame, np.array(sorted(corpus)), chosen, prevalence


def rank_metrics(similarity, corpus, queries) -> dict:
    ranks = []
    for row, (_, truth) in zip(similarity, queries, strict=True):
        if truth:
            best = max(row[np.searchsorted(corpus, m)] for m in truth)
            ranks.append(int((row > best).sum()) + 1)
    ranks = np.array(ranks)
    return {
        **{f"recall@{k}": round(float((ranks <= k).mean()), 3) for k in (1, 5, 10)},
        "mrr": round(float((1 / ranks).mean()), 3),
    }


def decision_metrics(similarity, corpus, queries, threshold, prevalence) -> dict:
    """Flag a query when its best match clears the threshold AND is a true duplicate."""
    top = similarity.argmax(axis=1)
    flagged = similarity[np.arange(len(top)), top] >= threshold
    correct = np.array([corpus[t] in truth for t, (_, truth) in zip(top, queries, strict=True)])
    positive = np.array([bool(truth) for _, truth in queries])
    true_positive = int((flagged & correct).sum())
    precision = true_positive / max(int(flagged.sum()), 1)
    recall = true_positive / max(int(positive.sum()), 1)
    false_alarm = float(flagged[~positive].mean())
    realistic = (
        prevalence
        * recall
        / max(
            prevalence * float(flagged[positive].mean()) + (1 - prevalence) * false_alarm, 1e-9
        )
    )
    return {
        "threshold": round(float(threshold), 3),
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 3),
        "false_alarm_rate": round(false_alarm, 3),
        "precision_at_real_prevalence": round(float(realistic), 3),
    }


def evaluate_duplicates() -> None:
    result = {}
    for label, filename in (
        ("eclipse_platform", "eclipse_platform.csv"),
        ("thunderbird", "mozilla_thunderbird.csv"),
    ):
        frame, corpus, queries, prevalence = duplicate_benchmark(filename, 600, 8000)
        corpus_texts = frame["text"].iloc[corpus].tolist()
        query_texts = [frame["text"].iat[p] for p, _ in queries]
        # A query may only match reports that already existed when it was filed.
        allowed = np.array([corpus < position for position, _ in queries])

        similarity = {}
        for provider in ("hashing", "minilm"):
            if provider == "minilm":
                a = embed(query_texts, f"{label}-queries")
                b = embed(corpus_texts, f"{label}-corpus")
            else:
                a = get_embedder("hashing").encode(query_texts)
                b = get_embedder("hashing").encode(corpus_texts)
            similarity[provider] = a @ b.T
        vectorizer = TfidfVectorizer(
            ngram_range=(1, 2), sublinear_tf=True, stop_words="english", min_df=2
        )
        b = vectorizer.fit_transform(corpus_texts)
        similarity["tfidf"] = (vectorizer.transform(query_texts) @ b.T).toarray()
        for weight in (0.3, 0.5, 0.7):
            similarity[f"hybrid_minilm{int(weight * 100)}"] = (
                weight * similarity["minilm"] + (1 - weight) * similarity["tfidf"]
            )

        # Exactly what the application does: shortlist by cosine, then rerank().
        semantic = np.where(allowed, similarity["minilm"], -1.0)
        shipped = np.full_like(semantic, -1.0)
        for row, query in enumerate(query_texts):
            short = np.argsort(-semantic[row])[:SHORTLIST]
            short = short[allowed[row, short]]
            shipped[row, short] = rerank(
                query, [corpus_texts[i] for i in short], semantic[row, short]
            )
        similarity["shipped_two_stage"] = shipped

        half = len(queries) // 2  # earlier half tunes the threshold, later half is the test
        methods = {}
        for name, matrix in similarity.items():
            matrix = np.where(allowed, matrix, -1.0)
            grid = np.linspace(0.05, 0.95, 91)
            best = max(
                grid,
                key=lambda t: decision_metrics(
                    matrix[:half], corpus, queries[:half], t, prevalence
                )["f1"],
            )
            methods[name] = {
                "validation_f1": decision_metrics(
                    matrix[:half], corpus, queries[:half], best, prevalence
                )["f1"],
                "ranking": rank_metrics(matrix[half:], corpus, queries[half:]),
                "decision": decision_metrics(
                    matrix[half:], corpus, queries[half:], best, prevalence
                ),
            }
        # The app lists up to five candidates above a threshold for a human to check.
        test = np.where(allowed, shipped, -1.0)[half:]
        suggestions = {}
        for threshold in (0.2, 0.25, 0.3, 0.35, 0.4):
            found, noisy = [], []
            for row, (_, truth) in zip(test, queries[half:], strict=True):
                shown = [i for i in np.argsort(-row)[:5] if row[i] >= threshold]
                if truth:
                    found.append(any(corpus[i] in truth for i in shown))
                else:
                    noisy.append(bool(shown))
            suggestions[str(threshold)] = {
                "duplicates_surfaced_in_top5": round(float(np.mean(found)), 3),
                "non_duplicates_shown_something": round(float(np.mean(noisy)), 3),
            }
        result[label] = {
            "suggestion_thresholds": suggestions,
            "corpus": len(corpus),
            "queries": len(queries),
            "real_duplicate_prevalence": round(prevalence, 3),
            "methods": methods,
        }
    save("duplicates", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("triage", "public", "duplicates"))
    {
        "triage": evaluate_triage,
        "public": evaluate_public,
        "duplicates": evaluate_duplicates,
    }[parser.parse_args().task]()
