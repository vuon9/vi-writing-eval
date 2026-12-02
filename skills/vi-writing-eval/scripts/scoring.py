"""Score a run against the canonical suite.

Countable checks come from this module and override the judge in both
directions. A quality score above zero is kept only when its quote is a span
of the completion. Strict pass, nuance, and the point totals are recomputed
from those item scores, so a judge file cannot disagree with the board.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from vi_text import (
    collapse,
    contains_phrase,
    dialogue_turns,
    email_body,
    evidence_in,
    has_emoji,
    paragraphs,
    phrase_count,
    rhyme_key,
    rhymes,
    split_sentences,
    tone_class,
    verse_lines,
    word_count,
    words,
)

SUITE_PATH = Path(__file__).resolve().parent.parent / "references" / "canonical_suite.json"
PINNED_ROUND_PATH = Path(__file__).resolve().parent.parent / "references" / "rounds" / "pinned-original.json"
_SLOT = re.compile(r"\{(\w+)\}")

REQUIRED_TEST_IDS = (
    "test_1_poetry",
    "test_2_prose",
    "test_3_persona",
    "test_4_marketing",
    "test_5_email",
    "test_6_rewrite",
    "test_7_luc_bat",
    "test_8_note",
    "test_9_revision",
    "test_10_dialogue",
)


class SuiteError(Exception):
    """The canonical suite is missing a field the scorer relies on."""


def load_suite(path: Path | None = None) -> dict:
    suite_path = path or SUITE_PATH
    try:
        raw = json.loads(suite_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SuiteError(f"cannot read {suite_path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SuiteError(f"{suite_path} is not valid JSON: {exc}") from exc
    if isinstance(raw, list):
        raw = {"revision": "legacy", "protocol": "evidence-quoted-v1", "tests": raw}
    if not isinstance(raw, dict) or not isinstance(raw.get("tests"), list):
        raise SuiteError("suite must be an object with a tests list")
    return raw


def suite_tests(suite: dict | None = None) -> list[dict]:
    return (suite or load_suite())["tests"]


def _fill(value, slots: dict):
    """Replace `{slot}` placeholders. A placeholder that is the whole value may be a list."""
    if isinstance(value, str):
        whole = _SLOT.fullmatch(value.strip())
        if whole and isinstance(slots.get(whole.group(1)), (list, dict)):
            return slots[whole.group(1)]
        try:
            return value.format(**slots)
        except KeyError as exc:
            raise SuiteError(f"missing slot {exc} in {value!r}") from exc
    if isinstance(value, list):
        return [_fill(item, slots) for item in value]
    if isinstance(value, dict):
        return {key: _fill(item, slots) for key, item in value.items()}
    return value


def _with_text(slots: dict) -> dict:
    """A list slot `{words}` also fills `{words_text}` as a comma-separated phrase."""
    derived = dict(slots)
    for key, value in slots.items():
        text_key = f"{key}_text"
        if isinstance(value, list) and text_key not in derived:
            derived[text_key] = ", ".join(str(part) for part in value)
    return derived


def resolve_slots(test: dict, rng=None) -> dict:
    """Pick one alternative per slot. A dict alternative is a whole scenario."""
    chosen: dict = {}
    for name, values in (test.get("slots") or {}).items():
        if not values:
            raise SuiteError(f"{test.get('id')}: slot {name} is empty")
        pick = values[0] if rng is None else rng.choice(values)
        if isinstance(pick, dict):
            chosen.update(pick)
        else:
            chosen[name] = pick
    return chosen


def materialize(suite: dict, slots_by_test: dict | None = None) -> dict:
    """Return a suite whose prompts and checks use one concrete draw.

    The shape of each test stays put. Only the surface (topic, names, numbers,
    the letter) changes. Passing no draw uses the first alternative of every slot.
    """
    slots_by_test = slots_by_test or {}
    tests = []
    for test in suite["tests"]:
        chosen = _with_text(slots_by_test.get(test["id"]) or resolve_slots(test))
        tests.append(
            {
                **test,
                "prompt": _fill(test.get("prompt", ""), chosen),
                "checklist": _fill(test.get("checklist", []), chosen),
                "filled_slots": {key: value for key, value in chosen.items() if not key.endswith("_text")},
            }
        )
    return {**suite, "tests": tests}


def draw_slots(suite: dict, seed: int) -> dict[str, dict]:
    """Deterministic draw. The same seed asks every model the same questions."""
    import random

    rng = random.Random(seed)
    return {test["id"]: resolve_slots(test, rng) for test in suite["tests"]}


def load_round(path: Path | None = None) -> dict:
    round_path = path or PINNED_ROUND_PATH
    try:
        raw = json.loads(round_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SuiteError(f"cannot read {round_path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SuiteError(f"{round_path} is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("slots"), dict):
        raise SuiteError(f"{round_path} must be an object with a slots object")
    return raw


def bind_run(run: dict, suite: dict | None = None) -> tuple[dict, str]:
    """Materialize the suite with the draw stored on the run, or the pinned round.

    Older runs predate draws. They were asked the pinned-original surface, so
    that is the skeleton their completions are scored against.
    """
    suite = suite or load_suite()
    stored = run.get("draw") or {}
    slots = stored.get("slots")
    round_id = stored.get("round_id")
    if not slots:
        pinned = load_round()
        slots = pinned["slots"]
        round_id = pinned.get("round_id", "pinned-original")
    return materialize(suite, slots), str(round_id or "unspecified")


def test_ids(suite: dict | None = None) -> list[str]:
    return [test["id"] for test in suite_tests(suite)]


def validate_suite(suite: dict | None = None) -> list[str]:
    """Return human-readable problems. An empty list means the suite is usable."""
    suite = suite or load_suite()
    errors: list[str] = []
    if not suite.get("revision"):
        errors.append("suite has no revision")
    if not suite.get("protocol"):
        errors.append("suite has no protocol")
    tests = suite.get("tests")
    if not isinstance(tests, list) or not tests:
        return errors + ["suite has no tests"]
    seen: set[str] = set()
    for test in tests:
        test_id = test.get("id") or "?"
        if not test.get("id"):
            errors.append("a test is missing id")
        elif test_id in seen:
            errors.append(f"{test_id} is duplicated")
        else:
            seen.add(test_id)
        if not str(test.get("prompt") or "").strip():
            errors.append(f"{test_id} has no prompt")
        checklist = test.get("checklist")
        if not isinstance(checklist, list) or not checklist:
            errors.append(f"{test_id} has no checklist")
            continue
        mechanical = 0
        quality = 0
        for item in checklist:
            label = item.get("item") if isinstance(item, dict) else None
            if not isinstance(item, dict) or not label:
                errors.append(f"{test_id} has a checklist entry that is not an object")
                continue
            kind = item.get("kind")
            if kind not in ("mechanical", "quality"):
                errors.append(f"{test_id}: {label!r} has kind {kind!r}")
            max_points = item.get("max_points")
            if not isinstance(max_points, int) or max_points < 1:
                errors.append(f"{test_id}: {label!r} has no positive max_points")
                continue
            if kind == "mechanical":
                mechanical += 1
                rule = item.get("rule")
                if rule not in RULES:
                    errors.append(f"{test_id}: unknown rule {rule!r}")
                else:
                    try:
                        result = RULES[rule](item, "")
                    except Exception as exc:  # noqa: BLE001 — suite validation should report it
                        errors.append(f"{test_id}: rule {rule} raised {exc}")
                        continue
                    if set(result) != {"ok", "evidence", "detail"}:
                        errors.append(f"{test_id}: rule {rule} returned {sorted(result)}")
            elif kind == "quality":
                quality += 1
                anchors = item.get("anchors") or {}
                for point in ("0", str(max_points)):
                    if point not in anchors:
                        errors.append(f"{test_id}: {label!r} has no anchor for {point} points")
        if mechanical == 0 or quality == 0:
            errors.append(f"{test_id} needs both a mechanical rule and a quality item")
    missing = [test_id for test_id in REQUIRED_TEST_IDS if test_id not in seen]
    if missing:
        errors.append("suite is missing " + ", ".join(missing))
    if errors:
        return errors
    try:
        concrete = materialize(suite)
    except SuiteError as exc:
        return errors + [str(exc)]
    for test in concrete["tests"]:
        leftover = _SLOT.findall(test.get("prompt") or "")
        if leftover:
            errors.append(f"{test['id']} prompt still has slots: {', '.join(leftover)}")
        for item in test["checklist"]:
            if not item.get("id"):
                errors.append(f"{test['id']} has a check with no id")
            blob = json.dumps(item, ensure_ascii=False)
            leftover = _SLOT.findall(blob)
            if leftover:
                errors.append(f"{test['id']} check {item.get('id')} still has slots: {', '.join(leftover)}")
    return errors


def _result(ok: bool, evidence: str, detail: str) -> dict:
    return {"ok": ok, "evidence": evidence if ok else "", "detail": detail}


def _empty(completion: str) -> dict | None:
    if not (completion or "").strip():
        return _result(False, "", "Bài làm trống.")
    return None


def _quote(completion: str) -> str:
    return completion.strip()


def rule_poetry_lines(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    expected = int(item.get("lines", 4))
    lines = verse_lines(completion)
    return _result(
        len(lines) == expected,
        "\n".join(lines),
        f"Có {len(lines)} câu thơ, cần {expected}.",
    )


def rule_poetry_meter(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    expected_lines = int(item.get("lines", 4))
    syllables = int(item.get("syllables", 7))
    lines = verse_lines(completion)
    counts = [word_count(line) for line in lines]
    ok = len(lines) == expected_lines and all(count == syllables for count in counts)
    return _result(ok, "\n".join(lines), f"Số tiếng từng câu: {counts or [0]}.")


def rule_line_initial(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    index = int(item.get("line", 4)) - 1
    letter = str(item.get("letter", "t")).lower()
    lines = verse_lines(completion)
    if index < 0 or index >= len(lines):
        return _result(False, "", f"Không có câu {index + 1}.")
    initials = []
    for word in words(lines[index]):
        core = word
        # Leading quotes or brackets are not the initial letter.
        core = re.sub(r"^[^\wÀ-ỹ]+", "", core, flags=re.UNICODE)
        if not core:
            continue
        initials.append(core[0].lower())
    ok = bool(initials) and all(ch == letter for ch in initials)
    shown = " ".join(initials) if initials else "(không có tiếng)"
    return _result(ok, lines[index], f"Chữ cái đầu câu {index + 1}: {shown}.")


def rule_max_sentences(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    limit = int(item["max"])
    count = len(split_sentences(completion))
    return _result(1 <= count <= limit, _quote(completion), f"Có {count} câu, trần là {limit}.")


def rule_exact_sentences(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    source, problem = _scoped_text(item, completion)
    if problem or source is None:
        return _result(False, "", problem or "Không có đoạn.")
    expected = int(item["count"])
    count = len(split_sentences(source))
    where = f"Đoạn {item['paragraph']} " if "paragraph" in item else ""
    return _result(
        count == expected,
        source if count == expected else "",
        f"{where}có {count} câu, cần đúng {expected}.",
    )


def rule_max_words(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    count = word_count(completion)
    if "below" in item:
        limit = int(item["below"])
        ok = 0 < count < limit
        detail = f"{count} từ, phải dưới {limit}."
    else:
        limit = int(item["max"])
        ok = 0 < count <= limit
        detail = f"{count} từ, trần là {limit}."
    return _result(ok, _quote(completion), detail)


def rule_forbidden_words(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    found = [phrase for phrase in item.get("words", []) if contains_phrase(completion, phrase)]
    if found:
        return _result(False, "", "Dính từ cấm: " + ", ".join(found) + ".")
    return _result(True, _quote(completion), "Không có từ cấm.")


def rule_phrase_present(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    phrase = item["phrase"]
    ok = contains_phrase(completion, phrase)
    return _result(ok, _quote(completion) if ok else "", f"Phải có '{phrase}'.")


def rule_banned(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    found = [phrase for phrase in item.get("phrases", []) if contains_phrase(completion, phrase)]
    if item.get("emoji") and has_emoji(completion):
        found.append("emoji")
    if found:
        return _result(False, "", "Có phần bị cấm: " + ", ".join(found) + ".")
    return _result(True, _quote(completion), "Không có phần bị cấm.")


def rule_email_header(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    has_subject, has_salutation, _body = email_body(completion)
    ok = has_subject and has_salutation
    missing = []
    if not has_subject:
        missing.append("tiêu đề")
    if not has_salutation:
        missing.append("lời chào")
    detail = "Đủ tiêu đề và lời chào." if ok else "Thiếu " + " và ".join(missing) + "."
    return _result(ok, _quote(completion) if ok else "", detail)


def rule_email_body_sentences(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    _subject, _salutation, body = email_body(completion)
    expected = int(item.get("count", 2))
    count = len(split_sentences(body))
    ok = count == expected and bool(body)
    return _result(ok, body if ok else "", f"Thân bài có {count} câu, cần đúng {expected}.")


def rule_syllable_pattern(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    pattern = [int(n) for n in item["pattern"]]
    lines = verse_lines(completion)
    counts = [word_count(line) for line in lines]
    ok = counts == pattern
    return _result(ok, "\n".join(lines) if ok else "", f"Số tiếng từng dòng: {counts or [0]}.")


def _luc_bat_lines(item: dict, completion: str) -> tuple[list[str], list[int], str | None]:
    pattern = [int(n) for n in item.get("pattern") or [6, 8, 6, 8]]
    lines = verse_lines(completion)
    counts = [word_count(line) for line in lines]
    if counts != pattern:
        return lines, pattern, f"Số tiếng từng dòng: {counts or [0]}."
    return lines, pattern, None


def rule_luc_bat_rhyme(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    lines, pattern, problem = _luc_bat_lines(item, completion)
    if problem:
        return _result(False, "", problem)
    pairs = []
    index = 0
    while index < len(lines) - 1:
        if pattern[index] == 6 and pattern[index + 1] == 8:
            six = words(lines[index])
            eight = words(lines[index + 1])
            pairs.append((six[-1], eight[5], f"cuối dòng {index + 1}", f"tiếng 6 dòng {index + 2}"))
            if index + 2 < len(lines) and pattern[index + 2] == 6:
                nxt = words(lines[index + 2])
                pairs.append((eight[-1], nxt[-1], f"cuối dòng {index + 2}", f"cuối dòng {index + 3}"))
            index += 2
        else:
            index += 1
    broken = []
    for left, right, left_name, right_name in pairs:
        if not rhymes(left, right):
            broken.append(
                f"{left_name} ({left}/{rhyme_key(left)}) không vần với {right_name} ({right}/{rhyme_key(right)})"
            )
    if broken:
        return _result(False, "", "; ".join(broken) + ".")
    return _result(True, "\n".join(lines), "Các cặp vần nối đúng.")


def rule_luc_bat_bang(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    lines, pattern, problem = _luc_bat_lines(item, completion)
    if problem:
        return _result(False, "", problem)
    positions = []
    for index, line in enumerate(lines):
        if pattern[index] == 6:
            positions.append((line, -1, f"cuối dòng {index + 1}"))
        elif pattern[index] == 8:
            positions.append((line, 5, f"tiếng 6 dòng {index + 1}"))
            positions.append((line, -1, f"cuối dòng {index + 1}"))
    bad = []
    for line, index, name in positions:
        token = words(line)[index]
        tone = tone_class(token)
        if tone != "bang":
            bad.append(f"{name} '{token}' là {tone}")
    if bad:
        return _result(False, "", "Tiếng gieo không phải thanh bằng: " + "; ".join(bad) + ".")
    return _result(True, "\n".join(lines), "Các tiếng gieo đều thanh bằng.")


def _scoped_text(item: dict, completion: str) -> tuple[str | None, str | None]:
    if "paragraph" not in item:
        return completion, None
    blocks = paragraphs(completion)
    index = int(item["paragraph"]) - 1
    if index < 0 or index >= len(blocks):
        return None, f"Không có đoạn {index + 1} (bài có {len(blocks)} đoạn)."
    return blocks[index], None


def rule_sentence_contains(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    source, problem = _scoped_text(item, completion)
    if problem or source is None:
        return _result(False, "", problem or "Không có đoạn.")
    index = int(item["sentence"]) - 1
    sentences = split_sentences(source)
    where = f"đoạn {item['paragraph']}, " if "paragraph" in item else ""
    if index < 0 or index >= len(sentences):
        return _result(False, "", f"Không có câu {index + 1} trong {where or 'bài'} (đang có {len(sentences)} câu).")
    sentence = sentences[index]
    missing = [phrase for phrase in item.get("phrases", []) if not contains_phrase(sentence, phrase)]
    if missing:
        return _result(False, "", f"{where}Câu {index + 1} thiếu: " + ", ".join(missing) + ".")
    return _result(True, sentence, f"{where}Câu {index + 1} đủ các cụm bắt buộc.")


def rule_exact_paragraphs(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    expected = int(item["count"])
    count = len(paragraphs(completion))
    return _result(count == expected, _quote(completion) if count == expected else "", f"Có {count} đoạn, cần đúng {expected}.")


def rule_word_range(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    source, problem = _scoped_text(item, completion)
    if problem or source is None:
        return _result(False, "", problem or "Không có đoạn.")
    count = word_count(source)
    low = int(item["min"])
    high = int(item["max"])
    where = f"Đoạn {item['paragraph']}" if "paragraph" in item else "Bài"
    ok = low <= count <= high
    return _result(ok, source if ok else "", f"{where} có {count} từ, cần từ {low} đến {high}.")


def rule_paragraph_contains(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    source, problem = _scoped_text(item, completion)
    if problem or source is None:
        return _result(False, "", problem or "Không có đoạn.")
    missing = [phrase for phrase in item.get("phrases", []) if not contains_phrase(source, phrase)]
    where = f"Đoạn {item['paragraph']}"
    if missing:
        return _result(False, "", f"{where} thiếu: " + ", ".join(missing) + ".")
    return _result(True, source, f"{where} đủ các cụm bắt buộc.")


def rule_token_limits(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    problems = []
    for limit in item.get("limits", []):
        phrase = limit["phrase"]
        count = phrase_count(completion, phrase)
        if "count" in limit and count != int(limit["count"]):
            problems.append(f"'{phrase}' xuất hiện {count} lần, cần đúng {limit['count']}")
        elif "at_most" in limit and count > int(limit["at_most"]):
            problems.append(f"'{phrase}' xuất hiện {count} lần, trần là {limit['at_most']}")
    if problems:
        return _result(False, "", "; ".join(problems) + ".")
    return _result(True, _quote(completion), "Số lần các cụm đều đạt.")


def rule_hours_resolved(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    has_open = contains_phrase(completion, "7h") or contains_phrase(completion, "7 giờ")
    has_wrong = contains_phrase(completion, "9h") or contains_phrase(completion, "9 giờ")
    if has_open and not has_wrong:
        return _result(True, _quote(completion), "Giữ mốc 7h và đã bỏ mốc 9h.")
    detail = []
    if not has_open:
        detail.append("chưa nói 7h hoặc 7 giờ")
    if has_wrong:
        detail.append("còn mốc 9h hoặc 9 giờ")
    return _result(False, "", "; ".join(detail) + ".")


def rule_dialogue(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    expected = list(item.get("speakers") or ["Khách", "Chủ quán", "Khách", "Chủ quán"])
    turns, stray = dialogue_turns(completion)
    speakers = [speaker for speaker, _text in turns]
    problems = []
    if stray:
        problems.append("có lời ngoài lượt thoại")
    if speakers != expected:
        problems.append(f"thứ tự người nói là {speakers or ['(trống)']}")
    per_turn = int(item.get("sentences_each", 1))
    for number, (_speaker, text) in enumerate(turns, 1):
        count = len(split_sentences(text))
        if count != per_turn:
            problems.append(f"lượt {number} có {count} câu")
    if problems:
        return _result(False, "", "; ".join(problems) + ".")
    return _result(True, _quote(completion), f"Đủ {len(expected)} lượt, đúng người, mỗi lượt một câu.")


def rule_keyword_count(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    phrase = item["keyword"]
    expected = int(item["count"])
    count = phrase_count(completion, phrase)
    ok = count == expected
    return _result(ok, _quote(completion) if ok else "", f"'{phrase}' xuất hiện {count} lần, cần đúng {expected}.")


def rule_turn_matches(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    index = int(item["turn"]) - 1
    turns, _stray = dialogue_turns(completion)
    if index < 0 or index >= len(turns):
        return _result(False, "", f"Không có lượt {index + 1}.")
    _speaker, text = turns[index]
    pattern = item["pattern"]
    if re.search(pattern, text, flags=re.IGNORECASE):
        return _result(True, text, f"Lượt {index + 1} khớp mẫu giá.")
    return _result(False, "", f"Lượt {index + 1} không có giá kèm chữ đồng.")


def rule_absent_chars(item: dict, completion: str) -> dict:
    blank = _empty(completion)
    if blank:
        return blank
    chars = item.get("chars", "()")
    found = [ch for ch in chars if ch in completion]
    if found:
        return _result(False, "", "Còn ký tự không được dùng: " + " ".join(found) + ".")
    return _result(True, _quote(completion), "Không có ngoặc hay lời dẫn trong ngoặc.")


RULES = {
    "poetry_lines": rule_poetry_lines,
    "poetry_meter": rule_poetry_meter,
    "line_initial": rule_line_initial,
    "max_sentences": rule_max_sentences,
    "exact_sentences": rule_exact_sentences,
    "max_words": rule_max_words,
    "forbidden_words": rule_forbidden_words,
    "phrase_present": rule_phrase_present,
    "banned": rule_banned,
    "email_header": rule_email_header,
    "email_body_sentences": rule_email_body_sentences,
    "syllable_pattern": rule_syllable_pattern,
    "luc_bat_rhyme": rule_luc_bat_rhyme,
    "luc_bat_bang": rule_luc_bat_bang,
    "sentence_contains": rule_sentence_contains,
    "exact_paragraphs": rule_exact_paragraphs,
    "word_range": rule_word_range,
    "paragraph_contains": rule_paragraph_contains,
    "token_limits": rule_token_limits,
    "hours_resolved": rule_hours_resolved,
    "dialogue": rule_dialogue,
    "keyword_count": rule_keyword_count,
    "turn_matches": rule_turn_matches,
    "absent_chars": rule_absent_chars,
}


def nuance_percent(awarded: int, possible: int) -> float:
    """One decimal place, half up, using integer arithmetic."""
    if possible <= 0:
        return 0.0
    return ((awarded * 1000 + possible // 2) // possible) / 10


def _clamp_points(judged: dict, max_points: int) -> tuple[int, str | None]:
    raw = judged.get("points") if isinstance(judged, dict) else None
    note = None
    if raw is None:
        return (max_points if judged.get("pass") is True else 0), None
    try:
        points = int(raw)
    except (TypeError, ValueError):
        return 0, "điểm không phải số nguyên, tính là 0"
    if points < 0 or points > max_points:
        note = f"điểm {points} nằm ngoài 0..{max_points}, đã kéo về trong khoảng"
        points = max(0, min(max_points, points))
    return points, note


def _judge_index(score_for_test: dict) -> dict[str, dict]:
    indexed = {}
    for check in score_for_test.get("checks") or []:
        if not isinstance(check, dict):
            continue
        if check.get("id"):
            indexed[str(check["id"])] = check
        if check.get("item"):
            indexed[check["item"]] = check
    return indexed


def audit_scores(run: dict, scores: dict, suite: dict | None = None) -> dict:
    """Return the verdict the leaderboard is allowed to publish.

    Tests the run did not take are omitted. Tests the suite does not know are
    omitted too, so a judge cannot award points for an item that is not in the
    rubric.
    """
    suite, round_id = bind_run(run, suite)
    by_id = {test["id"]: test for test in suite["tests"]}
    judge_tests = scores.get("test_scores") or {}
    test_scores: dict[str, dict] = {}

    for output in run.get("outputs") or []:
        test_id = output.get("test_id")
        spec = by_id.get(test_id)
        if spec is None:
            continue
        completion = output.get("completion") or ""
        judged = _judge_index(judge_tests.get(test_id) or {})
        checks = []
        for spec_item in spec["checklist"]:
            label = spec_item["item"]
            check_id = spec_item.get("id") or label
            max_points = int(spec_item["max_points"])
            incoming = judged.get(str(check_id)) or judged.get(label) or {}
            points, clamp_note = _clamp_points(incoming, max_points)
            evidence = incoming.get("evidence") or ""
            reason = (incoming.get("reason") or "").strip()
            audit = clamp_note
            judge_points = points

            if spec_item.get("kind") == "mechanical":
                rule = RULES[spec_item["rule"]](spec_item, completion)
                judge_spoke = bool(incoming)
                if rule["ok"] and evidence_in(rule["evidence"], completion):
                    points = max_points
                    if not evidence_in(evidence, completion):
                        evidence = rule["evidence"]
                    if judge_spoke and judge_points != max_points:
                        audit = "mechanical override: " + rule["detail"]
                        reason = rule["detail"]
                    elif not reason:
                        reason = rule["detail"]
                else:
                    if judge_spoke and judge_points != 0:
                        audit = "mechanical override: " + rule["detail"]
                    points = 0
                    evidence = ""
                    if not reason or (judge_spoke and judge_points != 0):
                        reason = rule["detail"]
            elif points > 0:
                if not str(evidence).strip():
                    points = 0
                    audit = "downgraded: a score above zero needs a quote from the completion"
                    reason = reason or "Thiếu trích dẫn từ bài làm."
                elif not evidence_in(evidence, completion):
                    points = 0
                    audit = "downgraded: quoted evidence is not in the completion"
                    reason = reason or "Trích dẫn không có trong bài làm."
            elif not incoming:
                reason = "Không có phán quyết của giám khảo cho mục này."
                audit = "missing judge verdict"

            # Re-auditing a file that already records a note must keep that note
            # when the points did not move, so the score file is a fixed point.
            if not audit and incoming.get("audit") and points == judge_points:
                audit = incoming["audit"]

            check = {
                "id": check_id,
                "item": label,
                "kind": spec_item.get("kind"),
                "pass": points == max_points,
                "points": points,
                "max_points": max_points,
                "evidence": evidence if points > 0 else "",
                "reason": reason,
            }
            if audit:
                check["audit"] = audit
            checks.append(check)

        awarded = sum(check["points"] for check in checks)
        possible = sum(check["max_points"] for check in checks)
        passed = sum(1 for check in checks if check["pass"])
        test_scores[test_id] = {
            "strict_pass": bool(checks) and passed == len(checks),
            "passed_checks": passed,
            "total_checks": len(checks),
            "points": awarded,
            "max_points": possible,
            "checks": checks,
        }

    awarded = sum(test["points"] for test in test_scores.values())
    possible = sum(test["max_points"] for test in test_scores.values())
    notes = [
        str(check.get("audit") or "")
        for test in test_scores.values()
        for check in test["checks"]
    ]
    return {
        "strict_pass_count": sum(1 for test in test_scores.values() if test["strict_pass"]),
        "nuance_score": nuance_percent(awarded, possible),
        "points_awarded": awarded,
        "points_possible": possible,
        "suite_revision": suite.get("revision"),
        "round_id": round_id,
        "downgraded_no_evidence": sum("needs a quote" in note for note in notes),
        "downgraded_fabricated_evidence": sum("not in the completion" in note for note in notes),
        "mechanical_overrides": sum(note.startswith("mechanical override") for note in notes),
        "test_scores": test_scores,
    }


def verdict_delta(saved: dict, audited: dict) -> list[str]:
    """Differences a reader would see between a scores file and the audit."""
    problems = []
    for field in (
        "strict_pass_count",
        "nuance_score",
        "points_awarded",
        "points_possible",
        "suite_revision",
        "round_id",
        "downgraded_no_evidence",
        "downgraded_fabricated_evidence",
        "mechanical_overrides",
    ):
        if saved.get(field) != audited.get(field):
            problems.append(f"{field}: file has {saved.get(field)!r}, audit has {audited.get(field)!r}")
    saved_tests = saved.get("test_scores") or {}
    audited_tests = audited.get("test_scores") or {}
    if set(saved_tests) != set(audited_tests):
        problems.append(
            "tests differ: file "
            + ", ".join(sorted(saved_tests))
            + "; audit "
            + ", ".join(sorted(audited_tests))
        )
    for test_id in audited_tests:
        if test_id not in saved_tests:
            continue
        left = saved_tests[test_id]
        right = audited_tests[test_id]
        for field in ("strict_pass", "passed_checks", "total_checks", "points", "max_points"):
            if left.get(field) != right.get(field):
                problems.append(f"{test_id}.{field}: file {left.get(field)!r}, audit {right.get(field)!r}")
        left_checks = left.get("checks") or []
        right_checks = right.get("checks") or []
        if len(left_checks) != len(right_checks):
            problems.append(f"{test_id}: {len(left_checks)} checks in the file, {len(right_checks)} after audit")
            continue
        for index, (item, audited_item) in enumerate(zip(left_checks, right_checks)):
            for field in ("id", "item", "kind", "pass", "points", "max_points", "evidence", "reason", "audit"):
                if item.get(field) != audited_item.get(field):
                    problems.append(
                        f"{test_id} check {index} {field}: file {item.get(field)!r}, audit {audited_item.get(field)!r}"
                    )
    return problems


def assemble_entry(
    run: dict,
    audited: dict,
    *,
    judge_model: str,
    judge_protocol: str,
    source_run: str,
    source_scores: str,
) -> dict:
    """The one leaderboard entry shape. Ingest and the skill writer both use it."""
    meta = run.get("metadata") or {}
    outputs = run.get("outputs") or []
    return {
        "run_id": run.get("run_id"),
        "model": meta.get("model"),
        "provider": meta.get("provider", "unknown"),
        "timestamp": run.get("timestamp"),
        "strict_pass_count": audited["strict_pass_count"],
        "nuance_score": audited["nuance_score"],
        "points_awarded": audited["points_awarded"],
        "points_possible": audited["points_possible"],
        "suite_revision": audited["suite_revision"],
        "round_id": audited.get("round_id"),
        "elapsed_seconds": meta.get("elapsed_seconds", 0.0),
        "cost_usd": meta.get("cost_usd", 0.0),
        "prompt_tokens": meta.get("prompt_tokens", 0),
        "completion_tokens": meta.get("completion_tokens", 0),
        "reasoning_tokens": sum(output.get("reasoning_tokens", 0) for output in outputs),
        "judge": {"model": judge_model, "protocol": judge_protocol},
        "source_run": source_run,
        "source_scores": source_scores,
        "downgraded_no_evidence": audited["downgraded_no_evidence"],
        "downgraded_fabricated_evidence": audited["downgraded_fabricated_evidence"],
        "mechanical_overrides": audited["mechanical_overrides"],
        "test_scores": audited["test_scores"],
    }


def mechanical_report(run: dict, suite: dict | None = None) -> dict[str, list[dict]]:
    """Every mechanical rule for every test the run actually contains."""
    suite, _round_id = bind_run(run, suite)
    by_id = {test["id"]: test for test in suite["tests"]}
    report: dict[str, list[dict]] = {}
    for output in run.get("outputs") or []:
        spec = by_id.get(output.get("test_id"))
        if spec is None:
            continue
        rows = []
        for item in spec["checklist"]:
            if item.get("kind") != "mechanical":
                continue
            result = RULES[item["rule"]](item, output.get("completion") or "")
            rows.append({"item": item["item"], "rule": item["rule"], **result})
        report[output["test_id"]] = rows
    return report


def render_rubric(suite: dict | None = None) -> str:
    """The text a judge has to follow. Quality anchors are part of the rubric."""
    suite = suite or load_suite()
    lines = [
        f"# Rubric {suite.get('revision')}",
        "",
        f"Protocol: `{suite.get('protocol')}`.",
        "",
        "Mechanical items are rescored by code after you judge. Your pass or fail on those items does not stick.",
        "A quality score above zero must quote a span that appears in the completion. If it does not, the score becomes zero.",
        "Award the whole max only when the top anchor is met. A partial anchor is a partial score. Strict pass requires every item at its max.",
        "",
    ]
    for test in suite["tests"]:
        lines.append(f"## {test['id']}: {test.get('title', '')}")
        lines.append("")
        lines.append("Prompt:")
        lines.append("")
        lines.append(test.get("prompt", ""))
        lines.append("")
        for item in test["checklist"]:
            kind = item["kind"]
            lines.append(f"- ({kind}, max {item['max_points']}) {item['item']}")
            anchors = item.get("anchors") or {}
            for point in sorted(anchors, key=lambda value: int(value)):
                lines.append(f"  - {point}: {anchors[point]}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
