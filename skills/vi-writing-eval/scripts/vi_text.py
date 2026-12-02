"""Vietnamese text helpers for mechanical scoring.

Word counts follow the benchmark's rule: one whitespace-separated token is one
word, which is also one syllable in these prompts. Rhyme keys are only used for
lục bát, where the vần is the syllable from its main vowel to the end, with
thanh stripped and the medial glide o/u ignored.
"""

from __future__ import annotations

import re
import unicodedata

_CORE = re.compile(r"[0-9A-Za-zÀ-ỹ]+")

# Thanh bằng is ngang or huyền. Thanh trắc is sắc, hỏi, ngã, or nặng.
_BANG = set("aàăằâầeèêềiìoòôồơờuùưừyỳ")
_TRAC = set("áắấéếíóốớúứýảẳẩẻểỉỏổởủửỷãẵẫẽễĩõỗỡũữỹạặậẹệịọộợụựỵ")

_FOLD = {}
for _bare, _marked in {
    "a": "aàáảãạ",
    "ă": "ăằắẳẵặ",
    "â": "âầấẩẫậ",
    "e": "eèéẻẽẹ",
    "ê": "êềếểễệ",
    "i": "iìíỉĩị",
    "o": "oòóỏõọ",
    "ô": "ôồốổỗộ",
    "ơ": "ơờớởỡợ",
    "u": "uùúủũụ",
    "ư": "ưừứửữự",
    "y": "yỳýỷỹỵ",
}.items():
    for _ch in _marked:
        _FOLD[_ch] = _bare

_VOWELS = set("aăâeêioôơuưy")
# Longest onset first so "ngh" wins over "ng" and "gi" is tried before "g".
_ONSETS = (
    "ngh",
    "ng",
    "nh",
    "gh",
    "gi",
    "kh",
    "ph",
    "qu",
    "th",
    "tr",
    "ch",
    "b",
    "c",
    "d",
    "đ",
    "g",
    "h",
    "k",
    "l",
    "m",
    "n",
    "p",
    "r",
    "s",
    "t",
    "v",
    "x",
)

_EMOJI = re.compile("[" "\U0001F300-\U0001FAFF" "\U00002600-\U000027BF" "\U0001F1E6-\U0001F1FF" "]")


def collapse(text: str) -> str:
    """NFC, then one space where any run of whitespace was."""
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", text).strip()


def evidence_in(quote: str, completion: str) -> bool:
    """True when the quote is a non-empty span of the completion.

    Line breaks and repeated spaces are ignored so a judge can quote a poem
    that the model wrapped with trailing double spaces.
    """
    needle = collapse(quote)
    if not needle:
        return False
    return needle in collapse(completion)


def words(text: str) -> list[str]:
    return [w for w in re.split(r"\s+", (text or "").strip()) if w]


def word_count(text: str) -> int:
    return len(words(text))


def syllable_core(token: str) -> str:
    token = unicodedata.normalize("NFC", token or "")
    parts = _CORE.findall(token)
    return parts[0] if parts else ""


def tokens(text: str) -> list[str]:
    """Lowercased syllable cores, in order. Punctuation is not its own token."""
    cores = []
    for word in words(text):
        core = syllable_core(word).lower()
        if core:
            cores.append(core)
    return cores


def contains_phrase(text: str, phrase: str) -> bool:
    gram = tokens(phrase)
    if not gram:
        return False
    found = tokens(text)
    n = len(gram)
    return any(found[i : i + n] == gram for i in range(len(found) - n + 1))


def phrase_count(text: str, phrase: str) -> int:
    gram = tokens(phrase)
    if not gram:
        return 0
    found = tokens(text)
    n = len(gram)
    return sum(1 for i in range(len(found) - n + 1) if found[i : i + n] == gram)


def split_sentences(text: str) -> list[str]:
    raw = re.split(r"[.!?…]+(?:\s+|\Z)", (text or "").strip())
    return [part.strip() for part in raw if part.strip()]


def paragraphs(text: str) -> list[str]:
    """Blank-line-separated blocks. A single line break stays inside a paragraph."""
    parts = re.split(r"\n\s*\n", (text or "").strip())
    return [part.strip() for part in parts if part.strip()]


def has_emoji(text: str) -> bool:
    return _EMOJI.search(text or "") is not None


