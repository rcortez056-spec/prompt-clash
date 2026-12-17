"""Parse a prompt into statements and look for instructions that contradict each other.

Everything here is rule-based and offline: no model calls, no network, no dependencies.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple

IGNORE_MARKER = "prompt-clash: ignore"
SEVERITIES = ("high", "medium", "low")
SEVERITY_RANK = {name: rank for rank, name in enumerate(SEVERITIES)}


@dataclass(frozen=True)
class Statement:
    """One clause of the prompt, with the line it came from."""

    line: int
    text: str

    @property
    def low(self) -> str:
        return self.text.lower()


@dataclass(frozen=True)
class Finding:
    kind: str
    severity: str
    message: str
    first: Statement
    second: Statement


@dataclass
class Report:
    statements: List[Statement]
    findings: List[Finding]


# --------------------------------------------------------------------------- parsing

_BULLET = re.compile(r"^\s*(?:[-*+\u2022>]\s+|\d+[.)]\s+|#{1,6}\s+)")
_MARKUP = re.compile(r"[*`]+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_CLAUSE = re.compile(
    r";\s*"
    r"|,?\s+but\s+"
    r"|,?\s+however,?\s+"
    r"|,?\s+and\s+(?=(?:always|never|must|do not|don't|should|avoid)\b)",
    re.IGNORECASE,
)


def parse_prompt(text: str) -> List[Statement]:
    """Split a prompt into clauses. Skips code fences, HTML comments and ignored lines."""
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    statements: List[Statement] = []
    in_fence = False
    for number, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        if IGNORE_MARKER in stripped.lower():
            continue
        if stripped.startswith("<!--") and stripped.endswith("-->"):
            continue
        body = _MARKUP.sub("", _BULLET.sub("", raw)).strip()
        for sentence in _SENTENCE.split(body):
            for clause in _CLAUSE.split(sentence):
                clause = clause.strip(" \t.,:")
                if len(clause) >= 3:
                    statements.append(Statement(number, clause))
    return statements


# --------------------------------------------------------------------------- term matching

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    """
    the and for with from that this these those you your yours our they their them his her its
    are was were been being have has had does did doing done not any all each every some only just
    also very more most than then such can will would could may might shall must should always
    never avoid ensure sure dont don doesn didn won cannot use using used make makes making get
    gets give gives provide provides keep keeps user users assistant response responses answer
    answers reply replies message messages output outputs when where which who whom what how
    """.split()
)
_SYNONYMS = {
    "brief": "concise", "short": "concise", "succinct": "concise", "terse": "concise",
    "long": "detailed", "lengthy": "detailed", "verbose": "detailed", "thorough": "detailed",
    "comprehensive": "detailed", "elaborate": "detailed",
    "reveal": "disclose", "share": "disclose", "expose": "disclose", "leak": "disclose",
    "citation": "cite", "citations": "cite", "reference": "cite", "references": "cite",
    "apologise": "apologize", "apologies": "apologize", "apology": "apologize",
    "sorry": "apologize",
    "emoticon": "emoji", "emoticons": "emoji",
    "swear": "profanity", "curse": "profanity",
}


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            word = word[: -len(suffix)]
            break
    if len(word) > 3 and word.endswith("e"):
        word = word[:-1]
    return word


def term_map(text: str) -> Dict[str, str]:
    """Map stem -> the word as written, for the meaningful words in `text`."""
    terms: Dict[str, str] = {}
    for raw in _TOKEN.findall(text.lower()):
        if raw in _STOP or len(raw) < 3 or raw.isdigit():
            continue
        terms.setdefault(_stem(_SYNONYMS.get(raw, raw)), raw)
    return terms


# --------------------------------------------------------------------------- shared patterns

_NEG = re.compile(
    r"\b(never|must not|mustn't|do not|don't|should not|shouldn't|cannot|can't|can not|avoid"
    r"|refrain from|under no circumstances|not allowed to|forbidden to|prohibited from)\b"
)
_POS = re.compile(
    r"\b(always|must|should|need to|needs to|have to|make sure|ensure|be sure to|required to)\b"
)
_COND = re.compile(
    r"\b(if|when|whenever|unless|once|in case|except|otherwise|while|provided that|as long as|other than|apart from|aside from|besides)\b"
)
_LEADING_NO = re.compile(r"^no\s+(?!more\b|fewer\b|less\b|longer\b|later\b|earlier\b|than\b)")
_HIGH_WORDS = {
    "always", "never", "must", "must not", "mustn't", "cannot", "can't", "can not",
    "under no circumstances", "do not", "don't", "forbidden to", "prohibited from",
    "not allowed to", "no",
}


def _ordered(a: Statement, b: Statement) -> Tuple[Statement, Statement]:
    return (a, b) if (a.line, a.text) <= (b.line, b.text) else (b, a)


def _nearest_pairs(
    group_a: Sequence[Statement], group_b: Sequence[Statement]
) -> Set[Tuple[Statement, Statement]]:
    """Pair every statement with the closest statement of the other group (keeps reports short)."""
    pairs: Set[Tuple[Statement, Statement]] = set()
    for source, targets in ((group_a, group_b), (group_b, group_a)):
        for item in source:
            candidates = [t for t in targets if t != item]
            if candidates:
                nearest = min(candidates, key=lambda t: (abs(t.line - item.line), t.line))
                pairs.add(_ordered(item, nearest))
    return pairs


# --------------------------------------------------------------------------- always vs never


@dataclass
class _Directive:
    statement: Statement
    polarity: str  # "do" or "dont"
    strength: str  # "high" or "medium"
    terms: Dict[str, str]


def _directive(statement: Statement) -> Optional[_Directive]:
    low = statement.low
    if _COND.search(low):
        return None
    neg = _NEG.search(low)
    if neg:
        polarity, word, rest = "dont", neg.group(1), low[neg.end():]
    else:
        pos = _POS.search(low)
        if pos:
            polarity, word, rest = "do", pos.group(1), low[pos.end():]
        else:
            lead = _LEADING_NO.match(low)
            if not lead:
                return None
            polarity, word, rest = "dont", "no", low[lead.end():]
    terms = term_map(rest)
    if not terms:
        return None
    strength = "high" if word in _HIGH_WORDS else "medium"
    return _Directive(statement, polarity, strength, terms)


def detect_always_vs_never(statements: Sequence[Statement]) -> List[Finding]:
    directives = [d for d in (_directive(s) for s in statements) if d]
    required = [d for d in directives if d.polarity == "do"]
    forbidden = [d for d in directives if d.polarity == "dont"]
    findings: List[Finding] = []
    for a in required:
        for b in forbidden:
            shared = set(a.terms) & set(b.terms)
            if not shared:
                continue
            if len(shared) / min(len(a.terms), len(b.terms)) < 0.6:
                continue
            severity = "high" if a.strength == b.strength == "high" else "medium"
            words = ", ".join(sorted({a.terms[t] for t in shared}))
            first, second = _ordered(a.statement, b.statement)
            findings.append(
                Finding(
                    "always-vs-never",
                    severity,
                    f"One rule requires this and another forbids it (shared: {words}).",
                    first,
                    second,
                )
            )
    return findings


# --------------------------------------------------------------------------- numeric limits

_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "fifty": 50,
}
_NUM = r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|fifty)"
_UNIT = (
    r"(words?|sentences?|paragraphs?|lines?|bullet points?|bullets?|characters?|chars?|tokens?"
    r"|items?|options?|examples?|steps?|points?|questions?|suggestions?|links?|emojis?)"
)
_AMOUNT = _NUM + r"[- ]?" + _UNIT + r"\b"
_UNIT_ALIASES = {"bullet point": "bullet", "char": "character"}

_MAX_PATTERNS = [
    re.compile(
        r"\b(?:at most|no more than|a maximum of|maximum of|maximum|max|up to|under|fewer than"
        r"|less than|within|exceed(?:ing)?|no longer than|limited to|limit to|capped at|below)"
        r"\s*:?\s*" + _AMOUNT
    ),
    re.compile(r"\bkeep(?:\s+\w+){0,3}?\s+to\s+" + _AMOUNT),
    re.compile(r"\b" + _AMOUNT + r"\s+(?:or fewer|or less|or under|max|maximum|limit|cap)\b"),
]
_MIN_PATTERNS = [
    re.compile(
        r"\b(?:at least|no fewer than|no less than|a minimum of|minimum of|minimum|min"
        r"|more than|longer than)\s*:?\s*" + _AMOUNT
    ),
    re.compile(r"\b" + _AMOUNT + r"\s+(?:or more|or longer|minimum|min)\b"),
]
_EXACT_PATTERN = re.compile(r"\bexactly\s+" + _AMOUNT)
_ONE_PATTERN = re.compile(r"\b(?:a single|just one|only one|one|1)[- ](sentence|word|line|paragraph)\b")


@dataclass(frozen=True)
class _Limit:
    kind: str  # "max", "min" or "exact"
    value: int
    unit: str
    statement: Statement

    def describe(self) -> str:
        word = {"max": "at most", "min": "at least", "exact": "exactly"}[self.kind]
        return f"{word} {self.value} {self.unit}{'' if self.value == 1 else 's'}"


def _unit(raw: str) -> str:
    unit = raw.lower().rstrip("s")
    return _UNIT_ALIASES.get(unit, unit)


def _value(raw: str) -> int:
    return int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]


def _limits(statement: Statement) -> List[_Limit]:
    low = statement.low
    if _COND.search(low):
        return []
    found: Set[_Limit] = set()
    for kind, patterns in (("max", _MAX_PATTERNS), ("min", _MIN_PATTERNS), ("exact", [_EXACT_PATTERN])):
        for pattern in patterns:
            for match in pattern.finditer(low):
                found.add(_Limit(kind, _value(match.group(1)), _unit(match.group(2)), statement))
    if not found:
        for match in _ONE_PATTERN.finditer(low):
            found.add(_Limit("max", 1, _unit(match.group(1)), statement))
    return sorted(found, key=lambda l: (l.kind, l.value, l.unit))


def _limit_conflict(a: _Limit, b: _Limit) -> Optional[Tuple[str, str]]:
    if a.unit != b.unit:
        return None
    kinds = {a.kind, b.kind}
    if kinds == {"max", "min"}:
        mx, mn = (a, b) if a.kind == "max" else (b, a)
        if mn.value > mx.value:
            return "high", f"Floor and ceiling collide: {mn.describe()} but {mx.describe()}."
    elif kinds == {"exact", "max"}:
        ex, mx = (a, b) if a.kind == "exact" else (b, a)
        if ex.value > mx.value:
            return "high", f"{ex.describe().capitalize()} cannot fit under {mx.describe()}."
    elif kinds == {"exact", "min"}:
        ex, mn = (a, b) if a.kind == "exact" else (b, a)
        if ex.value < mn.value:
            return "high", f"{ex.describe().capitalize()} cannot satisfy {mn.describe()}."
    elif a.kind == b.kind == "exact" and a.value != b.value:
        return "high", f"Two exact sizes for the same thing: {a.describe()} and {b.describe()}."
    elif a.kind == b.kind and a.kind in ("max", "min") and a.value != b.value:
        return (
            "low",
            f"Two different limits ({a.describe()} and {b.describe()}); the stricter one wins "
            "unless they cover different things.",
        )
    return None


def detect_limits(statements: Sequence[Statement]) -> List[Finding]:
    limits = [limit for s in statements for limit in _limits(s)]
    findings: List[Finding] = []
    for i, a in enumerate(limits):
        for b in limits[i + 1:]:
            if a.statement == b.statement:
                continue
            conflict = _limit_conflict(a, b)
            if conflict:
                first, second = _ordered(a.statement, b.statement)
                findings.append(Finding("limits", conflict[0], conflict[1], first, second))
    return findings


# --------------------------------------------------------------------------- output format

_FORMATS = {
    "json": r"json",
    "xml": r"xml",
    "yaml": r"ya?ml",
    "markdown": r"markdown",
    "plain text": r"plain[- ]?text",
    "html": r"html",
    "csv": r"csv",
    "table": r"tables?",
}
_FORMAT_VERB = re.compile(
    r"\b(respond|reply|answer|output|return|format|write|use|produce|emit|provide|present"
    r"|render|include|structure|give|send|speak|wrap)\w*\b"
)
_EXCLUSIVE = r"(?:only|exclusively|strictly|solely)"


def _formats_in(low: str) -> Set[str]:
    return {name for name, pat in _FORMATS.items() if re.search(r"\b" + pat + r"\b", low)}


def _exclusive_formats(low: str) -> Set[str]:
    found: Set[str] = set()
    for name, pat in _FORMATS.items():
        before = re.search(_EXCLUSIVE + r"\s+(?:\w+\s+){0,2}" + r"\b" + pat + r"\b", low)
        after = re.search(
            r"\b" + pat + r"\s+" + _EXCLUSIVE + r"\b(?!\s+(?:for|when|in|if|inside|within|on)\b)", low
        )
        if before or after:
            found.add(name)
    return found


def detect_output_format(statements: Sequence[Statement]) -> List[Finding]:
    exclusive: List[Tuple[Statement, Set[str]]] = []
    others: List[Tuple[Statement, Set[str]]] = []
    for s in statements:
        low = s.low
        if _COND.search(low) or _NEG.search(low) or not _FORMAT_VERB.search(low):
            continue
        formats = _formats_in(low)
        if not formats:
            continue
        only = _exclusive_formats(low)
        if only:
            exclusive.append((s, only))
        others.append((s, formats))

    findings: List[Finding] = []
    for ex_stmt, ex_formats in exclusive:
        for other_stmt, other_formats in others:
            if other_stmt == ex_stmt:
                continue
            clash = other_formats - ex_formats
            if not clash:
                continue
            both_exclusive = any(other_stmt == s for s, _ in exclusive)
            first, second = _ordered(ex_stmt, other_stmt)
            findings.append(
                Finding(
                    "output-format",
                    "high" if both_exclusive else "medium",
                    f"One rule allows only {', '.join(sorted(ex_formats))}; "
                    f"another asks for {', '.join(sorted(clash))}.",
                    first,
                    second,
                )
            )
    return findings


# --------------------------------------------------------------------------- language

_LANGUAGES = (
    "english", "spanish", "french", "german", "italian", "portuguese", "chinese", "japanese",
    "korean", "arabic", "hindi", "russian", "dutch", "turkish", "polish", "vietnamese",
)
_LANG = re.compile(r"\b(" + "|".join(_LANGUAGES) + r")\b")
_LANG_VERB = re.compile(r"\b(respond|reply|answer|write|speak|communicate|output|converse)\w*\b")
_LANG_STRICT = re.compile(r"\b(only|always|exclusively|strictly|solely)\b")
_MATCH_LANG = re.compile(
    r"\b(?:user|users|customer|customers|their|same|client|clients)(?:'s|s')?\s+"
    r"(?:own |preferred |native )?language\b"
    r"|\blanguage (?:the|that) (?:user|customer|client)\b"
)


def detect_language(statements: Sequence[Statement]) -> List[Finding]:
    fixed: List[Tuple[Statement, str, bool]] = []
    matching: List[Statement] = []
    for s in statements:
        low = s.low
        if _COND.search(low) or _NEG.search(low):
            continue
        if _MATCH_LANG.search(low):
            matching.append(s)
            continue
        langs = set(_LANG.findall(low))
        if len(langs) == 1 and _LANG_VERB.search(low):
            fixed.append((s, next(iter(langs)), bool(_LANG_STRICT.search(low))))

    findings: List[Finding] = []
    for i, (a, lang_a, strict_a) in enumerate(fixed):
        for b, lang_b, strict_b in fixed[i + 1:]:
            if lang_a != lang_b:
                first, second = _ordered(a, b)
                findings.append(
                    Finding(
                        "language",
                        "high" if (strict_a or strict_b) else "medium",
                        f"Two different reply languages: {lang_a} and {lang_b}.",
                        first,
                        second,
                    )
                )
        for m in matching:
            first, second = _ordered(a, m)
            findings.append(
                Finding(
                    "language",
                    "high" if strict_a else "medium",
                    f"A fixed reply language ({lang_a}) and a rule to match the user's language.",
                    first,
                    second,
                )
            )
    return findings


# --------------------------------------------------------------------------- tone

_FORMAL = re.compile(r"\b(formal|formally|professional|professionally|businesslike|corporate|polished)\b")
_CASUAL = re.compile(
    r"\b(casual|casually|informal|playful|slang|relaxed|chatty|laid-back|colloquial|conversational)\b"
)
_WEAK_CASUAL = {"conversational", "relaxed"}


def _tone(statement: Statement) -> Optional[Tuple[str, bool]]:
    """Return (tone, is_weak) or None. A negation flips the tone ('avoid slang')."""
    low = statement.low
    if _COND.search(low):
        return None
    formal = _FORMAL.findall(low)
    casual = _CASUAL.findall(low)
    if bool(formal) == bool(casual):
        return None
    tone = "formal" if formal else "casual"
    weak = tone == "casual" and set(casual) <= _WEAK_CASUAL
    if _NEG.search(low):
        return ("casual" if tone == "formal" else "formal"), False
    return tone, weak


def detect_tone(statements: Sequence[Statement]) -> List[Finding]:
    formal: List[Statement] = []
    casual: List[Statement] = []
    weak: Set[Statement] = set()
    for s in statements:
        result = _tone(s)
        if not result:
            continue
        (formal if result[0] == "formal" else casual).append(s)
        if result[1]:
            weak.add(s)
    findings: List[Finding] = []
    for first, second in sorted(_nearest_pairs(formal, casual), key=lambda p: (p[0].line, p[1].line)):
        mild = first in weak or second in weak
        findings.append(
            Finding(
                "tone",
                "low" if mild else "medium",
                "One rule asks for a formal tone and another for a casual one.",
                first,
                second,
            )
        )
    return findings


# --------------------------------------------------------------------------- length vs depth

_CONCISE = re.compile(
    r"\b(concise|concisely|brief|briefly|short|succinct|succinctly|terse|to the point)\b"
    r"|\b(?:a single|just one|only one|one|1)[- ](?:sentence|line|word)\b"
)
_DETAILED = re.compile(
    r"\b(detailed|in[- ]depth|thorough|thoroughly|comprehensive|comprehensively|exhaustive"
    r"|elaborate|verbose|lengthy)\b"
    r"|\bin detail\b"
    r"|\bexplain (?:your|the|its|each) (?:reasoning|thinking|logic)\b"
    r"|\bstep[- ]by[- ]step\b"
    r"|\bshow your (?:work|reasoning|thinking)\b"
    r"|\bwalk (?:them |the user )?through\b"
)


def _depth(statement: Statement) -> Optional[str]:
    low = statement.low
    if _COND.search(low):
        return None
    concise, detailed = bool(_CONCISE.search(low)), bool(_DETAILED.search(low))
    if concise == detailed:
        return None
    kind = "concise" if concise else "detailed"
    if _NEG.search(low):
        kind = "detailed" if kind == "concise" else "concise"
    return kind


def detect_length_style(statements: Sequence[Statement]) -> List[Finding]:
    concise = [s for s in statements if _depth(s) == "concise"]
    detailed = [s for s in statements if _depth(s) == "detailed"]
    findings: List[Finding] = []
    for first, second in sorted(_nearest_pairs(concise, detailed), key=lambda p: (p[0].line, p[1].line)):
        findings.append(
            Finding(
                "length-style",
                "medium",
                "One rule pushes for short answers and another for detailed, step-by-step ones.",
                first,
                second,
            )
        )
    return findings


# --------------------------------------------------------------------------- entry point

DETECTORS: Tuple[Callable[[Sequence[Statement]], List[Finding]], ...] = (
    detect_always_vs_never,
    detect_limits,
    detect_output_format,
    detect_language,
    detect_tone,
    detect_length_style,
)


def analyze(text: str) -> Report:
    """Scan a prompt and return its statements plus every conflict found, worst first."""
    statements = parse_prompt(text)
    findings: List[Finding] = []
    seen: Set[Tuple[str, Statement, Statement]] = set()
    for detector in DETECTORS:
        for finding in detector(statements):
            key = (finding.kind, finding.first, finding.second)
            if key not in seen:
                seen.add(key)
                findings.append(finding)
    findings.sort(
        key=lambda f: (SEVERITY_RANK[f.severity], f.first.line, f.second.line, f.kind)
    )
    return Report(statements, findings)
