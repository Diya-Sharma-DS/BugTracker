"""Two logistic-regression heads (category, severity) over TF-IDF or MiniLM features."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline, make_union

from bugtracker.ml.embeddings import get_embedder

FEATURES = ("tfidf", "minilm")


@dataclass(frozen=True)
class Prediction:
    category: str
    category_confidence: float
    severity: str
    severity_confidence: float
    critical_probability: float
    model_version: str


def build_tfidf():
    return make_union(
        TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english"),
        TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2),
    )


def build_head(features: str):
    # C is higher for dense embeddings, whose components are all small.
    model = LogisticRegression(
        C=10.0 if features == "minilm" else 5.0, class_weight="balanced", max_iter=3000
    )
    return model if features == "minilm" else make_pipeline(build_tfidf(), model)


class TriageClassifier:
    def __init__(self, features: str, model_dir: str = "models/minilm") -> None:
        if features not in FEATURES:
            raise ValueError(f"features must be one of {FEATURES}")
        self.features = features
        self.model_dir = model_dir
        self.category_head = build_head(features)
        self.severity_head = build_head(features)
        self.version = "untrained"

    def _transform(self, texts: list[str]):
        if self.features == "minilm":
            return get_embedder("minilm", self.model_dir).encode(texts)
        return texts

    def fit(self, texts: list[str], categories: list[str], severities: list[str]):
        x = self._transform(texts)
        self.category_head.fit(x, categories)
        self.severity_head.fit(x, severities)
        digest = hashlib.sha256("\x00".join(texts + categories + severities).encode())
        self.version = f"{self.features}-{len(texts)}-{digest.hexdigest()[:8]}"
        return self

    def predict(self, text: str) -> Prediction:
        x = self._transform([text])
        category, category_confidence = _top(self.category_head, x)
        severity, severity_confidence = _top(self.severity_head, x)
        probabilities = self.severity_head.predict_proba(x)[0]
        classes = list(self.severity_head.classes_)
        critical = probabilities[classes.index("critical")] if "critical" in classes else 0.0
        return Prediction(
            category,
            category_confidence,
            severity,
            severity_confidence,
            float(critical),
            self.version,
        )

    def save(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(f"{path}.tmp")
        joblib.dump(
            {
                "features": self.features,
                "version": self.version,
                "category_head": self.category_head,
                "severity_head": self.severity_head,
            },
            temporary,
        )
        temporary.replace(path)  # atomic: a running server never sees a half-written file

    @classmethod
    def load(cls, path: str, model_dir: str = "models/minilm") -> "TriageClassifier":
        # joblib uses pickle: only ever load artifacts this application wrote.
        data = joblib.load(path)
        classifier = cls(data["features"], model_dir)
        classifier.category_head = data["category_head"]
        classifier.severity_head = data["severity_head"]
        classifier.version = data["version"]
        return classifier


def _top(head, x) -> tuple[str, float]:
    probabilities = head.predict_proba(x)[0]
    best = int(np.argmax(probabilities))
    return str(head.classes_[best]), float(probabilities[best])
