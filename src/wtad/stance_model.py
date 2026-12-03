"""Calibrated user-level stance classification using authored evidence."""

from dataclasses import dataclass
import itertools

import numpy as np

from .stance_eval import LABELS, SIDES, evaluate_labels

METHOD = "tfidf_logreg"
POST_SEPARATOR = "\n\n---\n\n"


@dataclass(frozen=True)
class Thresholds:
    b_max: float
    a_min: float

    def __post_init__(self):
        if (type(self.b_max) not in (float, int) or type(self.a_min) not in (float, int)
                or not 0 <= self.b_max < 0.5 < self.a_min <= 1):
            raise ValueError("Thresholds require 0 <= b_max < 0.5 < a_min <= 1")

    def classify(self, probabilities):
        return np.where(probabilities >= self.a_min, "A",
                        np.where(probabilities <= self.b_max, "B", "insufficient"))


def _group_folds(labels, users, limit, seed, *, minimum_train=1, required=True):
    from sklearn.model_selection import StratifiedGroupKFold

    maximum = min(limit, *(int((labels == side).sum()) for side in SIDES))
    for count in range(maximum, 1, -1):
        splitter = StratifiedGroupKFold(n_splits=count, shuffle=True, random_state=seed)
        folds = list(splitter.split(users, labels, groups=users))
        if all(set(labels[test]) == set(SIDES)
               and all(np.count_nonzero(labels[train] == side) >= minimum_train for side in SIDES)
               for train, test in folds):
            return folds
    if required:
        raise ValueError("More development users labelled on both sides are required for grouped calibration")


def _fit_calibrated(text, labels, users, calibration_folds, seed):
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline

    folds = _group_folds(labels, users, calibration_folds, seed)
    pipeline = make_pipeline(TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
                             LogisticRegression(max_iter=1000, random_state=seed))
    return CalibratedClassifierCV(pipeline, method="sigmoid", cv=folds, ensemble=False).fit(text, labels)


def probability_a(model, texts):
    return model.predict_proba(texts)[:, list(model.classes_).index("A")]


def select_thresholds(labels, probabilities):
    """Maximize each side's development OOF F1, then precision, then restrictiveness."""
    labels, probabilities = np.asarray(labels), np.asarray(probabilities)

    def choose(side, candidates, signed):
        positive = labels == side

        def score(threshold):
            predicted = signed * probabilities >= signed * threshold
            hits = int((positive & predicted).sum())
            selected = int(predicted.sum())
            return (2 * hits / (int(positive.sum()) + selected),
                    hits / selected if selected else 0, signed * threshold)

        return float(max(candidates, key=score))

    grid = np.arange(101) / 100
    return Thresholds(choose("B", grid[:50], -1), choose("A", grid[51:], 1))


def _development_folds(labels, users, limit, seed, *, required=True):
    is_binary = np.isin(labels, SIDES)
    binary, other = np.flatnonzero(is_binary), np.flatnonzero(~is_binary)
    folds = _group_folds(labels[binary], users[binary], limit, seed, minimum_train=2, required=required)
    if folds is None:
        return None
    other_folds = np.array_split(np.random.default_rng(seed).permutation(other), len(folds))
    result = []
    for (_, validation), other_validation in zip(folds, other_folds, strict=True):
        validation = np.concatenate((binary[validation], other_validation))
        train = np.delete(np.arange(len(labels)), validation)
        result.append((train, validation))
    return result


def _oof_scores(text, labels, users, folds, calibration_folds, seed):
    scores = np.empty(len(users))
    for fold, (train, validation) in enumerate(folds):
        train = train[np.isin(labels[train], SIDES)]
        model = _fit_calibrated(text[train], labels[train], users[train], calibration_folds, seed + fold + 1)
        scores[validation] = probability_a(model, text[validation])
    return scores


def _nested_oof_predictions(text, labels, users, folds, scores, outer_folds, calibration_folds, seed):
    predictions = np.full(len(users), "insufficient")
    for fold, (train, validation) in enumerate(folds):
        tuning_seed = seed + fold + 1
        tuning_folds = _development_folds(labels[train], users[train], outer_folds, tuning_seed, required=False)
        if tuning_folds is None:
            return None
        tuning_scores = _oof_scores(text[train], labels[train], users[train], tuning_folds, calibration_folds, tuning_seed)
        predictions[validation] = select_thresholds(labels[train], tuning_scores).classify(scores[validation])
    return predictions


def develop_classifier(rows, *, seed, outer_folds, calibration_folds, bootstrap_draws):
    """Select production cutoffs and estimate interim precision with nested grouped folds."""
    users = np.array([row["user"] for row in rows])
    labels = np.array([row["label"] for row in rows])
    text = np.array([row["text"] for row in rows])
    if len(set(users)) != len(users) or not set(labels) <= set(LABELS):
        raise ValueError("Development requires one complete stance label per user")
    folds = _development_folds(labels, users, outer_folds, seed)
    scores = _oof_scores(text, labels, users, folds, calibration_folds, seed)
    thresholds = select_thresholds(labels, scores)
    predictions = _nested_oof_predictions(text, labels, users, folds, scores, outer_folds, calibration_folds, seed)
    precision = None if predictions is None else {
        side: {"numerator": int(np.count_nonzero((labels == side) & (predictions == side))),
               "denominator": int(np.count_nonzero(predictions == side))}
        for side in SIDES
    }
    binary = np.isin(labels, SIDES)
    report = {
        "grouped_oof_folds": len(folds),
        "grouped_oof_precision": precision,
        "binary_training_users": {side: int((labels == side).sum()) for side in SIDES},
        "oof_binary_brier": float(np.mean((scores[binary] - (labels[binary] == "A"))**2)),
        "oof_at_development_selected_thresholds": evaluate_labels(
            labels, thresholds.classify(scores), draws=bootstrap_draws, seed=seed,
            coder_roles=("coder_A", "classifier")),
    }
    return thresholds, report


def fit_classifier(rows, *, seed, calibration_folds):
    binary = [row for row in rows if row["label"] in SIDES]
    return _fit_calibrated([row["text"] for row in binary], np.array([row["label"] for row in binary]),
                           np.array([row["user"] for row in binary]), calibration_folds, seed)


def predict_users(model, thresholds, evidence):
    """Yield the stance interface plus the private probability used for sample stratification."""
    for batch in itertools.batched(evidence, 512):
        texts = [POST_SEPARATOR.join(text for _, text in posts) for _, posts in batch]
        probabilities = probability_a(model, texts)
        labels = thresholds.classify(probabilities)
        for (user, posts), probability, side in zip(batch, probabilities, labels, strict=True):
            yield {"user": user, "side": str(side), "confidence": float(max(probability, 1 - probability)),
                   "evidence_ids": [post for post, _ in posts], "probability_a": float(probability)}


def llm_rater(topic, proposition, evidence):
    """Reserved interface for a separately documented sensitivity-only rater."""
    raise NotImplementedError("The LLM rater is a sensitivity-analysis interface stub")
