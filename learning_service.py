"""Structured AI generation and scoring for the OpenBook learning loop."""

from __future__ import annotations

import json
import re
from typing import Any, Callable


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


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def json_loads(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback


def extract_json(text: str) -> dict:
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip(), flags=re.IGNORECASE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("AI response did not contain a JSON object")
    payload = json.loads(cleaned[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("AI response must be a JSON object")
    return payload


def call_structured(client, prompt: str, validator: Callable[[dict], Any]) -> Any:
    last_error: Exception | None = None
    request = prompt + "\n\n只输出合法 JSON，不要使用 Markdown 代码块。"
    for attempt in range(2):
        try:
            return validator(extract_json(client.generate_text([{"role": "user", "parts": [{"text": request}]}])))
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            last_error = error
            request = (
                prompt
                + "\n\n上一次输出无法通过校验："
                + str(error)[:300]
                + "。请修正并只输出符合要求的完整 JSON。"
            )
    raise ValueError(f"AI structured output failed validation: {last_error}")


def source_context(sources, maximum: int = 90_000) -> str:
    remaining = maximum
    sections = []
    for index, source in enumerate(sources):
        if remaining <= 0:
            break
        content = str(getattr(source, "content", "") or "")
        excerpt = content[: min(30_000, remaining)]
        remaining -= len(excerpt)
        sections.append(f"[资料 {index + 1}] {getattr(source, 'title', '未命名资料')}\n{excerpt}")
    return "\n\n---\n\n".join(sections)


def generate_learning_plan(client, knowledge_title: str, sources) -> list[dict]:
    prompt = f"""你是课程设计专家。请根据知识库《{knowledge_title}》的资料生成循序渐进的学习路径。
要求 3-12 个知识点，顺序从基础到迁移；每项包含 title、summary、source_titles。
输出结构：{{"topics":[{{"title":"...","summary":"...","source_titles":["资料标题"]}}]}}。

资料：
{source_context(sources)}"""

    def validate(payload: dict) -> list[dict]:
        raw_topics = payload.get("topics")
        if not isinstance(raw_topics, list) or not 3 <= len(raw_topics) <= 12:
            raise ValueError("topics must contain 3 to 12 items")
        topics = []
        for item in raw_topics:
            if not isinstance(item, dict):
                raise ValueError("each topic must be an object")
            title = str(item.get("title") or "").strip()[:160]
            summary = str(item.get("summary") or "").strip()
            source_titles = [str(value).strip()[:180] for value in item.get("source_titles", []) if str(value).strip()]
            if not title or not summary:
                raise ValueError("topic title and summary are required")
            topics.append({"title": title, "summary": summary, "source_titles": source_titles[:8]})
        return topics

    return call_structured(client, prompt, validate)


def generate_learning_map(client, knowledge_title: str, sources, topics) -> dict:
    topic_titles = [str(getattr(topic, "title", "")).strip() for topic in topics if str(getattr(topic, "title", "")).strip()]
    prompt = f"""你是自学课程架构师。根据知识库《{knowledge_title}》和已经提取的知识点，生成一张帮助学生快速建立全貌的思维导图。
导图必须包含 4-24 个节点，节点从总览到概念、方法和应用分层；关系必须真实反映资料中的先修、包含、关联或应用关系。
节点字段：id（简短 ASCII 标识）、title、summary、level（0-3）、topic_title（若对应现有知识点则使用其原始标题，否则为空）。
关系字段：source、target、relationship；relationship 只能是 prerequisite、contains、related、application。
另给出 3-5 条可执行的自学策略。
现有知识点：{', '.join(topic_titles)}
输出：{{"summary":"教材全貌摘要","nodes":[...],"edges":[...],"strategies":["..."]}}。

资料：
{source_context(sources)}"""

    def validate(payload: dict) -> dict:
        raw_nodes = payload.get("nodes")
        raw_edges = payload.get("edges")
        if not isinstance(raw_nodes, list) or not 4 <= len(raw_nodes) <= 24:
            raise ValueError("nodes must contain 4 to 24 items")
        nodes = []
        ids: set[str] = set()
        for item in raw_nodes:
            if not isinstance(item, dict):
                raise ValueError("each map node must be an object")
            node_id = re.sub(r"[^a-zA-Z0-9_-]", "-", str(item.get("id") or "").strip())[:50].strip("-")
            title = str(item.get("title") or "").strip()[:160]
            summary = str(item.get("summary") or "").strip()
            if not node_id or node_id in ids or not title or not summary:
                raise ValueError("map nodes need unique ids, titles, and summaries")
            ids.add(node_id)
            topic_title = str(item.get("topic_title") or "").strip()[:160]
            if topic_title and topic_title not in topic_titles:
                topic_title = ""
            nodes.append({
                "id": node_id,
                "title": title,
                "summary": summary,
                "level": max(0, min(3, int(item.get("level") or 0))),
                "topic_title": topic_title,
            })
        if not isinstance(raw_edges, list) or not raw_edges:
            raise ValueError("the map needs at least one relationship")
        edges = []
        seen_edges: set[tuple[str, str, str]] = set()
        allowed_relationships = {"prerequisite", "contains", "related", "application"}
        for item in raw_edges:
            if not isinstance(item, dict):
                raise ValueError("each map edge must be an object")
            source = str(item.get("source") or "").strip()
            target = str(item.get("target") or "").strip()
            relationship = str(item.get("relationship") or "related").strip()
            key = (source, target, relationship)
            if source not in ids or target not in ids or source == target:
                raise ValueError("map relationships must reference two known nodes")
            if relationship not in allowed_relationships or key in seen_edges:
                continue
            seen_edges.add(key)
            edges.append({"source": source, "target": target, "relationship": relationship})
        if not edges:
            raise ValueError("the map needs at least one valid relationship")
        strategies = [str(value).strip() for value in payload.get("strategies", []) if str(value).strip()]
        if not 3 <= len(strategies) <= 5:
            raise ValueError("strategies must contain 3 to 5 items")
        summary = str(payload.get("summary") or "").strip()
        if not summary:
            raise ValueError("map summary is required")
        return {"summary": summary, "nodes": nodes, "edges": edges, "strategies": strategies}

    return call_structured(client, prompt, validate)


def normalize_question(item: dict, default_difficulty: str = "medium") -> dict:
    question_type = str(item.get("type") or item.get("question_type") or "").strip()
    if question_type not in QUESTION_TYPES:
        raise ValueError(f"unsupported question type: {question_type}")
    prompt = str(item.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("question prompt is required")
    difficulty = str(item.get("difficulty") or default_difficulty).strip()
    if difficulty not in DIFFICULTIES:
        difficulty = default_difficulty
    options = item.get("options") or []
    if not isinstance(options, list):
        raise ValueError("options must be an array")
    options = [str(value).strip() for value in options if str(value).strip()]
    answer = item.get("answer")
    if question_type == "single_choice":
        answer = str(answer or "").strip()
        if len(options) < 2 or answer not in options:
            raise ValueError("single-choice answer must be one of the options")
    elif question_type == "multiple_choice":
        if not isinstance(answer, list):
            raise ValueError("multiple-choice answer must be an array")
        answer = [str(value).strip() for value in answer]
        if not answer or any(value not in options for value in answer):
            raise ValueError("multiple-choice answers must be options")
    elif question_type == "true_false":
        if not isinstance(answer, bool):
            raise ValueError("true-false answer must be boolean")
    elif question_type == "fill_blank":
        accepted = answer.get("accepted", []) if isinstance(answer, dict) else answer
        if isinstance(accepted, str):
            accepted = [accepted]
        if not isinstance(accepted, list) or not accepted:
            raise ValueError("fill-blank answer must provide accepted values")
        accepted = [str(value).strip() for value in accepted if str(value).strip()]
        answer = {"canonical": accepted[0], "accepted": accepted}
    else:
        answer = str(answer or "").strip()
        if not answer:
            raise ValueError("subjective question needs a reference answer")
    rubric = item.get("rubric") or []
    if not isinstance(rubric, list):
        rubric = []
    normalized_rubric = []
    for value in rubric:
        if isinstance(value, dict) and str(value.get("point") or "").strip():
            normalized_rubric.append({"point": str(value["point"]).strip(), "score": float(value.get("score") or 0)})
    points = float(item.get("points") or 10)
    if points <= 0 or points > 100:
        raise ValueError("question points must be between 1 and 100")
    return {
        "type": question_type,
        "topic": str(item.get("topic") or "综合知识点").strip()[:160],
        "difficulty": difficulty,
        "prompt": prompt,
        "options": options,
        "answer": answer,
        "rubric": normalized_rubric,
        "explanation": str(item.get("explanation") or "").strip(),
        "source_title": str(item.get("source_title") or "").strip()[:180],
        "points": points,
    }


def generate_exam(client, knowledge_title: str, sources, topics, config: dict) -> dict:
    count = int(config.get("count") or 10)
    types = [value for value in config.get("question_types", []) if value in QUESTION_TYPES] or sorted(QUESTION_TYPES)
    difficulty = config.get("difficulty") if config.get("difficulty") in DIFFICULTIES else "medium"
    selected_topics = [topic.title for topic in topics] or ["综合知识点"]
    prompt = f"""你是严谨的命题专家。基于知识库《{knowledge_title}》生成一份可自动评分的试卷。
必须恰好生成 {count} 题；允许题型：{', '.join(types)}；整体难度：{difficulty}；覆盖知识点：{', '.join(selected_topics)}。
每题字段：type、topic、difficulty、prompt、options、answer、rubric、explanation、source_title、points。
题型只能是 single_choice、multiple_choice、true_false、fill_blank、short_answer、essay。
选择题 options 与 answer 使用完整选项文本；判断题 answer 为布尔值；填空题 answer 为 {{"accepted":["等价答案"]}}；主观题 answer 为参考答案，rubric 为 [{{"point":"评分点","score":分值}}]。
所有题目必须能从资料推出，不得考查资料外事实。总分由各题 points 相加。
输出：{{"title":"试卷标题","questions":[...]}}。

资料：
{source_context(sources)}"""

    def validate(payload: dict) -> dict:
        raw = payload.get("questions")
        if not isinstance(raw, list) or len(raw) != count:
            raise ValueError(f"questions must contain exactly {count} items")
        questions = [normalize_question(item, difficulty) for item in raw]
        if any(item["type"] not in types for item in questions):
            raise ValueError("generated question type was not requested")
        return {"title": str(payload.get("title") or f"{knowledge_title} 学习测评").strip()[:180], "questions": questions}

    return call_structured(client, prompt, validate)


def normalized_text(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).casefold()


def score_objective(question_type: str, correct_answer: Any, response: Any, points: float) -> dict:
    if question_type == "multiple_choice":
        correct = {normalized_text(value) for value in (correct_answer or [])}
        actual = {normalized_text(value) for value in (response or [])} if isinstance(response, list) else set()
        is_correct = bool(correct) and correct == actual
    elif question_type == "true_false":
        if isinstance(response, str):
            lowered = response.strip().lower()
            response = lowered in {"true", "1", "正确", "对", "是"} if lowered in {"true", "1", "正确", "对", "是", "false", "0", "错误", "错", "否"} else response
        is_correct = isinstance(response, bool) and response is correct_answer
    elif question_type == "fill_blank":
        accepted = correct_answer.get("accepted", []) if isinstance(correct_answer, dict) else correct_answer
        accepted = accepted if isinstance(accepted, list) else [accepted]
        is_correct = normalized_text(response) in {normalized_text(value) for value in accepted}
    else:
        is_correct = normalized_text(response) == normalized_text(correct_answer)
    return {"is_correct": is_correct, "score": float(points if is_correct else 0), "feedback": "回答正确" if is_correct else "答案不正确"}


def grade_subjective(client, question: dict, response: Any, points: float) -> dict:
    prompt = f"""你是严格但公平的阅卷老师。根据评分点评阅回答，不得加入题目之外的新要求。
题目：{question['prompt']}
参考答案：{question['answer']}
评分点：{json_dumps(question.get('rubric', []))}
满分：{points}
学生回答：{response}
输出：{{"score":数字,"feedback":"具体反馈","covered_points":["已覆盖"],"missing_points":["缺失"]}}。"""

    def validate(payload: dict) -> dict:
        score = max(0.0, min(float(payload.get("score") or 0), float(points)))
        feedback = str(payload.get("feedback") or "").strip()
        if not feedback:
            raise ValueError("grading feedback is required")
        return {
            "is_correct": score >= points * 0.8,
            "score": score,
            "feedback": feedback,
            "covered_points": payload.get("covered_points") or [],
            "missing_points": payload.get("missing_points") or [],
        }

    return call_structured(client, prompt, validate)


def generate_remediation(client, question: dict, response: Any) -> dict:
    prompt = f"""你是错题教练。针对本题错误生成诊断、两种实质不同的解法，以及一道同知识点但更难、换场景的迁移题。
原题：{question['prompt']}
题型：{question['type']}
知识点：{question['topic']}
学生答案：{json_dumps(response)}
正确答案：{json_dumps(question['answer'])}
原解析：{question.get('explanation', '')}
输出：{{"analysis":"错误原因","solution_one":"概念推导解法","solution_two":"替代方法或实例验证","reinforcement":{{题目字段}}}}。
reinforcement 使用 type、topic、difficulty、prompt、options、answer、rubric、explanation、source_title、points；difficulty 必须为 hard，不得只是替换数字。"""

    def validate(payload: dict) -> dict:
        analysis = str(payload.get("analysis") or "").strip()
        one = str(payload.get("solution_one") or "").strip()
        two = str(payload.get("solution_two") or "").strip()
        if not analysis or not one or not two or one == two:
            raise ValueError("analysis and two distinct solutions are required")
        reinforcement = normalize_question(payload.get("reinforcement") or {}, "hard")
        reinforcement["difficulty"] = "hard"
        return {"analysis": analysis, "solution_one": one, "solution_two": two, "reinforcement": reinforcement}

    return call_structured(client, prompt, validate)


def generate_learning_reflection(client, knowledge_title: str, exams, mistakes) -> dict:
    exam_evidence = [
        {
            "title": str(getattr(item, "title", "学习测评")),
            "score": float(getattr(item, "score", 0) or 0),
            "total": float(getattr(item, "total_points", 0) or 0),
        }
        for item in exams
        if getattr(item, "status", "") == "submitted"
    ]
    mistake_evidence = [
        {
            "topic": str(getattr(item, "topic_title", "综合")),
            "prompt": str(getattr(item, "prompt", ""))[:500],
            "analysis": str(getattr(item, "analysis", ""))[:800],
            "status": str(getattr(item, "status", "needs_review")),
            "attempts": int(getattr(item, "reinforcement_attempts", 0) or 0),
        }
        for item in mistakes
    ]
    prompt = f"""你是元认知学习教练。只根据《{knowledge_title}》中的真实测评和错题证据，帮助学生复盘学习方法，而不是重复讲题。
请找出 1-5 个有证据支持的错误模式；给出 2-5 个具体学习技巧，说明适用时机和操作方法；给出 2-5 步下一轮行动计划及可检查的完成标准。
不得进行心理或医学判断，不得编造没有出现在证据中的弱点。
测评证据：{json_dumps(exam_evidence)}
错题证据：{json_dumps(mistake_evidence)}
输出：{{"evidence":["事实摘要"],"patterns":[{{"title":"模式","detail":"说明","evidence":"依据"}}],"techniques":[{{"title":"技巧","when":"何时用","how":"怎么做"}}],"action_plan":[{{"step":"行动","timing":"时间","success_metric":"完成标准"}}]}}。"""

    def normalized_objects(values: Any, fields: tuple[str, ...], label: str, minimum: int, maximum: int) -> list[dict]:
        if not isinstance(values, list) or not minimum <= len(values) <= maximum:
            raise ValueError(f"{label} must contain {minimum} to {maximum} items")
        result = []
        for value in values:
            if not isinstance(value, dict):
                raise ValueError(f"each {label} item must be an object")
            item = {field: str(value.get(field) or "").strip() for field in fields}
            if any(not item[field] for field in fields):
                raise ValueError(f"each {label} item needs {', '.join(fields)}")
            result.append(item)
        return result

    def validate(payload: dict) -> dict:
        evidence = [str(value).strip() for value in payload.get("evidence", []) if str(value).strip()]
        if not 1 <= len(evidence) <= 8:
            raise ValueError("evidence must contain 1 to 8 facts")
        return {
            "evidence": evidence,
            "patterns": normalized_objects(payload.get("patterns"), ("title", "detail", "evidence"), "patterns", 1, 5),
            "techniques": normalized_objects(payload.get("techniques"), ("title", "when", "how"), "techniques", 2, 5),
            "action_plan": normalized_objects(payload.get("action_plan"), ("step", "timing", "success_metric"), "action_plan", 2, 5),
        }

    if not exam_evidence:
        raise ValueError("at least one submitted exam is required")
    return call_structured(client, prompt, validate)
