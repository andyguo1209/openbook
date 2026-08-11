"""Background commands for notebook learning generation and grading."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from surreal_commands import CommandInput, CommandOutput, command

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
from open_notebook.exceptions import ConfigurationError
from open_notebook.learning_service import (
    OBJECTIVE_TYPES,
    generate_exam,
    generate_learning_map,
    generate_learning_plan,
    generate_reflection,
    generate_remediation,
    grade_subjective,
    score_objective,
)

LEARNING_RETRY = {
    "max_attempts": 3,
    "wait_strategy": "exponential_jitter",
    "wait_min": 2,
    "wait_max": 60,
    "stop_on": [ValueError, ConfigurationError],
    "retry_log_level": "debug",
}


class NotebookLearningInput(CommandInput):
    notebook_id: str
    owner_id: Optional[str] = None
    model_id: Optional[str] = None


class LearningExamInput(NotebookLearningInput):
    config: dict[str, Any]


class GradeLearningExamInput(CommandInput):
    exam_id: str
    owner_id: Optional[str] = None
    model_id: Optional[str] = None


class LearningCommandOutput(CommandOutput):
    success: bool
    notebook_id: str
    record_id: Optional[str] = None
    count: int = 0


async def _notebook_context(notebook_id: str) -> tuple[Notebook, str]:
    notebook = await Notebook.get(notebook_id)
    context = await notebook.get_context()
    if not context.strip():
        raise ValueError("Notebook needs processed source content")
    return notebook, context


@command("generate_learning_plan", app="open_notebook", retry=LEARNING_RETRY)
async def generate_learning_plan_command(
    input_data: NotebookLearningInput,
) -> LearningCommandOutput:
    notebook, context = await _notebook_context(input_data.notebook_id)
    payload = await generate_learning_plan(
        notebook.name, context, input_data.model_id
    )
    await repo_query(
        "DELETE learning_topic WHERE notebook = $notebook",
        {"notebook": ensure_record_id(input_data.notebook_id)},
    )
    for position, topic in enumerate(payload.topics):
        record = LearningTopic(
            notebook=input_data.notebook_id,
            owner=input_data.owner_id,
            title=topic.title,
            summary=topic.summary,
            source_titles=topic.source_titles,
            position=position,
        )
        await record.save()
    return LearningCommandOutput(
        success=True, notebook_id=input_data.notebook_id, count=len(payload.topics)
    )


@command("generate_learning_map", app="open_notebook", retry=LEARNING_RETRY)
async def generate_learning_map_command(
    input_data: NotebookLearningInput,
) -> LearningCommandOutput:
    notebook, context = await _notebook_context(input_data.notebook_id)
    topics = await LearningTopic.for_notebook(input_data.notebook_id, "position asc")
    payload = await generate_learning_map(
        notebook.name,
        context,
        [topic.title for topic in topics],
        input_data.model_id,
    )
    await repo_query(
        "DELETE learning_map WHERE notebook = $notebook",
        {"notebook": ensure_record_id(input_data.notebook_id)},
    )
    record = LearningMap(
        notebook=input_data.notebook_id,
        owner=input_data.owner_id,
        **payload.model_dump(),
    )
    await record.save()
    return LearningCommandOutput(
        success=True,
        notebook_id=input_data.notebook_id,
        record_id=record.id,
        count=len(payload.nodes),
    )


@command("generate_learning_exam", app="open_notebook", retry=LEARNING_RETRY)
async def generate_learning_exam_command(
    input_data: LearningExamInput,
) -> LearningCommandOutput:
    notebook, context = await _notebook_context(input_data.notebook_id)
    topics = await LearningTopic.for_notebook(input_data.notebook_id, "position asc")
    payload = await generate_exam(
        notebook.name,
        context,
        [topic.title for topic in topics],
        input_data.config,
        input_data.model_id,
    )
    exam = LearningExam(
        notebook=input_data.notebook_id,
        owner=input_data.owner_id,
        title=payload.title,
        status="draft",
        config=input_data.config,
        total_points=sum(question.points for question in payload.questions),
    )
    await exam.save()
    if not exam.id:
        raise ValueError("Exam could not be persisted")
    for position, question in enumerate(payload.questions):
        record = LearningQuestion(
            notebook=input_data.notebook_id,
            owner=input_data.owner_id,
            exam=exam.id,
            position=position,
            **question.model_dump(by_alias=False),
        )
        await record.save()
    return LearningCommandOutput(
        success=True,
        notebook_id=input_data.notebook_id,
        record_id=exam.id,
        count=len(payload.questions),
    )


@command("grade_learning_exam", app="open_notebook", retry=LEARNING_RETRY)
async def grade_learning_exam_command(
    input_data: GradeLearningExamInput,
) -> LearningCommandOutput:
    exam = await LearningExam.get(input_data.exam_id)
    questions = await exam.get_questions()
    answer_rows = await repo_query(
        "SELECT * FROM learning_answer WHERE exam = $exam",
        {"exam": ensure_record_id(input_data.exam_id)},
    )
    answers = {str(row["question"]): LearningAnswer(**row) for row in answer_rows}
    await repo_query(
        "DELETE learning_mistake WHERE exam = $exam",
        {"exam": ensure_record_id(input_data.exam_id)},
    )
    total_score = 0.0
    for question in questions:
        if not question.id:
            continue
        answer = answers.get(question.id)
        response = answer.response if answer else None
        question_data = question.model_dump()
        if response in (None, "", []):
            grade = {"is_correct": False, "score": 0.0, "feedback": "No answer"}
        elif question.question_type in OBJECTIVE_TYPES:
            grade = score_objective(
                question.question_type, question.answer, response, question.points
            )
        else:
            grade = await grade_subjective(
                question_data, response, question.points, input_data.model_id
            )
        if answer is None:
            answer = LearningAnswer(
                exam=input_data.exam_id,
                question=question.id,
                owner=input_data.owner_id,
                response=response,
            )
        answer.is_correct = bool(grade["is_correct"])
        answer.score = float(grade["score"])
        answer.feedback = str(grade["feedback"])
        answer.grading_details = grade
        await answer.save()
        total_score += answer.score

        if not answer.is_correct:
            remediation = await generate_remediation(
                question_data, response, input_data.model_id
            )
            mistake = LearningMistake(
                notebook=exam.notebook,
                owner=input_data.owner_id,
                exam=input_data.exam_id,
                question=question.id,
                topic_title=question.topic,
                question_type=question.question_type,
                prompt=question.prompt,
                correct_answer=question.answer,
                user_answer=response,
                analysis=remediation.analysis,
                solution_one=remediation.solution_one,
                solution_two=remediation.solution_two,
                reinforcement_question=remediation.reinforcement.model_dump(
                    by_alias=False
                ),
            )
            await mistake.save()

    exam.status = "submitted"
    exam.score = total_score
    exam.submitted_at = datetime.now(timezone.utc)
    await exam.save()
    return LearningCommandOutput(
        success=True,
        notebook_id=exam.notebook,
        record_id=exam.id,
        count=len(questions),
    )


@command("generate_learning_reflection", app="open_notebook", retry=LEARNING_RETRY)
async def generate_learning_reflection_command(
    input_data: NotebookLearningInput,
) -> LearningCommandOutput:
    notebook = await Notebook.get(input_data.notebook_id)
    exams = await LearningExam.for_notebook(input_data.notebook_id, "created asc")
    mistakes = await LearningMistake.for_notebook(
        input_data.notebook_id, "created asc"
    )
    exam_evidence = [
        {
            "title": exam.title,
            "score": exam.score or 0,
            "total": exam.total_points,
        }
        for exam in exams
        if exam.status == "submitted"
    ]
    mistake_evidence = [
        {
            "topic": mistake.topic_title,
            "prompt": mistake.prompt[:500],
            "analysis": mistake.analysis[:800],
            "status": mistake.status,
            "attempts": mistake.reinforcement_attempts,
        }
        for mistake in mistakes
    ]
    payload = await generate_reflection(
        notebook.name, exam_evidence, mistake_evidence, input_data.model_id
    )
    await repo_query(
        "DELETE learning_reflection WHERE notebook = $notebook",
        {"notebook": ensure_record_id(input_data.notebook_id)},
    )
    record = LearningReflection(
        notebook=input_data.notebook_id,
        owner=input_data.owner_id,
        **payload.model_dump(),
    )
    await record.save()
    return LearningCommandOutput(
        success=True,
        notebook_id=input_data.notebook_id,
        record_id=record.id,
        count=len(payload.action_plan),
    )

