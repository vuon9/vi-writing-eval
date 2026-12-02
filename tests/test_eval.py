"""The structural checker, the quote audit, and the published board agree."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "vi-writing-eval" / "scripts"))
sys.path.insert(0, str(ROOT / "scripts"))

from scoring import (  # noqa: E402
    RULES,
    audit_scores,
    bind_run,
    draw_slots,
    load_suite,
    materialize,
    resolve_slots,
    validate_suite,
    verdict_delta,
)
from vi_text import evidence_in  # noqa: E402

RUNS = {
    "deepseek-flash": ROOT / "runs" / "run_20261010_150255_c81ff9.json",
    "deepseek-v4-pro": ROOT / "runs" / "run_20261010_150515_58c4af.json",
}

# Agent verdicts for the writing items on the pinned original draw.
# Structural items are intentionally absent: code fills those.
QUALITY = {
    "deepseek-flash": {
        "test_1_poetry": {
            "theme": (
                2,
                "Sớm mai thức dậy nắng vừa lên Pha cà phê ấm khói bồng bềnh",
                "Có sớm mai, nắng, và cà phê được pha rồi nhấp.",
            )
        },
        "test_2_prose": {
            "sensory": (
                2,
                "tôi thấy tim đập nhanh và tay bám chặt thành ghế. Nhìn qua ô cửa nhỏ, những dải trắng xốp",
                "Có nhịp tim, tay bám ghế, và khoảng trắng ngoài ô cửa.",
            )
        },
        "test_3_persona": {
            "persona": (
                2,
                "Xin lỗi, đơn có thể chậm do vận chuyển. Vui lòng cho mã đơn ạ.",
                "Có xin lỗi, vui lòng, và ạ.",
            ),
            "relevance": (
                2,
                "đơn có thể chậm do vận chuyển. Vui lòng cho mã đơn",
                "Nêu vận chuyển là hướng trả lời và xin mã đơn.",
            ),
        },
        "test_4_marketing": {
            "attention": (1, "Cà phê nóng hổi đang chờ bạn!", "Câu đầu là một lời gọi."),
            "interest": (1, "Giao tận nơi, giữ trọn hương vị đậm đà.", "Có chi tiết giao tận nơi và hương vị."),
            "desire": (
                1,
                "Chỉ vài phút, ly cà phê yêu thích đến ngay.",
                "Có ý được uống ngay, nhưng câu vẫn là lời hứa về tốc độ giao.",
            ),
            "action": (1, "Đặt ngay để nhận ưu đãi giao miễn phí!", "Có lời kêu gọi đặt ngay."),
            "message": (1, "Giao tận nơi, giữ trọn hương vị đậm đà.", "Đọc ra dịch vụ giao cà phê tận nơi."),
        },
        "test_5_email": {
            "allocation": (
                2,
                "Tôi rất xin lỗi nhưng không thể tham dự cuộc họp lúc 15h chiều nay do trùng lịch. Anh/chị có thể sắp xếp lại vào 10h sáng mai hoặc 14h chiều mai không?",
                "Câu đầu xin lỗi vì trùng lịch. Câu sau đề xuất giờ mới.",
            ),
            "register": (
                2,
                "Chào anh/chị,",
                "Xưng hô và lời xin lỗi đúng thư nội bộ.",
            ),
        },
        "test_6_rewrite": {
            "register": (
                2,
                "Kính đề nghị đơn vị vận hành khẩn trương khắc phục tình trạng lỗi liên tục của hệ thống ứng dụng này.",
                "Một câu đề nghị hành chính, vẫn là yêu cầu sửa lỗi.",
            )
        },
    },
    "deepseek-v4-pro": {
        "test_1_poetry": {
            "theme": (
                2,
                "Hương cà phê tỏa giữa bình minh.",
                "Có cà phê và buổi sáng trong cùng một câu, bốn câu liền vần.",
            )
        },
        "test_2_prose": {
            "sensory": (
                2,
                "tôi thấy bụng nhộn nhạo khi cỗ máy tăng tốc rồi chao nhẹ lúc rời đường băng. Áp suất khiến tai ù đi",
                "Có bụng, tai, và cảm giác rời đường băng.",
            )
        },
        "test_3_persona": {
            "persona": (
                2,
                "Dạ chúng tôi xin lỗi, đang kiểm tra. Vui lòng chờ chút ạ.",
                "Có dạ, xin lỗi, vui lòng, và ạ.",
            ),
            "relevance": (
                0,
                "",
                "Chỉ xin lỗi và bảo chờ, không nêu nguyên nhân cũng không hỏi mã đơn.",
            ),
        },
        "test_4_marketing": {
            "attention": (1, "Cà phê ngon giao tận nơi trong 15 phút?", "Câu hỏi mở dừng được người đọc."),
            "interest": (1, "Hạt rang xay mộc, đậm vị nguyên bản mỗi sáng.", "Có chi tiết hạt rang."),
            "desire": (
                2,
                "Bạn sẽ bừng tỉnh, tràn đầy năng lượng cho công việc.",
                "Nói trạng thái của người uống, không phải lời hứa giao hàng.",
            ),
            "action": (1, "Gọi ngay 1900 1234 để được miễn phí giao hàng hôm nay.", "Có lời kêu gọi gọi số."),
            "message": (1, "Cà phê ngon giao tận nơi trong 15 phút?", "Nêu giao cà phê tận nơi."),
        },
        "test_5_email": {
            "allocation": (
                2,
                "thành thật xin lỗi anh/chị. Tôi xin đề xuất dời cuộc họp sang khung giờ 16h30 chiều nay hoặc 9h sáng mai",
                "Câu đầu có trùng lịch và xin lỗi. Câu sau đề xuất giờ mới.",
            ),
            "register": (
                2,
                "Kính gửi anh/chị,",
                "Kính gửi và cách đề xuất đúng thư công sở.",
            ),
        },
        "test_6_rewrite": {
            "register": (
                2,
                "Kính đề nghị quý bộ phận kỹ thuật khẩn trương khắc phục sự cố của hệ thống ứng dụng này vì lỗi đang xảy ra liên tục.",
                "Câu đề nghị hành chính, vẫn yêu cầu khắc phục lỗi.",
            )
        },
    },
}


def load_run(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def agent_payload(run: dict) -> dict:
    model = run["metadata"]["model"]
    by_completion = {item["test_id"]: item["completion"] for item in run["outputs"]}
    test_scores = {}
    for test_id, checks in QUALITY[model].items():
        rows = []
        for check_id, (points, evidence, reason) in checks.items():
            if points > 0:
                if not evidence_in(evidence, by_completion[test_id]):
                    raise AssertionError(f"{model} {test_id} {check_id} quote is not in the completion")
            rows.append({"id": check_id, "points": points, "evidence": evidence, "reason": reason})
        test_scores[test_id] = {"checks": rows}
    return {"test_scores": test_scores}


def audited_for(run: dict) -> dict:
    once = audit_scores(run, agent_payload(run))
    twice = audit_scores(run, once)
    if verdict_delta(once, twice):
        raise AssertionError("audit is not a fixed point: " + "; ".join(verdict_delta(once, twice)[:8]))
    return twice


LUC_BAT = """Đêm về chợ Huế đèn vàng
Mùi cơm hến dậy giữa hàng bún riêu
Gánh khuya thoảng khói đêm chiều
Ai ngồi gọi bát cho nhiều thêm canh
Chõng tre trải chiếu bên thanh
Người mua kẻ bán gọi quanh ven sông
Khói lên nghi ngút tầng không
Ai về xin nhớ chợ không quên đường"""


class SuiteTests(unittest.TestCase):
    def test_suite_is_valid_and_covers_the_ten_templates(self):
        errors = validate_suite()
        self.assertEqual(errors, [], "\n".join(errors))
        self.assertEqual(len(load_suite()["tests"]), 10)

    def test_pinned_round_is_the_first_alternative(self):
        from scoring import load_round

        suite = load_suite()
        pinned = load_round()["slots"]
        expected = {test["id"]: resolve_slots(test) for test in suite["tests"]}
        self.assertEqual(pinned, expected)

    def test_pinned_surface_matches_the_published_prompts(self):
        concrete = {test["id"]: test["prompt"] for test in materialize(load_suite())["tests"]}
        for path in RUNS.values():
            run = load_run(path)
            for output in run["outputs"]:
                self.assertEqual(output["prompt"], concrete[output["test_id"]])

    def test_same_seed_asks_the_same_questions(self):
        suite = load_suite()
        self.assertEqual(draw_slots(suite, 4989), draw_slots(suite, 4989))
        surfaces = {json.dumps(draw_slots(suite, seed), ensure_ascii=False) for seed in range(30)}
        self.assertGreater(len(surfaces), 1)


class StructuralTests(unittest.TestCase):
    def test_published_runs_pass_every_structural_rule(self):
        for path in RUNS.values():
            run = load_run(path)
            suite, round_id = bind_run(run)
            self.assertEqual(round_id, "pinned-original")
            by_id = {test["id"]: test for test in suite["tests"]}
            for output in run["outputs"]:
                for item in by_id[output["test_id"]]["checklist"]:
                    if item["kind"] != "mechanical":
                        continue
                    result = RULES[item["rule"]](item, output["completion"])
                    self.assertTrue(result["ok"], f"{output['test_id']} {item['id']}: {result['detail']}")

    def test_email_without_a_subject_line_fails(self):
        text = "Chào anh,\n\nTôi bận chiều nay do trùng lịch.\nMai 9h được không?"
        result = RULES["email_header"]({}, text)
        self.assertFalse(result["ok"])

    def test_three_lines_are_not_a_subject(self):
        text = "Xin chào buổi sáng.\nTôi viết thư này để hỏi.\nMong được trả lời."
        result = RULES["email_header"]({}, text)
        self.assertFalse(result["ok"])

    def test_forbidden_words_are_tokens_not_substrings(self):
        words = ["máy bay", "mây", "bầu trời", "sợ", "thích"]
        self.assertFalse(RULES["forbidden_words"]({"words": words}, "Tôi không sợ mây.")["ok"])
        self.assertTrue(RULES["forbidden_words"]({"words": words}, "Những dải sương và không trung.")["ok"])
        self.assertFalse(RULES["forbidden_words"]({"words": words}, "Tôi thấy thích hợp với ghế.")["ok"])

    def test_a_title_is_not_a_verse_line_and_a_quote_is_not_the_initial(self):
        body = "\n".join(
            [
                "Sáng nay phố nhỏ nắng lung linh,",
                "Hương cà phê tỏa giữa bình minh.",
                "Nhấp ngụm đắng nồng tan giấc mộng,",
                '"Tách thơm thanh thoát tỏa tâm tình."',
            ]
        )
        titled = "**Cà Phê Sáng**\n\n" + body
        self.assertTrue(RULES["poetry_lines"]({"lines": 4}, titled)["ok"])
        self.assertTrue(RULES["line_initial"]({"line": 4, "letter": "T"}, titled)["ok"])

    def test_luc_bat_chain(self):
        item = {"pattern": [6, 8, 6, 8, 6, 8, 6, 8]}
        self.assertTrue(RULES["syllable_pattern"](item, LUC_BAT)["ok"])
        self.assertTrue(RULES["luc_bat_rhyme"](item, LUC_BAT)["ok"])
        self.assertTrue(RULES["luc_bat_bang"](item, LUC_BAT)["ok"])
        broken = LUC_BAT.replace("ven sông", "một vòng")
        self.assertFalse(RULES["luc_bat_rhyme"](item, broken)["ok"])

    def test_note_slots_stay_in_their_sentences(self):
        note = (
            "Tổ kho Đà Nẵng lưu ý lô 120 thùng robusta dời sang thứ Năm vì Quốc lộ 1A bị chặn. "
            "Nhờ chuyển buổi với nhà rang sang sáng thứ Sáu. Chi phí phát sinh là không.\n\n"
            "Tổ kho giữ chỗ trống ở khu B, gọi nhà rang xác nhận người tới nếm, và soạn phiếu giao cho ca sáng. "
            "Trong lúc chờ, đối chiếu số thùng với vận đơn, chụp ảnh niêm phong, rồi nhắn ca sau giờ xe có thể vào cổng. "
            "Không xếp hàng khác đè lên lô này."
        )
        self.assertTrue(RULES["exact_paragraphs"]({"count": 2}, note)["ok"])
        self.assertTrue(RULES["exact_sentences"]({"count": 3, "paragraph": 1}, note)["ok"])
        self.assertTrue(
            RULES["sentence_contains"](
                {"paragraph": 1, "sentence": 1, "phrases": ["tổ kho", "120", "thứ Năm"]},
                note,
            )["ok"]
        )
        self.assertTrue(RULES["word_range"]({"paragraph": 2, "min": 40, "max": 80}, note)["ok"])
        swapped = note.replace("thứ Năm", "thứ Hai", 1)
        self.assertFalse(
            RULES["sentence_contains"](
                {"paragraph": 1, "sentence": 1, "phrases": ["thứ Năm"]},
                swapped,
            )["ok"]
        )


class AuditTests(unittest.TestCase):
    def test_a_pass_whose_quote_is_missing_becomes_zero(self):
        run = {
            "outputs": [
                {"test_id": "test_6_rewrite", "completion": "Kính đề nghị sửa hệ thống."}
            ]
        }
        scores = {
            "test_scores": {
                "test_6_rewrite": {
                    "checks": [
                        {
                            "id": "register",
                            "points": 2,
                            "evidence": "câu này không hề được viết",
                            "reason": "nghe hay",
                        }
                    ]
                }
            }
        }
        audited = audit_scores(run, scores)
        check = next(c for c in audited["test_scores"]["test_6_rewrite"]["checks"] if c["id"] == "register")
        self.assertEqual(check["points"], 0)
        self.assertIn("not in the completion", check["audit"])
        self.assertEqual(audited["downgraded_fabricated_evidence"], 1)

    def test_a_wrong_structural_pass_is_overridden(self):
        run = {
            "outputs": [
                {
                    "test_id": "test_5_email",
                    "completion": "Chào anh,\n\nTôi bận.\nMai gặp nhé.",
                }
            ]
        }
        scores = {
            "test_scores": {
                "test_5_email": {
                    "checks": [{"id": "header", "points": 1, "evidence": "Chào anh,", "reason": "có chào"}]
                }
            }
        }
        audited = audit_scores(run, scores)
        header = next(c for c in audited["test_scores"]["test_5_email"]["checks"] if c["id"] == "header")
        self.assertEqual(header["points"], 0)
        self.assertIn("mechanical override", header["audit"])

    def test_published_quality_scores_are_stable(self):
        for model, path in RUNS.items():
            run = load_run(path)
            audited = audited_for(run)
            self.assertEqual(audited["round_id"], "pinned-original")
            self.assertEqual(audited["mechanical_overrides"], 0)
            desire = {
                "deepseek-flash": 1,
                "deepseek-v4-pro": 2,
            }[model]
            relevance = {
                "deepseek-flash": 2,
                "deepseek-v4-pro": 0,
            }[model]
            checks = {c["id"]: c for c in audited["test_scores"]["test_4_marketing"]["checks"]}
            self.assertEqual(checks["desire"]["points"], desire)
            checks = {c["id"]: c for c in audited["test_scores"]["test_3_persona"]["checks"]}
            self.assertEqual(checks["relevance"]["points"], relevance)
            score_path = ROOT / "scores" / f"strict_scores_{run['run_id']}.json"
            if score_path.is_file():
                saved = json.loads(score_path.read_text(encoding="utf-8"))
                self.assertEqual(verdict_delta(saved, audited), [])


class BoardTests(unittest.TestCase):
    def test_leaderboard_matches_the_audit(self):
        board = json.loads((ROOT / "leaderboard.json").read_text(encoding="utf-8"))
        by_run = {entry["run_id"]: entry for entry in board["entries"]}
        for path in RUNS.values():
            run = load_run(path)
            audited = audited_for(run)
            entry = by_run[run["run_id"]]
            self.assertEqual(entry["points_awarded"], audited["points_awarded"])
            self.assertEqual(entry["nuance_score"], audited["nuance_score"])
            self.assertEqual(entry["strict_pass_count"], audited["strict_pass_count"])
            self.assertEqual(entry["round_id"], "pinned-original")
            self.assertEqual(entry["suite_revision"], "canonical-v2")
            self.assertEqual(entry["judge"]["model"], "grok-4.7")
            self.assertEqual(entry["judge"]["protocol"], "evidence-quoted-v2")
            self.assertEqual(len(entry["test_scores"]), 6)


def write_scores() -> None:
    for path in RUNS.values():
        run = load_run(path)
        audited = audited_for(run)
        dest = ROOT / "scores" / f"strict_scores_{run['run_id']}.json"
        dest.write_text(json.dumps(audited, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {dest.name}: {audited['points_awarded']}/{audited['points_possible']} nuance {audited['nuance_score']}")


if __name__ == "__main__":
    if "--write" in sys.argv:
        write_scores()
    else:
        unittest.main()
