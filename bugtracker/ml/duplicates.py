"""Second stage of duplicate detection.

Stage one is a pgvector cosine search for the nearest SHORTLIST reports. Stage two,
here, blends that score with word overlap (TF-IDF over the shortlist), which catches
the exact error messages and identifiers that sentence embeddings blur.
The evaluation script calls this same function.
"""

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

SHORTLIST = 50
SEMANTIC_WEIGHT = 0.5


def rerank(query: str, candidates: list[str], cosines: list[float]) -> np.ndarray:
    """Return one blended score in [0, 1] per candidate."""
    semantic = np.clip(np.asarray(cosines, dtype=np.float64), 0.0, 1.0)
    if not candidates:
        return semantic
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
    try:
        matrix = vectorizer.fit_transform([query, *candidates])
    except ValueError:  # nothing but stop words
        return semantic
    lexical = (matrix[1:] @ matrix[0].T).toarray().ravel()
    return np.clip(SEMANTIC_WEIGHT * semantic + (1 - SEMANTIC_WEIGHT) * lexical, 0.0, 1.0)
