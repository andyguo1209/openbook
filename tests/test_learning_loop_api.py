import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import CSRF_COOKIE, app
from database import Base, get_db
from models import User
from security import hash_password


class FakeLearningModel:
    def generate_text(self, contents):
        prompt = contents[0]["parts"][0]["text"]
        if "课程设计专家" in prompt:
            return json.dumps({"topics": [
                {"title": "向量概念", "summary": "理解大小和方向", "source_titles": ["第一章"]},
                {"title": "向量运算", "summary": "掌握加法和数乘", "source_titles": ["第一章"]},
                {"title": "向量迁移", "summary": "解决实际问题", "source_titles": ["第一章"]},
            ]}, ensure_ascii=False)
        if "自学课程架构师" in prompt:
            return json.dumps({
                "summary": "从向量概念出发，经过运算进入实际迁移。",
                "nodes": [
                    {"id": "root", "title": "向量总览", "summary": "教材整体结构", "level": 0, "topic_title": ""},
                    {"id": "concept", "title": "向量概念", "summary": "大小与方向", "level": 1, "topic_title": "向量概念"},
                    {"id": "operation", "title": "向量运算", "summary": "加法与数乘", "level": 1, "topic_title": "向量运算"},
                    {"id": "transfer", "title": "向量迁移", "summary": "实际问题", "level": 2, "topic_title": "向量迁移"},
                ],
                "edges": [
                    {"source": "root", "target": "concept", "relationship": "contains"},
                    {"source": "concept", "target": "operation", "relationship": "prerequisite"},
                    {"source": "operation", "target": "transfer", "relationship": "application"},
                ],
                "strategies": ["先看全貌", "用正反例区分概念", "通过迁移题检验理解"],
            }, ensure_ascii=False)
        if "命题专家" in prompt:
            return json.dumps({"title": "向量测评", "questions": [
                {
                    "type": "single_choice", "topic": "向量概念", "difficulty": "medium",
                    "prompt": "下列哪个量是向量？", "options": ["速度", "温度", "质量"], "answer": "速度",
                    "rubric": [], "explanation": "速度同时具有大小和方向。", "source_title": "第一章", "points": 10,
                },
                {
                    "type": "short_answer", "topic": "向量运算", "difficulty": "medium",
                    "prompt": "说明向量加法的含义。", "options": [], "answer": "可用平行四边形法则表示。",
                    "rubric": [{"point": "说明平行四边形法则", "score": 10}],
                    "explanation": "首尾相接或平行四边形法则。", "source_title": "第一章", "points": 10,
                },
            ]}, ensure_ascii=False)
        if "阅卷老师" in prompt:
            return json.dumps({"score": 9, "feedback": "已说明核心法则", "covered_points": ["平行四边形法则"], "missing_points": []}, ensure_ascii=False)
        if "错题教练" in prompt:
            return json.dumps({
                "analysis": "把标量和向量混淆。",
                "solution_one": "从是否同时具有大小和方向判断。",
                "solution_two": "用反例比较温度与速度的表示方式。",
                "reinforcement": {
                    "type": "true_false", "topic": "向量概念", "difficulty": "hard",
                    "prompt": "位移在坐标变换后仍是向量，对吗？", "options": [], "answer": True,
                    "rubric": [], "explanation": "位移具有大小与方向。", "source_title": "第一章", "points": 10,
                },
            }, ensure_ascii=False)
        if "元认知学习教练" in prompt:
            return json.dumps({
                "evidence": ["向量测评客观题失分", "向量概念迁移题需要重复练习"],
                "patterns": [{"title": "概念边界混淆", "detail": "容易把标量和向量混淆", "evidence": "向量概念错题"}],
                "techniques": [
                    {"title": "正反例对照", "when": "学完定义后", "how": "各写两个正例与反例"},
                    {"title": "闭卷复述", "when": "每节结束", "how": "不看资料复述定义与判断条件"},
                ],
                "action_plan": [
                    {"step": "重学向量概念", "timing": "今天 20 分钟", "success_metric": "能判断 5 个实例"},
                    {"step": "重新测评", "timing": "明天", "success_metric": "得分达到 80%"},
                ],
            }, ensure_ascii=False)
        raise AssertionError(f"Unexpected model prompt: {prompt[:80]}")


class LearningLoopApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        engine = create_engine(f"sqlite:///{Path(self.temporary.name) / 'loop.db'}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        self.engine = engine
        self.Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

        def override_db():
            with self.Session() as session:
                yield session

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)
        with self.Session() as db:
            db.add(User(
                id=str(uuid.uuid4()), username="learner", display_name="Learner",
                password_hash=hash_password("learning-password"), role="learner", status="active", must_change_password=False,
            ))
            db.commit()
        login = self.client.post("/api/auth/login", json={"username": "learner", "password": "learning-password"})
        self.csrf = login.cookies.get(CSRF_COOKIE) or self.client.cookies.get(CSRF_COOKIE)
        self.headers = {"X-CSRF-Token": self.csrf}
        created = self.client.post("/api/knowledge-bases", headers=self.headers, json={"title": "向量", "description": ""})
        self.knowledge_base_id = created.json()["knowledge_base"]["id"]
        self.client.post(
            f"/api/knowledge-bases/{self.knowledge_base_id}/sources/text",
            headers=self.headers, json={"title": "第一章", "content": "向量具有大小和方向，可以进行加法和数乘。"},
        )
        self.model_patch = patch("app.ContextModelClient", return_value=FakeLearningModel())
        self.model_patch.start()

    def tearDown(self):
        self.model_patch.stop()
        self.client.close()
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.temporary.cleanup()

    def test_complete_learning_assessment_and_reinforcement_loop(self):
        topics_response = self.client.post(
            f"/api/knowledge-bases/{self.knowledge_base_id}/topics/generate", headers=self.headers
        )
        self.assertEqual(topics_response.status_code, 200, topics_response.text)
        topics = topics_response.json()["topics"]
        self.assertEqual(len(topics), 3)
        map_response = self.client.post(
            f"/api/knowledge-bases/{self.knowledge_base_id}/learning-map/generate", headers=self.headers
        )
        self.assertEqual(map_response.status_code, 200, map_response.text)
        learning_map = map_response.json()["learning_map"]
        self.assertEqual(len(learning_map["nodes"]), 4)
        self.assertEqual(learning_map["edges"][1]["relationship"], "prerequisite")

        unavailable = self.client.get(
            f"/api/knowledge-bases/{self.knowledge_base_id}/learning-reflection"
        ).json()
        self.assertFalse(unavailable["eligible"])

        exam_response = self.client.post(
            f"/api/knowledge-bases/{self.knowledge_base_id}/exams",
            headers=self.headers,
            json={
                "mode": "advanced", "topic_ids": [item["id"] for item in topics[:2]],
                "question_types": ["single_choice", "short_answer"], "difficulty": "medium",
                "count": 2, "duration_minutes": 0,
            },
        )
        self.assertEqual(exam_response.status_code, 201, exam_response.text)
        exam = exam_response.json()["exam"]
        self.assertNotIn("answer", exam["questions"][0])
        self.assertNotIn("rubric", exam["questions"][1])
        self.client.put(
            f"/api/exams/{exam['id']}/answer", headers=self.headers,
            json={"question_id": exam["questions"][0]["id"], "response": "温度"},
        )
        self.client.put(
            f"/api/exams/{exam['id']}/answer", headers=self.headers,
            json={"question_id": exam["questions"][1]["id"], "response": "使用平行四边形法则。"},
        )
        submitted = self.client.post(f"/api/exams/{exam['id']}/submit", headers=self.headers)
        self.assertEqual(submitted.status_code, 200, submitted.text)
        result = submitted.json()["exam"]
        self.assertEqual(result["status"], "submitted")
        self.assertEqual(result["score"], 9)
        self.assertIn("answer", result["questions"][0])

        reflection_response = self.client.post(
            f"/api/knowledge-bases/{self.knowledge_base_id}/learning-reflection/generate", headers=self.headers
        )
        self.assertEqual(reflection_response.status_code, 200, reflection_response.text)
        reflection = reflection_response.json()["learning_reflection"]
        self.assertFalse(reflection["stale"])
        self.assertEqual(reflection["techniques"][0]["title"], "正反例对照")

        mistakes = self.client.get(f"/api/knowledge-bases/{self.knowledge_base_id}/mistakes").json()["mistakes"]
        self.assertEqual(len(mistakes), 1)
        self.assertNotEqual(mistakes[0]["solution_one"], mistakes[0]["solution_two"])
        first = mistakes[0]["reinforcement"]
        self.assertNotIn("answer", first)
        failed = self.client.post(
            f"/api/mistakes/{mistakes[0]['id']}/reinforcement", headers=self.headers,
            json={"reinforcement_id": first["id"], "response": False},
        )
        self.assertEqual(failed.status_code, 200, failed.text)
        next_question = failed.json()["mistake"]["reinforcement"]
        self.assertEqual(next_question["attempt_number"], 2)
        mastered = self.client.post(
            f"/api/mistakes/{mistakes[0]['id']}/reinforcement", headers=self.headers,
            json={"reinforcement_id": next_question["id"], "response": True},
        )
        self.assertEqual(mastered.status_code, 200, mastered.text)
        self.assertEqual(mastered.json()["mistake"]["status"], "mastered")

    def test_three_failed_reinforcements_return_topic_to_learning(self):
        topics = self.client.post(
            f"/api/knowledge-bases/{self.knowledge_base_id}/topics/generate", headers=self.headers
        ).json()["topics"]
        exam_response = self.client.post(
            f"/api/knowledge-bases/{self.knowledge_base_id}/exams",
            headers=self.headers,
            json={
                "mode": "advanced", "topic_ids": [item["id"] for item in topics[:2]],
                "question_types": ["single_choice", "short_answer"], "difficulty": "medium",
                "count": 2, "duration_minutes": 0,
            },
        )
        exam = exam_response.json()["exam"]
        self.client.put(
            f"/api/exams/{exam['id']}/answer", headers=self.headers,
            json={"question_id": exam["questions"][0]["id"], "response": "温度"},
        )
        self.client.put(
            f"/api/exams/{exam['id']}/answer", headers=self.headers,
            json={"question_id": exam["questions"][1]["id"], "response": "使用平行四边形法则。"},
        )
        self.client.post(f"/api/exams/{exam['id']}/submit", headers=self.headers)
        mistake = self.client.get(
            f"/api/knowledge-bases/{self.knowledge_base_id}/mistakes"
        ).json()["mistakes"][0]

        for attempt in range(1, 4):
            reinforcement = mistake["reinforcement"]
            response = self.client.post(
                f"/api/mistakes/{mistake['id']}/reinforcement", headers=self.headers,
                json={"reinforcement_id": reinforcement["id"], "response": False},
            )
            self.assertEqual(response.status_code, 200, response.text)
            mistake = response.json()["mistake"]
            self.assertEqual(mistake["reinforcement_attempts"], attempt)

        self.assertEqual(mistake["status"], "needs_review")
        self.assertIsNone(mistake["reinforcement"])
        current_topics = self.client.get(
            f"/api/knowledge-bases/{self.knowledge_base_id}/topics"
        ).json()["topics"]
        vector_topic = next(item for item in current_topics if item["title"] == "向量概念")
        self.assertEqual(vector_topic["status"], "learning")


if __name__ == "__main__":
    unittest.main()
