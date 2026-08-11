"""Streaming client for the configured HKGAI context model."""

from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator


def create_ssl_context() -> ssl.SSLContext:
    """Build a verified TLS context, falling back to certifi on bare Python installs."""
    default_paths = ssl.get_default_verify_paths()
    if default_paths.cafile:
        return ssl.create_default_context()

    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


def load_dotenv(path: Path | None = None) -> None:
    """Load simple KEY=VALUE entries without an external dependency."""
    env_path = path or Path(__file__).with_name(".env")
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class ContextModelConfig:
    token: str
    base_url: str = "https://external-api-platform.hkgai.net/v1"
    publisher: str = "google"
    model: str = "gemini-3.1-pro-preview"
    temperature: float = 0.7
    top_p: float = 1.0
    presence_penalty: float = 0.0
    frequency_penalty: float = 0.0
    debug: bool = True

    @classmethod
    def from_env(cls) -> "ContextModelConfig":
        load_dotenv()
        token = os.environ.get("HKGAI_API_TOKEN", "").strip()
        if not token:
            raise RuntimeError("HKGAI_API_TOKEN is not configured")
        return cls(
            token=token,
            base_url=os.environ.get("CONTEXT_MODEL_BASE_URL", cls.base_url).rstrip("/"),
            publisher=os.environ.get("CONTEXT_MODEL_PUBLISHER", cls.publisher),
            model=os.environ.get("CONTEXT_MODEL_NAME", cls.model),
            temperature=float(os.environ.get("CONTEXT_MODEL_TEMPERATURE", cls.temperature)),
            top_p=float(os.environ.get("CONTEXT_MODEL_TOP_P", cls.top_p)),
            presence_penalty=float(
                os.environ.get("CONTEXT_MODEL_PRESENCE_PENALTY", cls.presence_penalty)
            ),
            frequency_penalty=float(
                os.environ.get("CONTEXT_MODEL_FREQUENCY_PENALTY", cls.frequency_penalty)
            ),
            debug=os.environ.get("CONTEXT_MODEL_DEBUG", "true").lower()
            in {"1", "true", "yes", "on"},
        )

    @property
    def stream_url(self) -> str:
        return (
            f"{self.base_url}/publishers/{self.publisher}/models/"
            f"{self.model}:streamGenerateContent?alt=sse"
        )


class ContextModelClient:
    def __init__(self, config: ContextModelConfig | None = None) -> None:
        self.config = config or ContextModelConfig.from_env()

    def stream_generate(self, contents: list[dict]) -> Iterator[dict]:
        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": self.config.temperature,
                "topP": self.config.top_p,
                "presencePenalty": self.config.presence_penalty,
                "frequencyPenalty": self.config.frequency_penalty,
            },
        }
        request = urllib.request.Request(
            self.config.stream_url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.config.token}",
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "X-Playground-Debug": str(self.config.debug).lower(),
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(
                request,
                timeout=120,
                context=create_ssl_context(),
            ) as response:
                for raw_line in response:
                    line = raw_line.decode("utf-8").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data and data != "[DONE]":
                        yield json.loads(data)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Context model HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"Context model connection failed: {error.reason}") from error

    def stream_text(self, contents: list[dict]) -> Iterator[str]:
        for event in self.stream_generate(contents):
            for candidate in event.get("candidates", []):
                content = candidate.get("content", {})
                for part in content.get("parts", []):
                    text = part.get("text")
                    if text:
                        yield text

    def generate_text(self, contents: list[dict]) -> str:
        return "".join(self.stream_text(contents))


def user_message(text: str) -> dict:
    return {"role": "user", "parts": [{"text": text}]}


def conversation(messages: Iterable[tuple[str, str]]) -> list[dict]:
    """Convert (role, text) pairs into Gemini-compatible context contents."""
    return [
        {"role": role, "parts": [{"text": text}]}
        for role, text in messages
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Call the configured context model")
    parser.add_argument("prompt", help="User prompt")
    args = parser.parse_args()

    try:
        for chunk in ContextModelClient().stream_text([user_message(args.prompt)]):
            print(chunk, end="", flush=True)
        print()
    except (RuntimeError, ValueError, json.JSONDecodeError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
