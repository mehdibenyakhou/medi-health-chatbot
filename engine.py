"""Midi Medical Chatbot: diagnosis engine.

How it works
------------
* Each condition gets a probability for every symptom (Bernoulli naive Bayes,
  fitted on Data/Training.csv with plain numpy, so the app stays small).
* Every answer is one of three states: yes, no, or not asked / not sure.
  Only real answers move the probabilities, so a question we never asked
  doesn't count against a condition.
* The next question is the symptom whose answer is expected to tell us the
  most (largest expected drop in entropy over the conditions).
* The interview stops once one condition is clearly ahead, or after
  MAX_QUESTIONS questions.

Everything is stateless: the caller sends the full list of answers each time.
"""
from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field

import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))

MAX_QUESTIONS = 12
CONFIDENT = 0.90          # stop asking when the top condition reaches this
DOCTOR_THRESHOLD = 13     # severity score above which we recommend a doctor

# Symptoms that should never wait for a full interview.
RED_FLAG_IDS = (
    "chest_pain", "breathlessness", "slurred_speech", "weakness_of_one_body_side",
    "altered_sensorium", "coma", "stomach_bleeding", "blood_in_sputum",
    "acute_liver_failure", "bloody_stool",
)

# Conditions that need emergency care whenever they appear in the result.
EMERGENCY_CONDITIONS = frozenset({"Heart attack", "Paralysis (brain hemorrhage)"})

# Conditions that are usually safe to look after at home first. Any other
# condition in the result means a doctor should check, whatever the score.
SELF_CARE_CONDITIONS = frozenset({
    "(vertigo) Paroymsal  Positional Vertigo", "Acne", "Allergy", "Arthritis",
    "Cervical spondylosis", "Chicken pox", "Common Cold", "Dimorphic hemmorhoids(piles)",
    "Fungal infection", "GERD", "Gastroenteritis", "Migraine", "Osteoarthristis",
    "Psoriasis", "Varicose veins",
})

ADVICE = {
    "urgent": "Some of your symptoms or possible conditions need urgent care. "
              "Call emergency services or go to the nearest emergency department now.",
    "doctor": "Book an appointment with a doctor soon to find out what is causing this "
              "and get the right treatment.",
    "home": "This may be manageable at home. See a doctor if it gets worse, doesn't start "
            "to improve within a few days, or you're worried.",
}


def _path(*parts):
    return os.path.join(BASE, *parts)


def pretty(symptom: str) -> str:
    return " ".join(symptom.strip().replace("_", " ").split())


