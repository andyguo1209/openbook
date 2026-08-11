import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import CSRF_COOKIE, app
from database import Base, get_db
from models import User
from security import hash_password


class WorkspaceApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        database_path = Path(self.temporary.name) / "test.db"
        self.engine = create_engine(f"sqlite:///{database_path}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)

        def override_db():
            with self.Session() as session:
                yield session

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)
        self.admin = self.create_user("admin", "Administrator", "admin-password", role="admin", must_change=False)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.temporary.cleanup()

    def create_user(self, username, display_name, password, role="learner", must_change=True):
        with self.Session() as db:
            user = User(
                id=str(uuid.uuid4()), username=username, display_name=display_name,
                password_hash=hash_password(password), role=role, status="active",
                must_change_password=must_change,
            )
            db.add(user)
            db.commit()
            return user

    def login(self, username, password, client=None):
        selected = client or self.client
        response = selected.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(response.status_code, 200, response.text)
        return selected.cookies.get(CSRF_COOKIE)

    def test_temporary_password_must_change_before_workspace_access(self):
        self.create_user("learner", "Learner", "temporary-pass")
        csrf = self.login("learner", "temporary-pass")
        blocked = self.client.get("/api/knowledge-bases")
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json()["detail"], "Password change required")

        changed = self.client.post(
            "/api/auth/change-password",
            headers={"X-CSRF-Token": csrf},
            json={"current_password": "temporary-pass", "new_password": "permanent-password"},
        )
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertFalse(changed.json()["user"]["must_change_password"])
        self.assertEqual(self.client.get("/api/knowledge-bases").status_code, 200)

    def test_knowledge_base_source_and_step_are_persisted(self):
        csrf = self.login("admin", "admin-password")
        created = self.client.post(
            "/api/knowledge-bases",
            headers={"X-CSRF-Token": csrf},
            json={"title": "线性代数", "description": "矩阵与向量"},
        )
        self.assertEqual(created.status_code, 201, created.text)
        knowledge_base_id = created.json()["knowledge_base"]["id"]
        source = self.client.post(
            f"/api/knowledge-bases/{knowledge_base_id}/sources/text",
            headers={"X-CSRF-Token": csrf},
            json={"title": "第一章", "content": "向量是具有大小和方向的量。"},
        )
        self.assertEqual(source.status_code, 201, source.text)
        updated = self.client.patch(
            f"/api/knowledge-bases/{knowledge_base_id}",
            headers={"X-CSRF-Token": csrf},
            json={"active_step": "learn"},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["knowledge_base"]["active_step"], "learn")
        listing = self.client.get("/api/knowledge-bases").json()["knowledge_bases"]
        self.assertEqual(listing[0]["source_count"], 1)
        self.assertEqual(listing[0]["ready_source_count"], 1)

    def test_resource_ids_do_not_cross_user_boundary(self):
        csrf = self.login("admin", "admin-password")
        created = self.client.post(
            "/api/knowledge-bases", headers={"X-CSRF-Token": csrf}, json={"title": "管理员资料", "description": ""}
        )
        knowledge_base_id = created.json()["knowledge_base"]["id"]
        self.create_user("other", "Other", "temporary-pass", must_change=False)
        second_client = TestClient(app)
        try:
            self.login("other", "temporary-pass", second_client)
            response = second_client.get(f"/api/knowledge-bases/{knowledge_base_id}")
            self.assertEqual(response.status_code, 404)
        finally:
            second_client.close()

    def test_admin_created_user_receives_one_time_temporary_password(self):
        csrf = self.login("admin", "admin-password")
        response = self.client.post(
            "/api/admin/users",
            headers={"X-CSRF-Token": csrf},
            json={"username": "student.1", "display_name": "学生一", "role": "learner"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertTrue(response.json()["temporary_password"])
        self.assertTrue(response.json()["user"]["must_change_password"])
        duplicate = self.client.post(
            "/api/admin/users",
            headers={"X-CSRF-Token": csrf},
            json={"username": "student.1", "display_name": "重复", "role": "learner"},
        )
        self.assertEqual(duplicate.status_code, 409)

    def test_admin_console_and_system_details_require_admin_role(self):
        self.assertEqual(self.client.get("/admin").status_code, 401)
        self.assertEqual(self.client.get("/static/admin.html").status_code, 404)

        self.create_user("learner", "Learner", "learner-password", must_change=False)
        learner_client = TestClient(app)
        try:
            self.login("learner", "learner-password", learner_client)
            self.assertEqual(learner_client.get("/admin").status_code, 403)
            self.assertEqual(learner_client.get("/api/admin/system").status_code, 403)
        finally:
            learner_client.close()

        self.login("admin", "admin-password")
        page = self.client.get("/admin")
        self.assertEqual(page.status_code, 200, page.text)
        self.assertIn("管理控制台", page.text)
        system = self.client.get("/api/admin/system")
        self.assertEqual(system.status_code, 200, system.text)
        payload = system.json()
        self.assertEqual(payload["metrics"]["users"], 2)
        self.assertIn("configured", payload["model"])
        self.assertNotIn("token", payload["model"])
        self.assertNotIn("token", payload["conversion"])

    def test_mutation_requires_csrf_header(self):
        self.login("admin", "admin-password")
        response = self.client.post("/api/knowledge-bases", json={"title": "无 CSRF", "description": ""})
        self.assertEqual(response.status_code, 403)

    def test_text_file_upload_and_protected_download(self):
        csrf = self.login("admin", "admin-password")
        knowledge_base_id = self.client.post(
            "/api/knowledge-bases", headers={"X-CSRF-Token": csrf}, json={"title": "文件知识库", "description": ""}
        ).json()["knowledge_base"]["id"]
        upload_root = Path(self.temporary.name) / "uploads"
        with patch("app.UPLOAD_ROOT", upload_root):
            response = self.client.post(
                f"/api/knowledge-bases/{knowledge_base_id}/sources/file",
                headers={"X-CSRF-Token": csrf},
                files={"upload": ("notes.txt", "学习资料正文".encode(), "text/plain")},
            )
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(response.json()["source"]["status"], "ready")
            source_id = response.json()["source"]["id"]
            download = self.client.get(f"/api/sources/{source_id}/download")
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download.content, "学习资料正文".encode())

    def test_pdf_preview_serves_original_file_inline(self):
        class FakeMinerU:
            def submit_file(self, name, data):
                return "batch-preview"

        csrf = self.login("admin", "admin-password")
        knowledge_base_id = self.client.post(
            "/api/knowledge-bases", headers={"X-CSRF-Token": csrf}, json={"title": "几何教材", "description": ""}
        ).json()["knowledge_base"]["id"]
        upload_root = Path(self.temporary.name) / "uploads"
        pdf_bytes = b"%PDF-1.4\noriginal diagrams stay in the PDF\n%%EOF"
        with patch("app.UPLOAD_ROOT", upload_root), patch("app.MinerUClient", return_value=FakeMinerU()):
            uploaded = self.client.post(
                f"/api/knowledge-bases/{knowledge_base_id}/sources/file",
                headers={"X-CSRF-Token": csrf},
                files={"upload": ("geometry.pdf", pdf_bytes, "application/pdf")},
            )
            self.assertEqual(uploaded.status_code, 201, uploaded.text)
            source_id = uploaded.json()["source"]["id"]
            preview = self.client.get(f"/api/sources/{source_id}/preview")

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.content, pdf_bytes)
        self.assertTrue(preview.headers["content-disposition"].startswith("inline;"))
        self.assertEqual(preview.headers["content-type"], "application/pdf")

    def test_failed_pdf_can_be_retried_without_reuploading(self):
        class FlakyMinerU:
            calls = 0

            def submit_file(self, name, data):
                self.__class__.calls += 1
                if self.__class__.calls == 1:
                    raise RuntimeError("MinerU upload failed with HTTP 403")
                self.name = name
                self.data = data
                return "batch-retry"

        csrf = self.login("admin", "admin-password")
        knowledge_base_id = self.client.post(
            "/api/knowledge-bases", headers={"X-CSRF-Token": csrf}, json={"title": "重试教材", "description": ""}
        ).json()["knowledge_base"]["id"]
        upload_root = Path(self.temporary.name) / "uploads"
        pdf_bytes = b"%PDF-1.4\nretry source\n%%EOF"
        with patch("app.UPLOAD_ROOT", upload_root), patch("app.MinerUClient", return_value=FlakyMinerU()):
            uploaded = self.client.post(
                f"/api/knowledge-bases/{knowledge_base_id}/sources/file",
                headers={"X-CSRF-Token": csrf},
                files={"upload": ("retry.pdf", pdf_bytes, "application/pdf")},
            )
            self.assertEqual(uploaded.json()["source"]["status"], "failed")
            source_id = uploaded.json()["source"]["id"]
            retried = self.client.post(f"/api/sources/{source_id}/retry", headers={"X-CSRF-Token": csrf})

        self.assertEqual(retried.status_code, 200, retried.text)
        self.assertEqual(retried.json()["source"]["status"], "processing")
        self.assertIsNone(retried.json()["source"]["error_message"])
        self.assertEqual(FlakyMinerU.calls, 2)

    def test_grounded_chat_stream_is_persisted(self):
        class FakeModel:
            def stream_text(self, contents):
                self.contents = contents
                yield "向量是"
                yield "有方向的量。【来源：第一章】"

        csrf = self.login("admin", "admin-password")
        knowledge_base_id = self.client.post(
            "/api/knowledge-bases", headers={"X-CSRF-Token": csrf}, json={"title": "向量", "description": ""}
        ).json()["knowledge_base"]["id"]
        self.client.post(
            f"/api/knowledge-bases/{knowledge_base_id}/sources/text",
            headers={"X-CSRF-Token": csrf}, json={"title": "第一章", "content": "向量具有大小和方向。"},
        )
        with patch("app.ContextModelClient", return_value=FakeModel()):
            response = self.client.post(
                f"/api/knowledge-bases/{knowledge_base_id}/chat",
                headers={"X-CSRF-Token": csrf}, json={"content": "什么是向量？"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('"type": "done"', response.text)
        messages = self.client.get(f"/api/knowledge-bases/{knowledge_base_id}/messages").json()["messages"]
        self.assertEqual([item["role"] for item in messages], ["user", "assistant"])
        self.assertIn("来源：第一章", messages[1]["content"])


if __name__ == "__main__":
    unittest.main()
