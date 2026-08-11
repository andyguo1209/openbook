"""API-level safety contracts for fused learning routes."""

from api.main import app
from api.routers.learning import _question_payload
from open_notebook.domain.learning import LearningQuestion


def test_learning_routes_are_registered() -> None:
    paths = {route.path for route in app.routes}

    assert "/api/notebooks/{notebook_id}/learning" in paths
    assert "/api/notebooks/{notebook_id}/learning/exams/generate" in paths
    assert "/api/learning/exams/{exam_id}/submit" in paths


def test_unsubmitted_question_does_not_expose_answer_or_rubric() -> None:
    question = LearningQuestion(
        id="learning_question:test",
        notebook="notebook:test",
        exam="learning_exam:test",
        position=0,
        question_type="single_choice",
        topic="Vectors",
        prompt="Choose",
        options=["A", "B"],
        answer="A",
        rubric=[{"point": "A", "score": 1}],
        explanation="Because A",
        points=1,
    )

    payload = _question_payload(question, reveal_answer=False)

    assert "answer" not in payload
    assert "rubric" not in payload
    assert "explanation" not in payload


def test_submitted_question_reveals_review_material() -> None:
    question = LearningQuestion(
        id="learning_question:test",
        notebook="notebook:test",
        exam="learning_exam:test",
        position=0,
        question_type="true_false",
        topic="Vectors",
        prompt="True?",
        answer=True,
        explanation="Grounded explanation",
        points=1,
    )

    payload = _question_payload(question, reveal_answer=True)

    assert payload["answer"] is True
    assert payload["explanation"] == "Grounded explanation"

