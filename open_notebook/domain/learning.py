"""Notebook-scoped learning, assessment, and reflection domain models."""

from __future__ import annotations

from typing import Any, ClassVar, Literal, Optional, TypeVar

from pydantic import Field, field_validator

from open_notebook.database.repository import ensure_record_id, repo_query
from open_notebook.domain.base import ObjectModel

LearningStatus = Literal["not_started", "learning", "needs_review", "mastered"]
ExamStatus = Literal["draft", "in_progress", "submitted"]
QuestionType = Literal[
    "single_choice",
    "multiple_choice",
    "true_false",
    "fill_blank",
    "short_answer",
    "essay",
]
Difficulty = Literal["easy", "medium", "hard"]

TNotebookScoped = TypeVar("TNotebookScoped", bound="NotebookScopedModel")


class NotebookScopedModel(ObjectModel):
    """Base model for records owned by a notebook and, after migration, a user."""

    notebook: str
    owner: Optional[str] = None

    def _prepare_save_data(self) -> dict[str, Any]:
        data = super()._prepare_save_data()
        data["notebook"] = ensure_record_id(data["notebook"])
        if data.get("owner"):
            data["owner"] = ensure_record_id(data["owner"])
        return data

    @classmethod
    async def for_notebook(
        cls: type[TNotebookScoped], notebook_id: str, order_by: str = "created asc"
    ) -> list[TNotebookScoped]:
        validated_order = cls._validate_order_by(order_by)
        rows = await repo_query(
            f"SELECT * FROM {cls.table_name} WHERE notebook = $notebook ORDER BY {validated_order}",
            {"notebook": ensure_record_id(notebook_id)},
        )
        return [cls(**row) for row in rows]


class LearningTopic(NotebookScopedModel):
    """A sequenced knowledge topic extracted from notebook sources."""

    table_name: ClassVar[str] = "learning_topic"
    title: str
    summary: str
    source_titles: list[str] = Field(default_factory=list)
    status: LearningStatus = "not_started"
    position: int

    @field_validator("title", "summary")
    @classmethod
    def text_must_not_be_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("learning topic text cannot be empty")
        return value


class LearningMap(NotebookScopedModel):
    """A validated concept map and learning strategies for one notebook."""

    table_name: ClassVar[str] = "learning_map"
    summary: str
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)
    strategies: list[str] = Field(default_factory=list)

    @classmethod
    async def for_notebook_one(cls, notebook_id: str) -> Optional["LearningMap"]:
        rows = await cls.for_notebook(notebook_id)
        return rows[0] if rows else None


class LearningExam(NotebookScopedModel):
    """A generated assessment and its aggregate submission result."""

    table_name: ClassVar[str] = "learning_exam"
    title: str
    status: ExamStatus = "draft"
    config: dict[str, Any] = Field(default_factory=dict)
    total_points: float = 0
    score: Optional[float] = None
    submitted_at: Optional[Any] = None

    async def get_questions(self) -> list["LearningQuestion"]:
        if not self.id:
            return []
        rows = await repo_query(
            "SELECT * FROM learning_question WHERE exam = $exam ORDER BY position ASC",
            {"exam": ensure_record_id(self.id)},
        )
        return [LearningQuestion(**row) for row in rows]


class LearningQuestion(NotebookScopedModel):
    """One question with a server-only answer and rubric."""

    table_name: ClassVar[str] = "learning_question"
    exam: str
    position: int
    question_type: QuestionType
    topic: str
    difficulty: Difficulty = "medium"
    prompt: str
    options: list[str] = Field(default_factory=list)
    answer: Any
    rubric: list[dict[str, Any]] = Field(default_factory=list)
    explanation: str = ""
    source_title: Optional[str] = None
    points: float

    def _prepare_save_data(self) -> dict[str, Any]:
        data = super()._prepare_save_data()
        data["exam"] = ensure_record_id(data["exam"])
        return data

    @field_validator("points")
    @classmethod
    def points_must_be_positive(cls, value: float) -> float:
        if value <= 0 or value > 100:
            raise ValueError("question points must be between 0 and 100")
        return value


class LearningAnswer(ObjectModel):
    """A learner response and its grading result."""

    table_name: ClassVar[str] = "learning_answer"
    exam: str
    question: str
    owner: Optional[str] = None
    response: Any = None
    is_correct: Optional[bool] = None
    score: Optional[float] = None
    feedback: Optional[str] = None
    grading_details: Optional[dict[str, Any]] = None

    def _prepare_save_data(self) -> dict[str, Any]:
        data = super()._prepare_save_data()
        data["exam"] = ensure_record_id(data["exam"])
        data["question"] = ensure_record_id(data["question"])
        if data.get("owner"):
            data["owner"] = ensure_record_id(data["owner"])
        return data


class LearningMistake(NotebookScopedModel):
    """A persisted mistake with remediation and harder transfer question."""

    table_name: ClassVar[str] = "learning_mistake"
    exam: str
    question: str
    topic_title: str
    question_type: str
    prompt: str
    correct_answer: Any
    user_answer: Any = None
    analysis: str
    solution_one: str
    solution_two: str
    reinforcement_question: dict[str, Any]
    status: Literal["needs_review", "mastered"] = "needs_review"
    reinforcement_attempts: int = 0

    def _prepare_save_data(self) -> dict[str, Any]:
        data = super()._prepare_save_data()
        data["exam"] = ensure_record_id(data["exam"])
        data["question"] = ensure_record_id(data["question"])
        return data


class ReinforcementAttempt(ObjectModel):
    """One submitted answer to a mistake's transfer question."""

    table_name: ClassVar[str] = "reinforcement_attempt"
    mistake: str
    owner: Optional[str] = None
    response: Any = None
    is_correct: bool
    score: float
    feedback: str

    def _prepare_save_data(self) -> dict[str, Any]:
        data = super()._prepare_save_data()
        data["mistake"] = ensure_record_id(data["mistake"])
        if data.get("owner"):
            data["owner"] = ensure_record_id(data["owner"])
        return data


class LearningReflection(NotebookScopedModel):
    """Evidence-backed learning-method reflection for one notebook."""

    table_name: ClassVar[str] = "learning_reflection"
    evidence: list[str] = Field(default_factory=list)
    patterns: list[dict[str, str]] = Field(default_factory=list)
    techniques: list[dict[str, str]] = Field(default_factory=list)
    action_plan: list[dict[str, str]] = Field(default_factory=list)

    @classmethod
    async def for_notebook_one(
        cls, notebook_id: str
    ) -> Optional["LearningReflection"]:
        rows = await cls.for_notebook(notebook_id)
        return rows[0] if rows else None

