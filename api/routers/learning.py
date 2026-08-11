"""Notebook-scoped learning map, assessment, and reflection APIs."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from surreal_commands import submit_command

from api.auth import optional_current_user, require_record_owner
from api.learning_models import (
    LearningAnswerRequest,
    LearningExamGenerateRequest,
    LearningGenerateRequest,
    LearningSubmitRequest,
    LearningTopicUpdateRequest,
)

# Importing command definitions registers them before submit_command validates names.
from commands import learning_commands  # noqa: F401
from open_notebook.auth_service import AuthUser
from open_notebook.database.repository import ensure_record_id, repo_query
from open_notebook.domain.learning import (
    LearningAnswer,
    LearningExam,
    LearningMap,
    LearningMistake,
    LearningQuestion,
    LearningReflection,
    LearningTopic,
)
from open_notebook.domain.notebook import Notebook
from open_notebook.exceptions import InvalidInputError, NotFoundError

router = APIRouter()


async def _owned_notebook(notebook_id: str, user: AuthUser | None) -> Notebook:
    notebook = await Notebook.get(notebook_id)
    require_record_owner(notebook, user)
    return notebook


def _command_id(name: str, payload: dict[str, Any]) -> str:
    command_id = submit_command("open_notebook", name, payload)
    if not command_id:
        raise HTTPException(status_code=500, detail="Failed to submit learning job")
    return str(command_id)


def _question_payload(question: LearningQuestion, reveal_answer: bool) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": question.id,
        "position": question.position,
        "type": question.question_type,
        "topic": question.topic,
        "difficulty": question.difficulty,
        "prompt": question.prompt,
        "options": question.options,
        "points": question.points,
        "source_title": question.source_title,
    }
    if reveal_answer:
        payload.update(
            answer=question.answer,
            rubric=question.rubric,
            explanation=question.explanation,
        )
    return payload


async def _answers_for_exam(exam_id: str) -> dict[str, LearningAnswer]:
    rows = await repo_query(
        "SELECT * FROM learning_answer WHERE exam = $exam",
        {"exam": ensure_record_id(exam_id)},
    )
    return {str(row["question"]): LearningAnswer(**row) for row in rows}


@router.get("/notebooks/{notebook_id}/learning")
async def get_learning_overview(
    notebook_id: str,
    user: AuthUser | None = Depends(optional_current_user),
) -> dict[str, Any]:
    await _owned_notebook(notebook_id, user)
    topics = await LearningTopic.for_notebook(notebook_id, "position asc")
    learning_map = await LearningMap.for_notebook_one(notebook_id)
    exams = await LearningExam.for_notebook(notebook_id, "created desc")
    mistakes = await LearningMistake.for_notebook(notebook_id, "updated desc")
    reflection = await LearningReflection.for_notebook_one(notebook_id)
    return {
        "topics": [topic.model_dump(mode="json") for topic in topics],
        "learning_map": learning_map.model_dump(mode="json") if learning_map else None,
        "exams": [exam.model_dump(mode="json") for exam in exams],
        "mistakes": [mistake.model_dump(mode="json") for mistake in mistakes],
        "reflection": reflection.model_dump(mode="json") if reflection else None,
    }


@router.post("/notebooks/{notebook_id}/learning/topics/generate", status_code=202)
async def generate_topics(
    notebook_id: str,
    request: LearningGenerateRequest,
    user: AuthUser | None = Depends(optional_current_user),
) -> dict[str, str]:
    await _owned_notebook(notebook_id, user)
    return {
        "command_id": _command_id(
            "generate_learning_plan",
            {
                "notebook_id": notebook_id,
                "owner_id": user.id if user else None,
                "model_id": request.model_id,
            },
        )
    }


@router.patch("/learning/topics/{topic_id}")
async def update_topic(
    topic_id: str,
    request: LearningTopicUpdateRequest,
    user: AuthUser | None = Depends(optional_current_user),
) -> dict[str, Any]:
    topic = await LearningTopic.get(topic_id)
    require_record_owner(topic, user)
    topic.status = request.status
    await topic.save()
    return topic.model_dump(mode="json")


@router.post("/notebooks/{notebook_id}/learning/map/generate", status_code=202)
async def generate_map(
    notebook_id: str,
    request: LearningGenerateRequest,
    user: AuthUser | None = Depends(optional_current_user),
) -> dict[str, str]:
    await _owned_notebook(notebook_id, user)
    return {
        "command_id": _command_id(
            "generate_learning_map",
            {
                "notebook_id": notebook_id,
                "owner_id": user.id if user else None,
                "model_id": request.model_id,
            },
        )
    }


@router.post("/notebooks/{notebook_id}/learning/exams/generate", status_code=202)
async def generate_exam(
    notebook_id: str,
    request: LearningExamGenerateRequest,
    user: AuthUser | None = Depends(optional_current_user),
) -> dict[str, str]:
    await _owned_notebook(notebook_id, user)
    config = request.model_dump(exclude={"model_id"})
    return {
        "command_id": _command_id(
            "generate_learning_exam",
            {
                "notebook_id": notebook_id,
                "owner_id": user.id if user else None,
                "model_id": request.model_id,
                "config": config,
            },
        )
    }


@router.get("/learning/exams/{exam_id}")
async def get_exam(
    exam_id: str,
    user: AuthUser | None = Depends(optional_current_user),
) -> dict[str, Any]:
    exam = await LearningExam.get(exam_id)
    require_record_owner(exam, user)
    questions = await exam.get_questions()
    reveal = exam.status == "submitted"
    answers = await _answers_for_exam(exam_id)
    return {
        "exam": exam.model_dump(mode="json"),
        "questions": [_question_payload(question, reveal) for question in questions],
        "answers": {
            question_id: {
                "response": answer.response,
                "is_correct": answer.is_correct if reveal else None,
                "score": answer.score if reveal else None,
                "feedback": answer.feedback if reveal else None,
            }
            for question_id, answer in answers.items()
        },
    }


@router.put("/learning/exams/{exam_id}/answer")
async def save_answer(
    exam_id: str,
    request: LearningAnswerRequest,
    user: AuthUser | None = Depends(optional_current_user),
) -> dict[str, bool]:
    exam = await LearningExam.get(exam_id)
    require_record_owner(exam, user)
    if exam.status == "submitted":
        raise InvalidInputError("Submitted exam cannot be changed")
    question = await LearningQuestion.get(request.question_id)
    if question.exam != exam.id:
        raise NotFoundError("Question does not belong to this exam")
    existing = await repo_query(
        "SELECT * FROM learning_answer WHERE exam = $exam AND question = $question LIMIT 1",
        {
            "exam": ensure_record_id(exam_id),
            "question": ensure_record_id(request.question_id),
        },
    )
    answer = (
        LearningAnswer(**existing[0])
        if existing
        else LearningAnswer(
            exam=exam_id,
            question=request.question_id,
            owner=user.id if user else None,
        )
    )
    answer.response = request.response
    await answer.save()
    if exam.status == "draft":
        exam.status = "in_progress"
        await exam.save()
    return {"saved": True}


@router.post("/learning/exams/{exam_id}/submit", status_code=202)
async def submit_exam(
    exam_id: str,
    request: LearningSubmitRequest,
    user: AuthUser | None = Depends(optional_current_user),
) -> dict[str, str]:
    exam = await LearningExam.get(exam_id)
    require_record_owner(exam, user)
    if exam.status == "submitted":
        raise InvalidInputError("Exam is already submitted")
    return {
        "command_id": _command_id(
            "grade_learning_exam",
            {
                "exam_id": exam_id,
                "owner_id": user.id if user else None,
                "model_id": request.model_id,
            },
        )
    }


@router.post(
    "/notebooks/{notebook_id}/learning/reflection/generate", status_code=202
)
async def generate_learning_reflection(
    notebook_id: str,
    request: LearningGenerateRequest,
    user: AuthUser | None = Depends(optional_current_user),
) -> dict[str, str]:
    await _owned_notebook(notebook_id, user)
    return {
        "command_id": _command_id(
            "generate_learning_reflection",
            {
                "notebook_id": notebook_id,
                "owner_id": user.id if user else None,
                "model_id": request.model_id,
            },
        )
    }
