"""Request models for notebook learning APIs."""

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class LearningGenerateRequest(BaseModel):
    model_id: Optional[str] = None


class LearningExamGenerateRequest(LearningGenerateRequest):
    mode: Literal["quick", "advanced"] = "quick"
    topic_ids: list[str] = Field(default_factory=list, max_length=20)
    question_types: list[
        Literal[
            "single_choice",
            "multiple_choice",
            "true_false",
            "fill_blank",
            "short_answer",
            "essay",
        ]
    ] = Field(default_factory=list, max_length=6)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    count: int = Field(default=10, ge=1, le=30)
    duration_minutes: int = Field(default=20, ge=0, le=180)


class LearningTopicUpdateRequest(BaseModel):
    status: Literal["not_started", "learning", "needs_review", "mastered"]


class LearningAnswerRequest(BaseModel):
    question_id: str
    response: Any


class LearningSubmitRequest(BaseModel):
    model_id: Optional[str] = None

