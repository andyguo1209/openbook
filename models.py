"""Persistent OpenBook domain models."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def utcnow() -> datetime:
    # Store naive UTC consistently across SQLite and MySQL DATETIME columns.
    return datetime.now(UTC).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="learner")
    status: Mapped[str] = mapped_column(String(20), default="active")
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    sessions: Mapped[list["AuthSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    knowledge_bases: Mapped[list["KnowledgeBase"]] = relationship(back_populates="owner", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("role IN ('admin', 'learner')", name="ck_users_role"),
        CheckConstraint("status IN ('active', 'disabled')", name="ck_users_status"),
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")


class KnowledgeBase(Base):
    __tablename__ = "knowledge_bases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(500), default="")
    active_step: Mapped[str] = mapped_column(String(20), default="sources")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    owner: Mapped[User] = relationship(back_populates="knowledge_bases")
    sources: Mapped[list["Source"]] = relationship(back_populates="knowledge_base", cascade="all, delete-orphan")
    messages: Mapped[list["ChatMessage"]] = relationship(back_populates="knowledge_base", cascade="all, delete-orphan")
    topics: Mapped[list["LearningTopic"]] = relationship(back_populates="knowledge_base", cascade="all, delete-orphan")
    learning_map: Mapped[Optional["LearningMap"]] = relationship(back_populates="knowledge_base", cascade="all, delete-orphan", uselist=False)
    learning_reflection: Mapped[Optional["LearningReflection"]] = relationship(back_populates="knowledge_base", cascade="all, delete-orphan", uselist=False)
    exams: Mapped[list["Exam"]] = relationship(back_populates="knowledge_base", cascade="all, delete-orphan")
    mistakes: Mapped[list["Mistake"]] = relationship(back_populates="knowledge_base", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("active_step IN ('sources', 'learn', 'assess', 'reinforce')", name="ck_knowledge_bases_step"),
        Index("ix_knowledge_bases_user_updated", "user_id", "updated_at"),
    )


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(160))
    url: Mapped[Optional[str]] = mapped_column(String(2000), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    content: Mapped[Optional[str]] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), nullable=True)
    file_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    original_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    external_task_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="sources")

    __table_args__ = (
        CheckConstraint("kind IN ('url', 'file', 'text')", name="ck_sources_kind"),
        CheckConstraint("status IN ('pending', 'processing', 'ready', 'failed')", name="ck_sources_status"),
        Index("ix_sources_kb_created", "knowledge_base_id", "created_at"),
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="messages")

    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_chat_messages_role"),
        Index("ix_chat_messages_kb_created", "knowledge_base_id", "created_at"),
    )


class LearningTopic(Base):
    __tablename__ = "learning_topics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    summary: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    order_index: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="not_started")
    mastery_score: Mapped[int] = mapped_column(Integer, default=0)
    source_titles_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="topics")

    __table_args__ = (
        CheckConstraint("status IN ('not_started', 'learning', 'needs_review', 'mastered')", name="ck_learning_topics_status"),
        CheckConstraint("mastery_score >= 0 AND mastery_score <= 100", name="ck_learning_topics_mastery"),
        UniqueConstraint("knowledge_base_id", "order_index", name="uq_learning_topics_order"),
    )


class LearningMap(Base):
    __tablename__ = "learning_maps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), unique=True, index=True)
    summary: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    nodes_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    edges_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    strategies_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="learning_map")


class LearningReflection(Base):
    __tablename__ = "learning_reflections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), unique=True, index=True)
    evidence_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    patterns_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    techniques_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    action_plan_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    source_exam_count: Mapped[int] = mapped_column(Integer, default=0)
    source_mistake_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="learning_reflection")


class Exam(Base):
    __tablename__ = "exams"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(24), default="in_progress")
    config_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="{}")
    total_points: Mapped[float] = mapped_column(Float, default=0)
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=20)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="exams")
    questions: Mapped[list["Question"]] = relationship(back_populates="exam", cascade="all, delete-orphan", order_by="Question.order_index")
    answers: Mapped[list["ExamAnswer"]] = relationship(back_populates="exam", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("status IN ('in_progress', 'submitted')", name="ck_exams_status"),
        Index("ix_exams_kb_created", "knowledge_base_id", "created_at"),
    )


class Question(Base):
    __tablename__ = "questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    exam_id: Mapped[str] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    topic_id: Mapped[Optional[str]] = mapped_column(ForeignKey("learning_topics.id", ondelete="SET NULL"), nullable=True, index=True)
    topic_title: Mapped[str] = mapped_column(String(160))
    order_index: Mapped[int] = mapped_column(Integer)
    question_type: Mapped[str] = mapped_column(String(30))
    difficulty: Mapped[str] = mapped_column(String(20), default="medium")
    prompt: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    options_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    answer_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    rubric_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    explanation: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="")
    source_title: Mapped[str] = mapped_column(String(180), default="")
    points: Mapped[float] = mapped_column(Float, default=10)

    exam: Mapped[Exam] = relationship(back_populates="questions")
    answers: Mapped[list["ExamAnswer"]] = relationship(back_populates="question", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("question_type IN ('single_choice', 'multiple_choice', 'true_false', 'fill_blank', 'short_answer', 'essay')", name="ck_questions_type"),
        CheckConstraint("difficulty IN ('easy', 'medium', 'hard')", name="ck_questions_difficulty"),
        UniqueConstraint("exam_id", "order_index", name="uq_questions_exam_order"),
    )


class ExamAnswer(Base):
    __tablename__ = "exam_answers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    exam_id: Mapped[str] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    response_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    is_correct: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    feedback: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    graded_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    exam: Mapped[Exam] = relationship(back_populates="answers")
    question: Mapped[Question] = relationship(back_populates="answers")

    __table_args__ = (UniqueConstraint("exam_id", "question_id", name="uq_exam_answers_question"),)


class Mistake(Base):
    __tablename__ = "mistakes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), unique=True, index=True)
    topic_title: Mapped[str] = mapped_column(String(160))
    prompt: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    user_answer_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    correct_answer_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    analysis: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    solution_one: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    solution_two: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    status: Mapped[str] = mapped_column(String(20), default="needs_review")
    reinforcement_attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    mastered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="mistakes")
    reinforcements: Mapped[list["ReinforcementQuestion"]] = relationship(back_populates="mistake", cascade="all, delete-orphan", order_by="ReinforcementQuestion.attempt_number")

    __table_args__ = (
        CheckConstraint("status IN ('needs_review', 'mastered')", name="ck_mistakes_status"),
        CheckConstraint("reinforcement_attempts >= 0 AND reinforcement_attempts <= 3", name="ck_mistakes_attempts"),
        Index("ix_mistakes_kb_status", "knowledge_base_id", "status"),
    )


class ReinforcementQuestion(Base):
    __tablename__ = "reinforcement_questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    mistake_id: Mapped[str] = mapped_column(ForeignKey("mistakes.id", ondelete="CASCADE"), index=True)
    attempt_number: Mapped[int] = mapped_column(Integer)
    question_type: Mapped[str] = mapped_column(String(30))
    prompt: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    options_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    answer_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"))
    rubric_json: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="[]")
    difficulty: Mapped[str] = mapped_column(String(20), default="hard")
    points: Mapped[float] = mapped_column(Float, default=10)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    user_answer_json: Mapped[Optional[str]] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), nullable=True)
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    feedback: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT, "mysql"), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    answered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    mistake: Mapped[Mistake] = relationship(back_populates="reinforcements")

    __table_args__ = (
        CheckConstraint("question_type IN ('single_choice', 'multiple_choice', 'true_false', 'fill_blank', 'short_answer', 'essay')", name="ck_reinforcement_type"),
        CheckConstraint("difficulty IN ('medium', 'hard')", name="ck_reinforcement_difficulty"),
        CheckConstraint("status IN ('pending', 'correct', 'incorrect')", name="ck_reinforcement_status"),
        UniqueConstraint("mistake_id", "attempt_number", name="uq_reinforcement_attempt"),
    )
