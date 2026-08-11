"""Structured generation and deterministic scoring for notebook learning loops."""

from __future__ import annotations

import re
from typing import Any, TypeVar

from langchain_core.messages import HumanMessage
from langchain_core.output_parsers.pydantic import PydanticOutputParser
from pydantic import BaseModel, Field, field_validator, model_validator

from open_notebook.ai.provision import provision_langchain_model
from open_notebook.exceptions import InvalidInputError, OpenNotebookError
from open_notebook.utils import clean_thinking_content
from open_notebook.utils.error_classifier import classify_error
from open_notebook.utils.text_utils import extract_text_content

QUESTION_TYPES = {
    "single_choice",
    "multiple_choice",
    "true_false",
    "fill_blank",
    "short_answer",
    "essay",
}
OBJECTIVE_TYPES = {"single_choice", "multiple_choice", "true_false", "fill_blank"}
DIFFICULTIES = {"easy", "medium", "hard"}

TStructured = TypeVar("TStructured", bound=BaseModel)


class GeneratedTopic(BaseModel):
    title: str
    summary: str
    source_titles: list[str] = Field(default_factory=list)

    @field_validator("title", "summary")
    @classmethod
    def required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("topic title and summary are required")
        return value


class LearningPlanPayload(BaseModel):
    topics: list[GeneratedTopic] = Field(min_length=3, max_length=12)


class MapNode(BaseModel):
    id: str
    title: str
    summary: str
    level: int = Field(ge=0, le=3)
    topic_title: str = ""

    @field_validator("id")
    @classmethod
    def normalize_id(cls, value: str) -> str:
        value = re.sub(r"[^a-zA-Z0-9_-]", "-", value.strip())[:50].strip("-")
        if not value:
            raise ValueError("map node id is required")
        return value


class MapEdge(BaseModel):
    source: str
    target: str
    relationship: str

    @field_validator("relationship")
    @classmethod
    def allowed_relationship(cls, value: str) -> str:
        if value not in {"prerequisite", "contains", "related", "application"}:
            raise ValueError("unsupported map relationship")
        return value


class LearningMapPayload(BaseModel):
    summary: str
    nodes: list[MapNode] = Field(min_length=4, max_length=24)
    edges: list[MapEdge] = Field(min_length=1)
    strategies: list[str] = Field(min_length=3, max_length=5)

    @model_validator(mode="after")
    def relationships_reference_known_nodes(self) -> "LearningMapPayload":
        node_ids = [node.id for node in self.nodes]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("map node ids must be unique")
        known = set(node_ids)
        for edge in self.edges:
            if edge.source not in known or edge.target not in known:
                raise ValueError("map relationships must reference known nodes")
            if edge.source == edge.target:
                raise ValueError("map relationship cannot reference itself")
        return self


class RubricPoint(BaseModel):
    point: str
    score: float = Field(ge=0)


class GeneratedQuestion(BaseModel):
    question_type: str = Field(alias="type")
    topic: str
    difficulty: str = "medium"
    prompt: str
    options: list[str] = Field(default_factory=list)
    answer: Any
    rubric: list[RubricPoint] = Field(default_factory=list)
    explanation: str = ""
    source_title: str = ""
    points: float = Field(gt=0, le=100)

    @model_validator(mode="after")
    def validate_question_contract(self) -> "GeneratedQuestion":
        if self.question_type not in QUESTION_TYPES:
            raise ValueError("unsupported question type")
        if self.difficulty not in DIFFICULTIES:
            raise ValueError("unsupported question difficulty")
        if not self.prompt.strip():
            raise ValueError("question prompt is required")
        if self.question_type == "single_choice":
            if len(self.options) < 2 or self.answer not in self.options:
                raise ValueError("single-choice answer must be an option")
        elif self.question_type == "multiple_choice":
            if not isinstance(self.answer, list) or not self.answer:
                raise ValueError("multiple-choice answer must be an array")
            if any(value not in self.options for value in self.answer):
                raise ValueError("multiple-choice answers must be options")
        elif self.question_type == "true_false" and not isinstance(self.answer, bool):
            raise ValueError("true-false answer must be boolean")
        elif self.question_type == "fill_blank":
            accepted = (
                self.answer.get("accepted", [])
                if isinstance(self.answer, dict)
                else self.answer
            )
            if isinstance(accepted, str):
                accepted = [accepted]
            if not isinstance(accepted, list) or not accepted:
                raise ValueError("fill-blank answer must provide accepted values")
            self.answer = {"canonical": accepted[0], "accepted": accepted}
        elif self.question_type in {"short_answer", "essay"}:
            if not str(self.answer or "").strip():
                raise ValueError("subjective question needs a reference answer")
        return self


