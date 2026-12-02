"""Text normalization, retention, and deterministic sampling for pass 1."""

from hashlib import blake2b, sha1
from pathlib import Path
import re
import struct
import tomllib
import unicodedata


def match_form(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


class Superset:
    def __init__(self, path: Path):
        with path.open("rb") as stream:
            self.topics = {name: tuple(entry["terms"]) for name, entry in tomllib.load(stream).items()}
        if set(self.topics) != {"israel_palestine", "russia_ukraine"}:
            raise ValueError("Expected exactly the two candidate topics")
        if any(not terms or len(set(terms)) != len(terms) for terms in self.topics.values()):
            raise ValueError("Each topic must have a nonempty list of unique terms")
        terms = set().union(*self.topics.values())
        if any(term != match_form(term) or not re.fullmatch(r"\w+(?: \w+)*", term) for term in terms):
            raise ValueError("Terms must be normalized words or space-separated phrases")
        self.words = {term for term in terms if " " not in term}
        self.phrases = {}
        for phrase in sorted(terms - self.words):
            words = phrase.split()
            pattern = r"\b" + r"[\s-]+".join(map(re.escape, words)) + r"\b"
            self.phrases.setdefault(words[0], []).append((phrase, re.compile(pattern).search))
        self.phrase_starts = set(self.phrases)
        self.tokenize = re.compile(r"\w+").findall

    def match(self, text: str) -> list[str]:
        normalized = match_form(text)
        words = set(self.tokenize(normalized))
        hits = self.words & words
        for first in self.phrase_starts & words:
            for phrase, search in self.phrases[first]:
                if search(normalized):
                    hits.add(phrase)
        return sorted(hits)


def sampled(post_id: int, seed: int) -> bool:
    digest = blake2b(struct.pack(">Qq", seed, post_id), digest_size=8, person=b"wtad-pass1").digest()
    return int.from_bytes(digest, "big") % 1000 == 0


def text_hash(text: str | None) -> bytes | None:
    if text is None:
        return None
    normalized = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    return sha1(normalized.encode("utf-8")).digest()
