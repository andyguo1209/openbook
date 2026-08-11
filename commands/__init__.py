"""Surreal-commands integration for Open Notebook"""

# The worker starts via `surreal-commands-worker --import-modules commands`,
# so this package is imported before the worker connects to SurrealDB. Inject
# the internal DB hosts into no_proxy first so the DB websocket is never
# tunnelled through a configured HTTP proxy (issue #1160).
from open_notebook.utils.proxy import ensure_internal_no_proxy

ensure_internal_no_proxy()

from .embedding_commands import (
    embed_insight_command,
    embed_note_command,
    embed_source_command,
    rebuild_embeddings_command,
)
from .learning_commands import (
    generate_learning_exam_command,
    generate_learning_map_command,
    generate_learning_plan_command,
    generate_learning_reflection_command,
    grade_learning_exam_command,
)
from .podcast_commands import generate_podcast_command
from .source_commands import process_source_command

__all__ = [
    # Embedding commands
    "embed_note_command",
    "embed_insight_command",
    "embed_source_command",
    "rebuild_embeddings_command",
    # Other commands
    "generate_podcast_command",
    "generate_learning_plan_command",
    "generate_learning_map_command",
    "generate_learning_exam_command",
    "grade_learning_exam_command",
    "generate_learning_reflection_command",
    "process_source_command",
]
