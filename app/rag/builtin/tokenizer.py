from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import jieba
import jieba.posseg as pseg

_PUNCTUATION = "，。！？、；：（）【】《》〈〉「」『』“”‘’…—·,.;:!?()[]{}<>\"'`~@#$%^&*+=|\\/_-"
_HAS_WORD_CHAR = re.compile(r"[0-9a-z\u4e00-\u9fff]")
_WHITESPACE = re.compile(r"\s+")
_SENTENCE_BOUNDARY = re.compile(r"(?<=[。！？!?；;\n])")

STOPWORDS: set[str] = {
    # 中文虚词/高频词
    "的",
    "了",
    "是",
    "在",
    "和",
    "与",
    "及",
    "或",
    "对",
    "从",
    "到",
    "为",
    "被",
    "把",
    "让",
    "使",
    "由",
    "于",
    "中",
    "上",
    "下",
    "个",
    "我",
    "你",
    "他",
    "她",
    "它",
    "我们",
    "你们",
    "他们",
    "这",
    "那",
    "这个",
    "那个",
    "这些",
    "那些",
    "一个",
    "一种",
    "可以",
    "进行",
    "通过",
    "以及",
    "但是",
    "因为",
    "所以",
    "如果",
    "并且",
    "也",
    "都",
    "就",
    "还",
    "又",
    "很",
    "更",
    "最",
    "会",
    "能",
    "要",
    "将",
    "已",
    "已经",
    "没有",
    "不是",
    "什么",
    "哪些",
    "如何",
    "怎么",
    "为什么",
    "哪里",
    "请问",
    "介绍",
    "一下",
    "其中",
    "目前",
    "这种",
    "方面",
    "相关",
    "主要",
    "具有",
    "作为",
    # 英文停用词
    "the",
    "a",
    "an",
    "of",
    "to",
    "in",
    "on",
    "for",
    "and",
    "or",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "with",
    "as",
    "at",
    "by",
    "from",
    "that",
    "this",
    "these",
    "those",
    "it",
    "its",
    "we",
    "you",
    "they",
    "he",
    "she",
    "i",
    "not",
    "no",
    "can",
    "could",
    "should",
    "would",
    "will",
    "may",
    "might",
    "do",
    "does",
    "did",
    "has",
    "have",
    "had",
    "what",
    "which",
    "who",
    "whom",
    "whose",
    "when",
    "where",
    "why",
    "how",
}

_ENTITY_FLAGS = {"n", "nr", "ns", "nt", "nz", "nw", "vn", "eng", "j", "l", "i", "an"}
_TYPE_BY_FLAG = {
    "nr": "person",
    "ns": "location",
    "nt": "organization",
    "nz": "proper_noun",
    "eng": "term",
    "vn": "concept",
    "n": "concept",
    "j": "abbreviation",
    "l": "idiom",
    "i": "concept",
    "an": "concept",
    "nw": "work",
}


def initialize() -> None:
    jieba.setLogLevel(logging.WARNING)
    jieba.initialize()


@dataclass(slots=True, frozen=True)
class ExtractedEntity:
    name: str
    normalized: str
    type: str
    count: int


def normalize_entity(name: str) -> str:
    name = _WHITESPACE.sub(" ", name.strip())
    return name.lower() if name.isascii() else name


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in jieba.lcut_for_search(text.lower()):
        token = raw.strip().strip(_PUNCTUATION)
        if len(token) < 2 or token in STOPWORDS or token.isdigit():
            continue
        if not _HAS_WORD_CHAR.search(token):
            continue
        tokens.append(token)
    return tokens


def extract_entities(text: str, top_k: int = 8) -> list[ExtractedEntity]:
    counts: dict[str, tuple[str, str, int]] = {}
    for word, flag in pseg.cut(text):
        if flag not in _ENTITY_FLAGS:
            continue
        name = word.strip().strip(_PUNCTUATION)
        if len(name) < 2 or name.isdigit() or name in STOPWORDS:
            continue
        if not _HAS_WORD_CHAR.search(name):
            continue
        normalized = normalize_entity(name)
        if not normalized:
            continue
        if normalized in counts:
            display, entity_type, count = counts[normalized]
            counts[normalized] = (display, entity_type, count + 1)
        else:
            counts[normalized] = (name, _TYPE_BY_FLAG.get(flag, "concept"), 1)

    entities = [
        ExtractedEntity(name=display, normalized=normalized, type=entity_type, count=count)
        for normalized, (display, entity_type, count) in counts.items()
    ]
    entities.sort(key=lambda item: item.count, reverse=True)
    return entities[:top_k]


def sentence_containing(text: str, *needles: str, max_len: int = 240) -> str:
    for sentence in _SENTENCE_BOUNDARY.split(text):
        sentence = sentence.strip()
        if sentence and all(needle in sentence for needle in needles):
            return sentence[:max_len]
    return ""


def snippet(text: str, max_len: int = 220) -> str:
    text = _WHITESPACE.sub(" ", text).strip()
    return text[:max_len]