def tone_class(token: str) -> str:
    """Return 'bang', 'trac', or 'unknown' for one syllable."""
    core = syllable_core(token).lower()
    saw_vowel = False
    for ch in core:
        if ch in _TRAC:
            return "trac"
        if ch in _BANG:
            saw_vowel = True
    return "bang" if saw_vowel else "unknown"


def fold_tone(text: str) -> str:
    folded = []
    for ch in unicodedata.normalize("NFC", text or "").lower():
        folded.append(_FOLD.get(ch, ch))
    return "".join(folded)


def rhyme_key(token: str) -> str:
    """Vần of one syllable: main vowel through the coda, thanh removed.

    A leading o/u glide is dropped, so 'hoa' rhymes with 'ta'. y and i match.
    """
    core = fold_tone(syllable_core(token))
    if not core:
        return ""
    rest = core
    for onset in _ONSETS:
        if rest.startswith(onset):
            tail = rest[len(onset) :]
            if any(ch in _VOWELS for ch in tail):
                rest = tail
                break
    if len(rest) >= 2 and rest[0] in "ou" and rest[1] in _VOWELS:
        rest = rest[1:]
    return rest.replace("y", "i")


def rhymes(left: str, right: str) -> bool:
    key_left = rhyme_key(left)
    key_right = rhyme_key(right)
    return bool(key_left) and key_left == key_right


def is_poem_title(line: str) -> bool:
    """A label in front of a poem is not a verse line."""
    line = line.strip()
    if re.match(r"^#{1,6}\s+\S", line):
        return True
    if re.fullmatch(r"\*\*[^*]+\*\*", line):
        return True
    if re.match(r"^(tiêu đề|bài thơ)\s*:", line, re.IGNORECASE):
        return True
    return False


def verse_lines(completion: str) -> list[str]:
    lines = [line.strip() for line in (completion or "").splitlines() if line.strip()]
    if len(lines) >= 2 and is_poem_title(lines[0]):
        return lines[1:]
    return lines


def email_body(completion: str) -> tuple[bool, bool, str]:
    """Return (has_subject, has_salutation, body).

    A block of three or more lines is not a subject line. The subject has to be
    labeled, and the salutation has to be a greeting. A 'Nội dung:' label is
    removed before the body is counted, so it does not become an extra sentence.
    """
    lines = [line.strip() for line in (completion or "").splitlines() if line.strip()]
    subject_re = re.compile(r"^(tiêu đề|subject)\s*:", re.IGNORECASE)
    label_re = re.compile(r"^(tiêu đề|subject|lời chào|nội dung)\s*:\s*", re.IGNORECASE)
    salutation_re = re.compile(r"(kính gửi|thân gửi|xin chào|chào\s+\S|dear\b)", re.IGNORECASE)
    has_subject = any(subject_re.match(line) for line in lines)
    has_salutation = False
    body_parts: list[str] = []
    for line in lines:
        match = label_re.match(line)
        label = match.group(1).lower() if match else ""
        rest = label_re.sub("", line, count=1).strip() if match else line
        if salutation_re.search(rest):
            has_salutation = True
        if label in ("tiêu đề", "subject"):
            continue
        if label == "lời chào" and not re.search(r"[.!?…]", rest):
            continue
        if salutation_re.search(rest) and not re.search(r"[.!?…]", rest):
            continue
        if label == "nội dung":
            if rest:
                body_parts.append(rest)
            continue
        body_parts.append(rest)
    return has_subject, has_salutation, "\n".join(body_parts).strip()


def dialogue_turns(completion: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Return (turns, stray lines). A stray line is text outside a labeled turn."""
    speaker_re = re.compile(r"^(Khách|Chủ quán)\s*:\s*(.*)$")
    turns: list[tuple[str, str]] = []
    stray: list[str] = []
    speaker: str | None = None
    buffer: list[str] = []
    for raw in (completion or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        match = speaker_re.match(line)
        if match:
            if speaker is not None:
                turns.append((speaker, " ".join(part for part in buffer if part).strip()))
            speaker = match.group(1)
            buffer = [match.group(2).strip()]
            continue
        if speaker is None:
            stray.append(line)
        else:
            buffer.append(line)
    if speaker is not None:
        turns.append((speaker, " ".join(part for part in buffer if part).strip()))
    return turns, stray