class ExamPayload(BaseModel):
    title: str
    questions: list[GeneratedQuestion]


class SubjectiveGradePayload(BaseModel):
    score: float
    feedback: str
    covered_points: list[str] = Field(default_factory=list)
    missing_points: list[str] = Field(default_factory=list)


class RemediationPayload(BaseModel):
    analysis: str
    solution_one: str
    solution_two: str
    reinforcement: GeneratedQuestion

    @model_validator(mode="after")
    def solutions_are_distinct(self) -> "RemediationPayload":
        if not self.analysis.strip() or not self.solution_one.strip():
            raise ValueError("analysis and solutions are required")
        if not self.solution_two.strip() or self.solution_one == self.solution_two:
            raise ValueError("two distinct solutions are required")
        self.reinforcement.difficulty = "hard"
        return self


class ReflectionPattern(BaseModel):
    title: str
    detail: str
    evidence: str


class ReflectionTechnique(BaseModel):
    title: str
    when: str
    how: str


class ReflectionAction(BaseModel):
    step: str
    timing: str
    success_metric: str


class LearningReflectionPayload(BaseModel):
    evidence: list[str] = Field(min_length=1, max_length=8)
    patterns: list[ReflectionPattern] = Field(min_length=1, max_length=5)
    techniques: list[ReflectionTechnique] = Field(min_length=2, max_length=5)
    action_plan: list[ReflectionAction] = Field(min_length=2, max_length=5)


async def call_structured(
    prompt: str,
    schema: type[TStructured],
    model_id: str | None = None,
) -> TStructured:
    """Call the platform model provisioner and validate one structured response."""
    parser: PydanticOutputParser[TStructured] = PydanticOutputParser(
        pydantic_object=schema
    )
    last_error: Exception | None = None
    request = f"{prompt}\n\n{parser.get_format_instructions()}"

    for _attempt in range(2):
        try:
            model = await provision_langchain_model(
                request,
                model_id,
                "transformation",
                max_tokens=8000,
                structured={"type": "json"},
            )
            response = await model.ainvoke([HumanMessage(content=request)])
            content = clean_thinking_content(extract_text_content(response.content))
            return parser.parse(content)
        except OpenNotebookError:
            raise
        except Exception as error:
            last_error = error
            request = (
                f"{prompt}\n\nThe previous output failed validation: {str(error)[:300]}. "
                f"Correct it and return only valid JSON.\n\n{parser.get_format_instructions()}"
            )

    error_class, user_message = classify_error(last_error or ValueError("invalid output"))
    raise error_class(user_message) from last_error


async def generate_learning_plan(
    notebook_title: str, context: str, model_id: str | None = None
) -> LearningPlanPayload:
    if not context.strip():
        raise InvalidInputError("Notebook needs processed source content")
    return await call_structured(
        f"""You are a curriculum designer. Based only on the source context for
notebook \"{notebook_title}\", create 3-12 sequenced learning topics from
foundations to transfer. Each topic needs title, summary, and source_titles.

SOURCE CONTEXT:\n{context}""",
        LearningPlanPayload,
        model_id,
    )


async def generate_learning_map(
    notebook_title: str,
    context: str,
    topic_titles: list[str],
    model_id: str | None = None,
) -> LearningMapPayload:
    return await call_structured(
        f"""You are a self-study course architect. Create a concept map for
\"{notebook_title}\" using only the source context. Use 4-24 unique nodes,
levels 0-3, and prerequisite/contains/related/application edges. topic_title
must exactly match one of these existing topics when applicable:
{', '.join(topic_titles)}. Include 3-5 executable learning strategies.

SOURCE CONTEXT:\n{context}""",
        LearningMapPayload,
        model_id,
    )


