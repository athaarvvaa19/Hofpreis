"""Five matching approaches. Each exposes score(pairs) -> similarity in [0, 1] (higher = more alike);
the decision threshold is chosen on the validation split only (see evaluate.py).

1 rules       exact normalised name, else same size + token overlap
2 fuzzy       rapidfuzz token_set_ratio
3 tfidf       cosine of character n-gram TF-IDF vectors (fitted on TRAIN listings only)
4 embedding   cosine of multilingual sentence embeddings (optional dependency, cached on disk)
5 classifier  gradient boosting on pair features (with and without price)
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
from rapidfuzz import fuzz
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.feature_extraction.text import TfidfVectorizer

from app.ml.matching.features import FEATURES_NO_PRICE, FEATURES_WITH_PRICE, pair_features, tokens

EMB_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"
EMB_CACHE = Path(__file__).resolve().parents[4] / "datasets" / "processed" / "emb_cache"


def rules_score(pairs: pd.DataFrame) -> np.ndarray:
    out = []
    for r in pairs.itertuples(index=False):
        if r.a_name_normalized == r.b_name_normalized:
            out.append(1.0); continue
        ta, tb = tokens(r.a_name_normalized), tokens(r.b_name_normalized)
        j = len(ta & tb) / max(1, len(ta | tb))
        same = pd.notna(r.a_size_qty) and pd.notna(r.b_size_qty) and r.a_size_unit == r.b_size_unit and r.a_size_qty == r.b_size_qty
        out.append(0.5 + 0.5 * j if same else 0.5 * j)
    return np.asarray(out)


def fuzzy_score(pairs: pd.DataFrame) -> np.ndarray:
    return np.array([fuzz.token_set_ratio(a, b) / 100 for a, b in zip(pairs.a_name_normalized, pairs.b_name_normalized)])


class TfidfScorer:
    def __init__(self, train_names: list[str]):
        self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True).fit(train_names)

    def score(self, pairs: pd.DataFrame) -> np.ndarray:
        A = self.vec.transform(pairs.a_name_normalized); B = self.vec.transform(pairs.b_name_normalized)
        return np.asarray(A.multiply(B).sum(axis=1)).ravel()


class EmbeddingScorer:
    """Optional: needs `pip install -r requirements-ml.txt` and a one-time model download."""
    def __init__(self, model_name: str = EMB_MODEL):
        from sentence_transformers import SentenceTransformer  # optional dependency
        self.model = SentenceTransformer(f"sentence-transformers/{model_name}")
        self.name = model_name
        EMB_CACHE.mkdir(parents=True, exist_ok=True)

    def embed(self, texts: list[str]) -> np.ndarray:
        uniq = list(dict.fromkeys(texts))
        key = hashlib.sha256((self.name + "\n".join(uniq)).encode()).hexdigest()[:16]
        f = EMB_CACHE / f"{key}.npy"
        if f.exists():
            E = np.load(f)
        else:
            E = self.model.encode(uniq, batch_size=128, normalize_embeddings=True, show_progress_bar=False)
            np.save(f, E)
        idx = {t: i for i, t in enumerate(uniq)}
        return E[[idx[t] for t in texts]]

    def score(self, pairs: pd.DataFrame) -> np.ndarray:
        A = self.embed(list(pairs.a_name)); B = self.embed(list(pairs.b_name))
        return (A * B).sum(axis=1)


class Classifier:
    def __init__(self, with_price: bool, seed: int):
        self.cols = FEATURES_WITH_PRICE if with_price else FEATURES_NO_PRICE
        self.model = HistGradientBoostingClassifier(max_depth=5, learning_rate=0.08, max_iter=250, random_state=seed)

    def fit(self, feats: pd.DataFrame, y) -> "Classifier":
        self.cols = [c for c in self.cols if feats[c].notna().any()]  # e.g. no embeddings available
        self.model.fit(feats[self.cols], y)
        return self

    def score(self, feats: pd.DataFrame) -> np.ndarray:
        return self.model.predict_proba(feats[self.cols])[:, 1]
