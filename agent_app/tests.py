import shutil
import tempfile
from unittest import mock

import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import User
from agent_app.models import DocumentModel

TEMP_MEDIA = tempfile.mkdtemp()


def make_pdf(text="Hello world"):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        if text:
            page.insert_text((72, 72), text)
        return pdf.tobytes()


def upload(name="report.pdf", data=None, content_type="application/pdf"):
    return SimpleUploadedFile(name, make_pdf() if data is None else data, content_type)


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class DocumentApiTests(APITestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.user = User.objects.create_user("ada", "ada@example.com", "pw")
        self.client.force_authenticate(self.user)

    def test_document_endpoints_require_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/documents/").status_code, 401)
        self.assertEqual(
            self.client.post("/api/documents/", {"file": upload()}, format="multipart").status_code,
            401,
        )

    def test_users_only_see_their_own_documents(self):
        other = User.objects.create_user("bob", "bob@example.com", "pw")
        mine = DocumentModel.objects.create(owner=self.user, title="mine", file=upload())
        theirs = DocumentModel.objects.create(
            owner=other, title="theirs", file=upload(), status=DocumentModel.STATUS_COMPLETED
        )

        listed = self.client.get("/api/documents/")
        self.assertEqual([d["id"] for d in listed.data], [mine.id])

        self.assertEqual(self.client.get(f"/api/documents/{theirs.id}/").status_code, 404)
        self.assertEqual(
            self.client.post(
                f"/api/documents/{theirs.id}/ask/", {"question": "Hi?"}, format="json"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(f"/api/documents/{theirs.id}/reprocess/").status_code, 404
        )
        self.assertEqual(self.client.delete(f"/api/documents/{theirs.id}/").status_code, 404)
        self.assertTrue(DocumentModel.objects.filter(id=theirs.id).exists())

    def test_upload_creates_pending_document_and_schedules_processing(self):
        with mock.patch("agent_app.views.start_processing") as start:
            response = self.client.post(
                "/api/documents/", {"file": upload()}, format="multipart"
            )

        self.assertEqual(response.status_code, 202, response.data)
        self.assertEqual(response.data["title"], "report")
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(DocumentModel.objects.get().owner, self.user)
        start.assert_called_once_with(response.data["id"])

    def test_upload_uses_given_title(self):
        with mock.patch("agent_app.views.start_processing"):
            response = self.client.post(
                "/api/documents/",
                {"file": upload(), "title": "Q3 Report"},
                format="multipart",
            )
        self.assertEqual(response.data["title"], "Q3 Report")

    def test_upload_rejects_non_pdf(self):
        response = self.client.post(
            "/api/documents/",
            {"file": upload("notes.txt", b"plain text", "text/plain")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(DocumentModel.objects.count(), 0)

    def test_upload_rejects_fake_pdf(self):
        response = self.client.post(
            "/api/documents/",
            {"file": upload("fake.pdf", b"not really a pdf")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)

    @override_settings(MAX_UPLOAD_SIZE_MB=0)
    def test_upload_rejects_large_file(self):
        response = self.client.post(
            "/api/documents/", {"file": upload()}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)

    def test_ask_requires_completed_document(self):
        document = DocumentModel.objects.create(owner=self.user, title="doc", file=upload())
        response = self.client.post(
            f"/api/documents/{document.id}/ask/", {"question": "What?"}, format="json"
        )
        self.assertEqual(response.status_code, 409)

    def test_ask_returns_answer_and_sources(self):
        document = DocumentModel.objects.create(
            owner=self.user, title="doc", file=upload(), status=DocumentModel.STATUS_COMPLETED
        )
        result = {"answer": "It is 42 [S1].", "sources": [{"source": "S1", "page": 1}]}

        with mock.patch("agent_app.views.answer_question", return_value=result) as answer:
            response = self.client.post(
                f"/api/documents/{document.id}/ask/",
                {"question": "  What is it?  "},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["answer"], "It is 42 [S1].")
        self.assertEqual(response.data["sources"], result["sources"])
        self.assertEqual(answer.call_args.kwargs["question"], "What is it?")

    def test_ask_unknown_document_is_404(self):
        response = self.client.post(
            "/api/documents/999/ask/", {"question": "What?"}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_delete_removes_document_and_chunks(self):
        document = DocumentModel.objects.create(owner=self.user, title="doc", file=upload())

        with mock.patch("agent_app.views.delete_document_chunks") as delete_chunks:
            response = self.client.delete(f"/api/documents/{document.id}/")

        self.assertEqual(response.status_code, 204)
        delete_chunks.assert_called_once_with(document.id)
        self.assertFalse(DocumentModel.objects.exists())


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ProcessDocumentTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("ada", "ada@example.com", "pw")

    def test_pdf_without_text_fails_with_message(self):
        from agent_app.services.ingestion import process_document

        document = DocumentModel.objects.create(
            owner=self.user, title="scan", file=upload(data=make_pdf(text=None))
        )

        with mock.patch("agent_app.services.ingestion.store_chunks") as store:
            process_document(document.id)

        document.refresh_from_db()
        self.assertEqual(document.status, DocumentModel.STATUS_FAILED)
        self.assertIn("No text could be extracted", document.error_message)
        store.assert_not_called()
