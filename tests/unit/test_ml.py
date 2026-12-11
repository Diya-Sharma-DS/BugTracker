from pathlib import Path

import numpy as np
import pytest

from bugtracker.ml.baseline import keyword_category, keyword_severity
from bugtracker.ml.classifier import TriageClassifier
from bugtracker.ml.dataset import load_split
from bugtracker.ml.duplicates import rerank
from bugtracker.ml.embeddings import get_embedder
from bugtracker.ml.taxonomy import CATEGORIES, SEVERITIES

MODEL_DIR = Path("models/minilm")


def test_seed_and_holdout_cover_all_labels_and_do_not_overlap():
    seed, categories, severities = load_split("seed")
    held, *_ = load_split("holdout")
    assert set(categories) == set(CATEGORIES)
    assert set(severities) == set(SEVERITIES)
    assert not set(seed) & set(held)


def test_keyword_baseline():
    assert keyword_category("The SQL query on this table is wrong") == "Database"
    assert keyword_category("zzz") == "Other"
    assert keyword_severity("Total data loss in production") == "critical"
    assert keyword_severity("zzz") == "medium"


def test_classifier_round_trip(tmp_path):
    classifier = TriageClassifier("tfidf").fit(*load_split("seed"))
    path = str(tmp_path / "model.joblib")
    classifier.save(path)
    loaded = TriageClassifier.load(path)
    result = loaded.predict("SQL injection on login form lets anyone sign in")
    assert result == classifier.predict("SQL injection on login form lets anyone sign in")
    assert result.category == "Security"
    assert 0 <= result.category_confidence <= 1


def test_unknown_feature_type():
    with pytest.raises(ValueError):
        TriageClassifier("bert")


def test_hashing_embeddings_are_normalised():
    vectors = get_embedder("hashing").encode(["database deadlock", "database deadlock"])
    assert vectors.shape == (2, 384)
    assert np.isclose(np.linalg.norm(vectors[0]), 1)
    assert np.allclose(vectors[0], vectors[1])


def test_rerank_prefers_shared_wording_and_stays_in_range():
    query = "NullPointerException in OrderService"
    scores = rerank(
        query,
        ["NullPointerException thrown by OrderService", "The button is blue"],
        [0.6, 0.6],
    )
    assert scores[0] > scores[1]
    assert ((scores >= 0) & (scores <= 1)).all()
    assert rerank(query, [], []).size == 0
    assert rerank("the and of", ["the of"], [1.2]).tolist() == [1.0]


@pytest.mark.skipif(
    not (MODEL_DIR / "model.onnx").is_file(), reason="run scripts/download_model.py"
)
def test_minilm_understands_paraphrases():
    a, b, c = get_embedder("minilm", str(MODEL_DIR)).encode(
        [
            "Cannot sign in to my account",
            "Login fails for me",
            "The invoice total is rounded wrongly",
        ]
    )
    assert a @ b > a @ c + 0.2
