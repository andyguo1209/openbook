import json
import unittest

from learning_service import (
    extract_json,
    generate_learning_map,
    generate_learning_plan,
    generate_learning_reflection,
    normalize_question,
    score_objective,
)


class SequencedClient:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = 0

    def generate_text(self, _contents):
        self.calls += 1
        return next(self.responses)


class LearningServiceTests(unittest.TestCase):
    def test_extracts_json_from_fenced_response(self):
        self.assertEqual(extract_json('```json\n{"ok":true}\n```'), {"ok": True})

    def test_structured_generation_retries_invalid_output(self):
        client = SequencedClient([
            "not json",
            json.dumps({"topics": [
                {"title": "一", "summary": "基础", "source_titles": ["资料"]},
                {"title": "二", "summary": "进阶", "source_titles": ["资料"]},
                {"title": "三", "summary": "迁移", "source_titles": ["资料"]},
            ]}, ensure_ascii=False),
        ])
        source = type("Source", (), {"title": "资料", "content": "正文"})()
        topics = generate_learning_plan(client, "测试", [source])
        self.assertEqual(len(topics), 3)
        self.assertEqual(client.calls, 2)

    def test_normalizes_every_supported_answer_shape(self):
        question = normalize_question({
            "type": "fill_blank", "topic": "概念", "difficulty": "medium", "prompt": "填空",
            "answer": {"accepted": ["矩阵", "matrix"]}, "points": 5,
        })
        self.assertEqual(question["answer"]["canonical"], "矩阵")
        self.assertEqual(question["points"], 5)

    def test_objective_scoring_is_deterministic(self):
        self.assertTrue(score_objective("single_choice", "A", " A ", 10)["is_correct"])
        self.assertTrue(score_objective("multiple_choice", ["A", "C"], ["C", "A"], 10)["is_correct"])
        self.assertTrue(score_objective("true_false", True, "正确", 10)["is_correct"])
        self.assertTrue(score_objective("fill_blank", {"accepted": ["矩阵", "matrix"]}, " Matrix ", 10)["is_correct"])
        self.assertEqual(score_objective("multiple_choice", ["A", "C"], ["A"], 10)["score"], 0)

    def test_learning_map_rejects_unknown_edges_then_retries(self):
        valid = {
            "summary": "先理解基础，再学习应用。",
            "nodes": [
                {"id": "root", "title": "总览", "summary": "教材全貌", "level": 0, "topic_title": ""},
                {"id": "a", "title": "概念 A", "summary": "基础概念", "level": 1, "topic_title": "概念 A"},
                {"id": "b", "title": "方法 B", "summary": "核心方法", "level": 1, "topic_title": "概念 B"},
                {"id": "c", "title": "应用 C", "summary": "迁移应用", "level": 2, "topic_title": "概念 C"},
            ],
            "edges": [
                {"source": "root", "target": "a", "relationship": "contains"},
                {"source": "a", "target": "b", "relationship": "prerequisite"},
                {"source": "b", "target": "c", "relationship": "application"},
            ],
            "strategies": ["先看全貌", "逐点复述", "最后迁移"],
        }
        invalid = {**valid, "edges": [{"source": "missing", "target": "a", "relationship": "contains"}]}
        client = SequencedClient([json.dumps(invalid, ensure_ascii=False), json.dumps(valid, ensure_ascii=False)])
        source = type("Source", (), {"title": "资料", "content": "正文"})()
        topics = [type("Topic", (), {"title": title})() for title in ("概念 A", "概念 B", "概念 C")]
        result = generate_learning_map(client, "测试", [source], topics)
        self.assertEqual(len(result["nodes"]), 4)
        self.assertEqual(client.calls, 2)

    def test_reflection_requires_submitted_exam_and_structured_actions(self):
        response = {
            "evidence": ["测评得分 60%", "向量概念错题 2 次"],
            "patterns": [{"title": "概念边界混淆", "detail": "把标量当作向量", "evidence": "向量概念错题"}],
            "techniques": [
                {"title": "双例对照", "when": "学习新概念后", "how": "各写一个正例和反例"},
                {"title": "闭卷复述", "when": "每节结束", "how": "用三句话复述"},
            ],
            "action_plan": [
                {"step": "重学概念", "timing": "今天 20 分钟", "success_metric": "能区分 5 个例子"},
                {"step": "再次测评", "timing": "明天", "success_metric": "得分达到 80%"},
            ],
        }
        exam = type("Exam", (), {"title": "测评", "status": "submitted", "score": 6, "total_points": 10})()
        mistake = type("Mistake", (), {"topic_title": "向量", "prompt": "题目", "analysis": "概念混淆", "status": "needs_review", "reinforcement_attempts": 1})()
        result = generate_learning_reflection(SequencedClient([json.dumps(response, ensure_ascii=False)]), "向量", [exam], [mistake])
        self.assertEqual(result["techniques"][0]["title"], "双例对照")
        with self.assertRaises(ValueError):
            generate_learning_reflection(SequencedClient([]), "向量", [], [mistake])


if __name__ == "__main__":
    unittest.main()
