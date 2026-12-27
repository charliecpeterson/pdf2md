"""A single-document question retriever over the text readers actually see."""

from __future__ import annotations

import math
import re
from collections import Counter
from itertools import pairwise

_WORD = re.compile(r"[^\W_]+(?:\.\d+)*")
_TAG = re.compile(r"</?(?:table|tbody|tr|td|th|sub|sup)\b[^>]*>", re.I)


def _terms(text):
    words = _WORD.findall(_TAG.sub(" ", text).casefold())
    return words, set(words).union(pairwise(words))


def rank(question, texts, limit):
    """Sum inverse document frequencies of matching words and adjacent pairs."""
    _, query = _terms(question)
    counts = Counter()
    matches = []
    total = 0
    for index, text in enumerate(texts):
        words, terms = _terms(text)
        total += 1
        shared = terms & query
        if shared:
            matches.append((index, len(words), shared))
            counts.update(shared)
    weights = {term: math.log((total + 1) / (n + 0.5)) for term, n in counts.items()}

    def score(match):
        index, length, terms = match
        return -math.fsum(weights[t] for t in terms), length, index

    return [i for i, _, _ in sorted(matches, key=score)[:limit]]
