"""Blinded topic rules and diagnostic comparisons of released text."""

import re
import tomllib
import unicodedata

import pyarrow as pa

from .pass1_text import Superset, match_form

TOPICS = ("israel_palestine", "russia_ukraine")
TIERS = ("strict", "broad", "superset")
PSEUDONYM = re.compile(r"(?<!\w)@+\d+(?!\w)")
HASHTAG = re.compile(r"(?<!\w)#(\w+)")
CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|_+")
MENTION = re.compile(r"(?<!\w)@+(?:\d+(?!\w)|[\w-]+(?:\.[\w-]+)*)")
WORD = re.compile(r"\w+")


def mask(topic, tier):
    return 1 << (TOPICS.index(topic) * len(TIERS) + TIERS.index(tier))


def study_form(text):
    # Preserve hashtag case until the camel-case boundaries have been found.
    text = PSEUDONYM.sub(" | ", unicodedata.normalize("NFKC", text))
    return HASHTAG.sub(lambda hit: f"{hit[0]} | {CAMEL_BOUNDARY.sub(' ', hit[1])} |", text).casefold()


class Dictionaries:
    def __init__(self, path, superset_path):
        with path.open("rb") as stream:
            config = tomllib.load(stream)
        if config.pop("version") != "v0" or set(config) != set(TOPICS):
            raise ValueError("Expected v0 dictionaries for both candidate topics")
        self.superset = Superset(superset_path)
        self.terms = {}
        self.study_masks = {}
        self.superset_masks = {}
        for topic in TOPICS:
            strict = config[topic]["strict"]
            broad = strict + config[topic]["broad_additions"]
            if not strict or len(set(broad)) != len(broad) or any(
                term != match_form(term) or not re.fullmatch(r"\w+(?: \w+)*", term) for term in broad
            ):
                raise ValueError("Study terms must be unique normalized words or space-separated phrases")
            self.terms[topic] = {"strict": set(strict), "broad": set(broad),
                                 "superset": set(self.superset.topics[topic])}
            for term in broad:
                flags = mask(topic, "broad") | (mask(topic, "strict") if term in self.terms[topic]["strict"] else 0)
                self.study_masks[term] = self.study_masks.get(term, 0) | flags
            for term in self.terms[topic]["superset"]:
                self.superset_masks[term] = self.superset_masks.get(term, 0) | mask(topic, "superset")
        self.words = {term for term in self.study_masks if " " not in term}
        self.phrases = {}
        for phrase in self.study_masks.keys() - self.words:
            words = phrase.split()
            pattern = r"(?<!\w)" + r"[\s\-\u2010-\u2015]+".join(map(re.escape, words)) + r"(?!\w)"
            self.phrases.setdefault(words[0], []).append((phrase, re.compile(pattern).search))
        self.phrase_starts = set(self.phrases)

    def study_hits(self, text):
        normalized = study_form(text)
        words = set(WORD.findall(normalized))
        hits = words & self.words
        for first in words & self.phrase_starts:
            hits.update(phrase for phrase, search in self.phrases[first] if search(normalized))
        return hits

    def flags(self, text):
        flags = 0
        for term in self.study_hits(text):
            flags |= self.study_masks[term]
        for term in self.superset.match(text):
            flags |= self.superset_masks[term]
        return flags

    def batch(self, text):
        return pa.array([self.flags(value) for value in text.to_pylist()], type=pa.uint8())

    def hits(self, text, topic, tier):
        return sorted(self.study_hits(text) & self.terms[topic][tier]) if text else []


def mismatch_kind(carried, original):
    """Both hashes are present and unequal under the T3 normalization."""
    carried, original = (unicodedata.normalize("NFC", text) for text in (carried, original))
    if carried.split() == original.split():
        return "whitespace_only"
    normalised = [MENTION.sub("@MENTION", text.replace("\r\n", "\n").replace("\r", "\n"))
                  for text in (carried, original)]
    if normalised[0] == normalised[1]:
        return "mention_replacement_compatible"
    if normalised[0].split() == normalised[1].split():
        return "mention_and_whitespace_compatible"
    return "other_text_difference"
