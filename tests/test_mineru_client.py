import io
import json
import unittest
import zipfile
from unittest.mock import patch

from mineru_client import MinerUClient, markdown_quality_metrics, normalize_mineru_markdown


class FakeResponse:
    def __init__(self, data=b"", status=200):
        self.data = data
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.data if size < 0 else self.data[:size]


class MinerUClientTests(unittest.TestCase):
    def test_submits_chinese_pdf_with_pipeline_ocr_then_puts_file(self):
        response = json.dumps(
            {
                "code": 0,
                "msg": "ok",
                "data": {
                    "batch_id": "batch-123",
                    "file_urls": ["https://upload.openxlab.org.cn/signed"],
                },
            }
        ).encode()
        requests = []

        def fake_urlopen(request, **kwargs):
            requests.append(request)
            return FakeResponse(response if len(requests) == 1 else b"")

        client = MinerUClient(token="secret")
        with patch("mineru_client.urlopen", side_effect=fake_urlopen):
            batch_id = client.submit_file("义务教育数学.pdf", b"pdf-data")

        self.assertEqual(batch_id, "batch-123")
        payload = json.loads(requests[0].data)
        self.assertEqual(payload["model_version"], "pipeline")
        self.assertTrue(payload["files"][0]["is_ocr"])
        self.assertNotIn("data_id", payload["files"][0])
        self.assertEqual(requests[1].get_method(), "PUT")
        self.assertEqual(requests[1].data, b"pdf-data")
        self.assertIsNone(requests[1].get_header("Content-type"))

    def test_can_use_text_layer_and_vlm_for_known_clean_pdfs(self):
        response = json.dumps(
            {
                "code": 0,
                "msg": "ok",
                "data": {
                    "batch_id": "batch-scan",
                    "file_urls": ["https://upload.openxlab.org.cn/signed"],
                },
            }
        ).encode()
        requests = []

        def fake_urlopen(request, **kwargs):
            requests.append(request)
            return FakeResponse(response if len(requests) == 1 else b"")

        client = MinerUClient(token="secret", force_ocr=False, model_version="vlm")
        with patch("mineru_client.urlopen", side_effect=fake_urlopen):
            client.submit_file("扫描件.pdf", b"pdf-data")

        payload = json.loads(requests[0].data)
        self.assertFalse(payload["files"][0]["is_ocr"])
        self.assertEqual(payload["model_version"], "vlm")

    def test_extracts_full_markdown_from_result_zip(self):
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, "w") as archive:
            archive.writestr("result/full.md", "# 第一章\n正文")
        client = MinerUClient(token="secret")
        with patch("mineru_client.urlopen", return_value=FakeResponse(archive_buffer.getvalue())):
            content = client.download_markdown("https://cdn-mineru.openxlab.org.cn/result.zip")
        self.assertEqual(content, "# 第一章\n正文")

    def test_normalizes_legacy_table_caption_for_readable_rendering(self):
        content = normalize_mineru_markdown(
            "正文\n\n[Table 2 from page 110] || 单项式除法 || | --- | --- |"
        )
        self.assertEqual(content, "正文\n\n> 表格 2（第 110 页）：单项式除法")

    def test_reports_non_sensitive_quality_metrics(self):
        metrics = markdown_quality_metrics("正文 !\"#$%&'()*+,-. 90 degrees\n[Table 1 from page 3] ||")
        self.assertEqual(metrics["suspicious_ascii_runs"], 1)
        self.assertEqual(metrics["degrees_tokens"], 1)
        self.assertEqual(metrics["legacy_table_lines"], 1)

    def test_rejects_untrusted_result_url(self):
        client = MinerUClient(token="secret")
        with self.assertRaisesRegex(RuntimeError, "unexpected result URL"):
            client.download_markdown("https://example.com/result.zip")


if __name__ == "__main__":
    unittest.main()
