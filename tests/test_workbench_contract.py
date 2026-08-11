import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class WorkbenchContractTests(unittest.TestCase):
    def test_all_four_stages_have_live_workspaces(self):
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        for element_id in (
            "sourceList",
            "topicList",
            "learningMap",
            "examWorkspace",
            "mistakeList",
            "learningReflection",
            "examModal",
        ):
            self.assertIn(f'id="{element_id}"', html)
        self.assertNotIn("测评引擎正在接入", html)
        self.assertNotIn("错题闭环已锁定规则", html)

    def test_frontend_state_and_api_contracts_are_wired(self):
        script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        for state_key in ("topics", "learningMap", "exams", "activeExam", "mistakes", "learningReflection", "savingAnswers"):
            self.assertIn(state_key, script)
        for route_fragment in (
            "/topics/generate",
            "/sources/${encodeURIComponent(id)}/retry",
            "/learning-map/generate",
            "/exams/${encodeURIComponent(exam.id)}/answer",
            "/exams/${encodeURIComponent(exam.id)}/submit",
            "/mistakes/${encodeURIComponent(mistake.id)}/reinforcement",
            "/learning-reflection/generate",
        ):
            self.assertIn(route_fragment, script)


if __name__ == "__main__":
    unittest.main()
