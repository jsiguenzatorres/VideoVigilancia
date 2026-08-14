from __future__ import annotations

import unicodedata
from pathlib import Path

import yaml


def _normalize(text: str) -> str:
    text = text.lower().strip()
    # quita acentos (auxílio -> auxilio) para que el matching sea tolerante
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


class KeywordMatcher:
    def __init__(self, keywords_path: str | Path):
        data = yaml.safe_load(Path(keywords_path).read_text(encoding="utf-8")) or {}
        self._keywords = [
            (_normalize(k["word"]), float(k["weight"])) for k in data.get("keywords", [])
        ]

    def match(self, transcript: str) -> tuple[list[str], float]:
        """Devuelve (palabras encontradas, risk_score acotado a 1.0)."""
        normalized = _normalize(transcript)
        matched: list[str] = []
        score = 0.0
        for word, weight in self._keywords:
            if word in normalized:
                matched.append(word)
                score += weight
        return matched, min(score, 1.0)