# ------------------------------------------------------------------ model ---
def _load(name):
    """Return (symptom names, 0/1 matrix, labels) from a data CSV."""
    with open(_path("Data", name), newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    header = [h.strip() for h in rows[0]]
    n = header.index("prognosis")
    body = [r for r in rows[1:] if len(r) > n and r[n].strip()]
    X = np.array([[1 if float(v or 0) > 0 else 0 for v in r[:n]] for r in body], dtype=np.int8)
    y = np.array([r[n].strip() for r in body])
    return header[:n], X, y


# Bernoulli naive Bayes with Laplace smoothing (alpha = 1), numpy only.
SYMPTOMS, _X, _y = _load("Training.csv")
_Xt_names, _Xt, _yt = _load("Testing.csv")
CONDITIONS: list[str] = sorted(set(_y.tolist()))
_counts = np.array([(_y == c).sum() for c in CONDITIONS], dtype=float)            # (C,)
_LOG_PRIOR = np.log(_counts / _counts.sum())                                       # (C,)
_P = np.array([(_X[_y == c].sum(axis=0) + 1.0) for c in CONDITIONS]) / (_counts[:, None] + 2.0)  # (C, S)
_LOG_YES = np.log(_P)
_LOG_NO = np.log1p(-_P)
_INDEX = {s: i for i, s in enumerate(SYMPTOMS)}


def _predict(X: np.ndarray) -> np.ndarray:
    scores = X @ _LOG_YES.T + (1 - X) @ _LOG_NO.T + _LOG_PRIOR
    return np.array(CONDITIONS)[scores.argmax(axis=1)]


_Xt = _Xt[:, [_Xt_names.index(s) for s in SYMPTOMS]]
ACCURACY = float((_predict(_Xt) == _yt).mean())
CONDITION_COUNT = len(CONDITIONS)


# ------------------------------------------------------------ master data ---
def _rows(name):
    with open(_path("MasterData", name), newline="", encoding="utf-8") as f:
        return [r for r in csv.reader(f) if r]


SEVERITY: dict[str, int] = {}
for _r in _rows("Symptom_severity.csv"):
    try:
        SEVERITY[_r[0].strip()] = int(_r[1])
    except (IndexError, ValueError):
        pass

DESCRIPTIONS = {r[0].strip(): r[1].strip() for r in _rows("symptom_Description.csv") if len(r) > 1}
PRECAUTIONS = {r[0].strip(): [p.strip() for p in r[1:5] if p.strip()] for r in _rows("symptom_precaution.csv")}
RED_FLAGS = frozenset(s for s in RED_FLAG_IDS if s in _INDEX)


def symptom_info(s: str) -> dict:
    return {"id": s, "label": pretty(s), "weight": SEVERITY.get(s, 0), "red_flag": s in RED_FLAGS}


# -------------------------------------------------------------- answers ---
@dataclass
class Answers:
    yes: list[str] = field(default_factory=list)
    no: list[str] = field(default_factory=list)
    unsure: list[str] = field(default_factory=list)

    @classmethod
    def parse(cls, data: dict) -> "Answers":
        """Keep only known symptoms, drop duplicates; 'yes' wins over 'no' wins over 'unsure'."""
        def clean(key):
            raw = data.get(key) or []
            if not isinstance(raw, list):
                raise ValueError(f"'{key}' must be a list of symptom ids.")
            return [s for s in dict.fromkeys(str(x) for x in raw) if s in _INDEX]

        yes = clean("yes")
        no = [s for s in clean("no") if s not in yes]
        unsure = [s for s in clean("unsure") if s not in yes and s not in no]
        return cls(yes, no, unsure)

    @property
    def asked(self) -> set[str]:
        return set(self.yes) | set(self.no) | set(self.unsure)


# ------------------------------------------------------------- inference ---
def posterior(ans: Answers) -> np.ndarray:
    """P(condition | answers), ignoring symptoms that weren't answered."""
    logp = _LOG_PRIOR.copy()
    if ans.yes:
        logp += _LOG_YES[:, [_INDEX[s] for s in ans.yes]].sum(axis=1)
    if ans.no:
        logp += _LOG_NO[:, [_INDEX[s] for s in ans.no]].sum(axis=1)
    logp -= logp.max()
    p = np.exp(logp)
    return p / p.sum()


def _entropy(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-12, 1.0)
    return -(p * np.log(p)).sum(axis=-1)


def best_question(ans: Answers, post: np.ndarray | None = None) -> str | None:
    """Unasked symptom with the highest expected information gain, or None."""
    post = posterior(ans) if post is None else post
    candidates = [i for s, i in _INDEX.items() if s not in ans.asked]
    if not candidates:
        return None
    P = _P[:, candidates]                                   # (C, K)
    p_yes = post @ P                                        # (K,)
    post_yes = (post[:, None] * P) / np.clip(p_yes, 1e-12, None)          # (C, K)
    post_no = (post[:, None] * (1 - P)) / np.clip(1 - p_yes, 1e-12, None)
    expected = p_yes * _entropy(post_yes.T) + (1 - p_yes) * _entropy(post_no.T)
    gain = _entropy(post) - expected
    k = int(np.argmax(gain))
    return SYMPTOMS[candidates[k]] if gain[k] > 1e-3 else None


def ranking(post: np.ndarray, top: int = 3) -> list[dict]:
    order = np.argsort(post)[::-1][:top]
    return [{"name": CONDITIONS[i], "probability": round(float(post[i]), 4)} for i in order]


def severity(ans: Answers, days: int) -> dict:
    """Same rule as the original bot: weighted symptoms × days, averaged."""
    total = sum(SEVERITY.get(s, 0) for s in ans.yes)
    score = (total * days) / (len(ans.yes) + 1) if days else 0.0
    return {
        "score": round(score, 1),
        "threshold": DOCTOR_THRESHOLD,
        "see_doctor": score > DOCTOR_THRESHOLD,
    }


def next_step(ans: Answers, days: int, questions_asked: int) -> dict:
    """Ranking so far plus the next question, or done=True."""
    post = posterior(ans)
    top = ranking(post)
    question = None
    if questions_asked < MAX_QUESTIONS and top[0]["probability"] < CONFIDENT:
        question = best_question(ans, post)
    return {
        "ranking": top,
        "question": symptom_info(question) if question else None,
        "done": question is None,
        "red_flags": [symptom_info(s) for s in ans.yes if s in RED_FLAGS],
        "severity": severity(ans, days),
    }


def care_level(conditions: list[str], red_flag: bool, see_doctor: bool) -> str:
    """Most cautious level justified by the symptoms, the score or any listed condition."""
    if red_flag or any(c in EMERGENCY_CONDITIONS for c in conditions):
        return "urgent"
    if see_doctor or any(c not in SELF_CARE_CONDITIONS for c in conditions):
        return "doctor"
    return "home"


def result(ans: Answers, days: int) -> dict:
    post = posterior(ans)
    top = [c for c in ranking(post) if c["probability"] >= 0.05] or ranking(post, 1)
    sev = severity(ans, days)
    flags = [symptom_info(s) for s in ans.yes if s in RED_FLAGS]
    level = care_level([c["name"] for c in top], bool(flags), sev["see_doctor"])
    advice = ADVICE[level]
    return {
        "conditions": [
            {**c, "description": DESCRIPTIONS.get(c["name"], ""), "precautions": PRECAUTIONS.get(c["name"], [])}
            for c in top
        ],
        "level": level,
        "advice": advice,
        "severity": sev,
        "red_flags": flags,
        "symptoms": [symptom_info(s) for s in ans.yes],
        "days": days,
    }


def search(query: str, exclude: list[str] | None = None, limit: int = 10) -> list[dict]:
    q = query.strip().lower().replace(" ", "_")
    if not q:
        return []
    skip = set(exclude or [])
    starts = [s for s in SYMPTOMS if s.startswith(q) and s not in skip]
    contains = [s for s in SYMPTOMS if q in s and s not in starts and s not in skip]
    return [symptom_info(s) for s in (starts + contains)[:limit]]
