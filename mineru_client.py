"""Minimal MinerU client for OCR-backed document ingestion."""

from __future__ import annotations

import io
import http.client
import json
import os
import re
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from context_model import create_ssl_context, load_dotenv


MAX_RESULT_BYTES = 100_000_000
MAX_MARKDOWN_CHARS = 60_000
TASK_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
RESULT_HOSTS = ("openxlab.org.cn", "mineru.net")
TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}
MODEL_VERSIONS = {"pipeline", "vlm"}
SUSPICIOUS_ASCII_RUN = re.compile(r'''[!"#$%&'()*+,./:;<=>?@\[\\\]^_`{|}~-]{6,}''')
LEGACY_TABLE_LINE = re.compile(
    r"^\[Table\s+(\d+)\s+from\s+page\s+(\d+)\]\s*(.*)$",
    re.IGNORECASE | re.MULTILINE,
)


def read_env_flag(name: str, default: bool = False) -> bool:
    """Read a strict boolean flag so a typo cannot silently alter OCR behavior."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in TRUE_VALUES:
        return True
    if value in FALSE_VALUES:
        return False
    raise RuntimeError(f"{name} must be one of: true, false, 1, 0, yes, no, on, off")


def normalize_mineru_markdown(content: str) -> str:
    """Clean legacy table captions without altering recognized document text."""
    normalized_lines = []
    for line in content.splitlines():
        match = LEGACY_TABLE_LINE.match(line.strip())
        if not match:
            normalized_lines.append(line.rstrip())
            continue
        table_number, page_number, raw_cells = match.groups()
        cells = [cell.strip() for cell in raw_cells.split("|")]
        cells = [cell for cell in cells if cell and not re.fullmatch(r"-+", cell)]
        caption = f"表格 {table_number}（第 {page_number} 页）"
        normalized_lines.append(f"> {caption}{'：' + '；'.join(cells) if cells else ''}")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(normalized_lines)).strip()


def markdown_quality_metrics(content: str) -> dict[str, int]:
    """Return compact, non-sensitive signals for diagnosing parse quality."""
    return {
        "replacement_chars": content.count("\ufffd"),
        "suspicious_ascii_runs": len(SUSPICIOUS_ASCII_RUN.findall(content)),
        "legacy_table_lines": len(LEGACY_TABLE_LINE.findall(content)),
        "degrees_tokens": len(re.findall(r"\bdegrees\b", content, re.IGNORECASE)),
    }


class MinerUClient:
    """Submit local documents to MinerU's precise parsing API."""

    def __init__(
        self,
        token: str | None = None,
        base_url: str | None = None,
        force_ocr: bool | None = None,
        model_version: str | None = None,
    ) -> None:
        load_dotenv()
        self.token = (token or os.environ.get("MINERU_API_TOKEN", "")).strip()
        if not self.token:
            raise RuntimeError("MINERU_API_TOKEN is not configured")
        self.base_url = (base_url or os.environ.get("MINERU_BASE_URL", "https://mineru.net/api/v4")).rstrip("/")
        self.force_ocr = read_env_flag("MINERU_FORCE_OCR", default=True) if force_ocr is None else force_ocr
        self.model_version = (model_version or os.environ.get("MINERU_MODEL_VERSION", "pipeline")).strip().lower()
        if self.model_version not in MODEL_VERSIONS:
            raise RuntimeError("MINERU_MODEL_VERSION must be pipeline or vlm")

    def submit_file(self, name: str, data: bytes) -> str:
        """Request an upload URL, upload a local file, and return its batch id."""
        safe_name = Path(name).name
        if not safe_name or safe_name != name:
            raise ValueError("file name is invalid")
        payload = {
            "files": [
                {
                    "name": safe_name,
                    # Textbook PDFs often contain a visually correct but
                    # unusable embedded character map, so OCR is the safe
                    # default. It remains configurable for clean text PDFs.
                    "is_ocr": self.force_ocr,
                }
            ],
            "model_version": self.model_version,
            "language": "ch",
            "enable_formula": True,
            "enable_table": True,
        }
        result = self._request_json("POST", "/file-urls/batch", payload)
        data_block = self._successful_data(result)
        batch_id = data_block.get("batch_id")
        file_urls = data_block.get("file_urls")
        if not isinstance(batch_id, str) or not TASK_ID_PATTERN.fullmatch(batch_id):
            raise RuntimeError("MinerU did not return a valid batch id")
        if not isinstance(file_urls, list) or len(file_urls) != 1 or not isinstance(file_urls[0], str):
            raise RuntimeError("MinerU did not return an upload URL")

        self._put_signed_file(file_urls[0], data)
        return batch_id

    @staticmethod
    def _put_signed_file(upload_url: str, data: bytes) -> None:
        """PUT bytes without urllib's implicit form Content-Type.

        MinerU returns an OSS pre-signed URL and explicitly requires a raw PUT
        without a Content-Type header. urllib automatically adds
        application/x-www-form-urlencoded whenever Request.data is present,
        which invalidates the OSS signature and produces HTTP 403.
        """
        parsed = urlparse(upload_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise RuntimeError("MinerU returned an invalid upload URL")
        target = parsed.path or "/"
        if parsed.query:
            target += f"?{parsed.query}"
        connection = http.client.HTTPSConnection(
            parsed.hostname,
            parsed.port or 443,
            timeout=180,
            context=create_ssl_context(),
        )
        try:
            connection.request("PUT", target, body=data, headers={"Content-Length": str(len(data))})
            response = connection.getresponse()
            detail = response.read(500).decode("utf-8", errors="replace").strip()
            if response.status < 200 or response.status >= 300:
                suffix = f": {detail}" if detail else ""
                raise RuntimeError(f"MinerU upload failed with HTTP {response.status}{suffix}")
        except OSError as error:
            raise RuntimeError(f"MinerU upload failed: {error}") from error
        finally:
            connection.close()

    def get_batch_result(self, batch_id: str) -> dict:
        """Return the first extraction result for a one-file batch."""
        if not TASK_ID_PATTERN.fullmatch(batch_id):
            raise ValueError("batch id is invalid")
        result = self._request_json("GET", f"/extract-results/batch/{batch_id}")
        data_block = self._successful_data(result)
        extract_results = data_block.get("extract_result")
        if not isinstance(extract_results, list) or not extract_results:
            return {"state": "waiting-file", "file_name": ""}
        first = extract_results[0]
        if not isinstance(first, dict):
            raise RuntimeError("MinerU returned an invalid extraction result")
        return first

    def download_markdown(self, result_url: str) -> str:
        """Download a completed result ZIP and extract its full Markdown."""
        parsed = urlparse(result_url)
        hostname = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not any(
            hostname == allowed or hostname.endswith(f".{allowed}") for allowed in RESULT_HOSTS
        ):
            raise RuntimeError("MinerU returned an unexpected result URL")
        request = Request(result_url, headers={"User-Agent": "OpenBook/1.0"})
        try:
            with urlopen(request, timeout=120, context=create_ssl_context()) as response:
                archive_bytes = response.read(MAX_RESULT_BYTES + 1)
        except HTTPError as error:
            raise RuntimeError(f"MinerU result download failed with HTTP {error.code}") from error
        except URLError as error:
            raise RuntimeError(f"MinerU result download failed: {error.reason}") from error
        if len(archive_bytes) > MAX_RESULT_BYTES:
            raise RuntimeError("MinerU result archive is too large")
        try:
            with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
                markdown_names = [name for name in archive.namelist() if Path(name).name == "full.md"]
                if not markdown_names:
                    markdown_names = [name for name in archive.namelist() if name.lower().endswith(".md")]
                if not markdown_names:
                    raise RuntimeError("MinerU result does not contain Markdown")
                raw = archive.read(markdown_names[0], pwd=None)[: MAX_MARKDOWN_CHARS * 4]
        except zipfile.BadZipFile as error:
            raise RuntimeError("MinerU result archive is invalid") from error
        content = normalize_mineru_markdown(raw.decode("utf-8", errors="replace"))[:MAX_MARKDOWN_CHARS]
        if not content:
            raise RuntimeError("MinerU returned empty Markdown")
        return content

    def _request_json(self, method: str, path: str, payload: dict | None = None) -> dict:
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(
            f"{self.base_url}{path}",
            data=body,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/json",
                **({"Content-Type": "application/json"} if body is not None else {}),
            },
            method=method,
        )
        try:
            with urlopen(request, timeout=60, context=create_ssl_context()) as response:
                result = json.loads(response.read())
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"MinerU API HTTP {error.code}: {detail}") from error
        except URLError as error:
            raise RuntimeError(f"MinerU API connection failed: {error.reason}") from error
        except json.JSONDecodeError as error:
            raise RuntimeError("MinerU returned invalid JSON") from error
        if not isinstance(result, dict):
            raise RuntimeError("MinerU returned an invalid response")
        return result

    @staticmethod
    def _successful_data(result: dict) -> dict:
        if result.get("code") != 0:
            raise RuntimeError(f"MinerU rejected the request: {result.get('msg') or 'unknown error'}")
        data = result.get("data")
        if not isinstance(data, dict):
            raise RuntimeError("MinerU response is missing data")
        return data
