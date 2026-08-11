import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from app import VisibleTextParser, normalize_messages, parse_source_file, resolve_static_path, validate_public_url


class NormalizeMessagesTests(unittest.TestCase):
    def test_maps_assistant_role_to_model(self):
        result = normalize_messages(
            [
                {"role": "user", "content": "  hello  "},
                {"role": "assistant", "content": "hi"},
            ]
        )
        self.assertEqual(result[0], {"role": "user", "parts": [{"text": "hello"}]})
        self.assertEqual(result[1]["role"], "model")

    def test_rejects_empty_content(self):
        with self.assertRaises(ValueError):
            normalize_messages([{"role": "user", "content": "  "}])

    def test_rejects_unknown_role(self):
        with self.assertRaises(ValueError):
            normalize_messages([{"role": "system", "content": "hello"}])


class StaticPathTests(unittest.TestCase):
    def test_resolves_known_asset(self):
        self.assertEqual(resolve_static_path("/static/app.js").name, "app.js")

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            fake_root = Path(directory) / "static"
            fake_root.mkdir()
            outside = Path(directory) / "secret.txt"
            outside.write_text("secret", encoding="utf-8")
            with patch("app.STATIC_ROOT", fake_root):
                self.assertIsNone(resolve_static_path("/static/../secret.txt"))


class SourceProcessingTests(unittest.TestCase):
    def test_extracts_visible_html_and_title(self):
        parser = VisibleTextParser()
        parser.feed("<title>Example</title><main><h1>Heading</h1><script>ignore()</script><p>Body text</p></main>")
        title, content = parser.result()
        self.assertEqual(title, "Example")
        self.assertIn("Heading", content)
        self.assertIn("Body text", content)
        self.assertNotIn("ignore", content)

    def test_rejects_private_url(self):
        with patch("app.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 80))]):
            with self.assertRaisesRegex(ValueError, "Private"):
                validate_public_url("http://example.test/path")

    def test_extracts_docx_text(self):
        document = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
        <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:body><w:p><w:r><w:t>Hello DOCX</w:t></w:r></w:p></w:body>
        </w:document>'''
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("word/document.xml", document)
        self.assertEqual(parse_source_file("sample.docx", buffer.getvalue()), "Hello DOCX")

    def test_rejects_unsupported_file(self):
        with self.assertRaisesRegex(ValueError, "Supported file types"):
            parse_source_file("sample.pdf", b"not a pdf")


if __name__ == "__main__":
    unittest.main()