async def generate_exam(
    notebook_title: str,
    context: str,
    topic_titles: list[str],
    config: dict[str, Any],
    model_id: str | None = None,
) -> ExamPayload:
    count = max(1, min(int(config.get("count") or 10), 30))
    requested_types = [
        value for value in config.get("question_types", []) if value in QUESTION_TYPES
    ] or sorted(QUESTION_TYPES)
    difficulty = config.get("difficulty", "medium")
    if difficulty not in DIFFICULTIES:
        difficulty = "medium"
    payload = await call_structured(
        f"""You are a rigorous assessment designer. Generate exactly {count}
questions for \"{notebook_title}\" using only the source context. Allowed
question types: {', '.join(requested_types)}. Difficulty: {difficulty}.
Topics: {', '.join(topic_titles) or 'comprehensive'}.
Use full option text for choices, boolean answers for true_false, an accepted
array for fill_blank, and reference answer plus rubric for subjective items.

SOURCE CONTEXT:\n{context}""",
        ExamPayload,
        model_id,
    )
    if len(payload.questions) != count:
        raise InvalidInputError(f"Model must generate exactly {count} questions")
    if any(item.question_type not in requested_types for item in payload.questions):
        raise InvalidInputError("Model generated an unrequested question type")
    return payload


def normalized_text(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).casefold()


def score_objective(
    question_type: str, correct_answer: Any, response: Any, points: float
) -> dict[str, Any]:
    """Score objective answers deterministically without sending them to an LLM."""
    if question_type == "multiple_choice":
        correct = {normalized_text(value) for value in (correct_answer or [])}
        actual = (
            {normalized_text(value) for value in response}
            if isinstance(response, list)
            else set()
        )
        is_correct = bool(correct) and correct == actual
    elif question_type == "true_false":
        if isinstance(response, str):
            lowered = response.strip().lower()
            truthy = {"true", "1", "正确", "对", "是"}
            falsy = {"false", "0", "错误", "错", "否"}
            response = True if lowered in truthy else False if lowered in falsy else response
        is_correct = isinstance(response, bool) and response is correct_answer
    elif question_type == "fill_blank":
        accepted = (
            correct_answer.get("accepted", [])
            if isinstance(correct_answer, dict)
            else correct_answer
        )
        accepted = accepted if isinstance(accepted, list) else [accepted]
        is_correct = normalized_text(response) in {
            normalized_text(value) for value in accepted
        }
    else:
        is_correct = normalized_text(response) == normalized_text(correct_answer)
    return {
        "is_correct": is_correct,
        "score": float(points if is_correct else 0),
        "feedback": "Correct" if is_correct else "Incorrect answer",
    }


async def grade_subjective(
    question: dict[str, Any],
    response: Any,
    points: float,
    model_id: str | None = None,
) -> dict[str, Any]:
    payload = await call_structured(
        f"""Grade the learner answer strictly against the supplied rubric.
Question: {question['prompt']}
Reference answer: {question['answer']}
Rubric: {question.get('rubric', [])}
Maximum score: {points}
Learner answer: {response}""",
        SubjectiveGradePayload,
        model_id,
    )
    score = max(0.0, min(payload.score, float(points)))
    return {
        "is_correct": score >= points * 0.8,
        "score": score,
        "feedback": payload.feedback,
        "covered_points": payload.covered_points,
        "missing_points": payload.missing_points,
    }


async def generate_remediation(
    question: dict[str, Any], response: Any, model_id: str | None = None
) -> RemediationPayload:
    return await call_structured(
        f"""Act as a mistake coach. Diagnose the error, provide two materially
different solution approaches, and create one harder transfer question in a
new scenario for the same topic. The transfer question must use the same JSON
question contract and difficulty hard.
Question: {question['prompt']}
Type: {question['question_type']}
Topic: {question['topic']}
Learner answer: {response}
Correct answer: {question['answer']}
Explanation: {question.get('explanation', '')}""",
        RemediationPayload,
        model_id,
    )


async def generate_reflection(
    notebook_title: str,
    exam_evidence: list[dict[str, Any]],
    mistake_evidence: list[dict[str, Any]],
    model_id: str | None = None,
) -> LearningReflectionPayload:
    if not exam_evidence:
        raise InvalidInputError("At least one submitted exam is required")
    return await call_structured(
        f"""Act as a metacognitive learning coach. Based only on the real exam
and mistake evidence for \"{notebook_title}\", identify evidence-backed error
patterns, 2-5 concrete techniques with usage instructions, and a 2-5 step next
action plan with measurable completion criteria. Do not make psychological or
medical claims and do not invent weaknesses.
Exam evidence: {exam_evidence}
Mistake evidence: {mistake_evidence}""",
        LearningReflectionPayload,
        model_id,
    )

