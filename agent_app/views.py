import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from agent_app.models import DocumentModel
from agent_app.serializers import (
    AskQuestionSerializer,
    DocumentSerializer,
    DocumentUploadSerializer,
)
from agent_app.services.answer import answer_question
from agent_app.services.ingestion import start_processing
from agent_app.services.vector_store import delete_document_chunks

logger = logging.getLogger(__name__)


class TestView(APIView):
    def get(self, request):
        return Response({"message": "Hello This endpoint is working"})


class DocumentListCreateView(APIView):
    """GET: list uploaded documents. POST: upload a PDF (multipart,
    fields `file` and optional `title`); it is processed in the
    background, so poll the document until `status` is `completed`."""

    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        documents = DocumentModel.objects.all()
        serializer = DocumentSerializer(
            documents, many=True, context={"request": request}
        )
        return Response(serializer.data)

    def post(self, request):
        upload = DocumentUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)

        with transaction.atomic():
            document = upload.save()
            start_processing(document.id)

        return Response(
            DocumentSerializer(document, context={"request": request}).data,
            status=status.HTTP_202_ACCEPTED,
        )


class DocumentDetailView(APIView):
    """GET: a document and its processing status. DELETE: remove the
    document, its file and its stored chunks."""

    def get(self, request, pk):
        document = get_object_or_404(DocumentModel, pk=pk)
        serializer = DocumentSerializer(document, context={"request": request})
        return Response(serializer.data)

    def delete(self, request, pk):
        document = get_object_or_404(DocumentModel, pk=pk)
        delete_document_chunks(document.id)
        document.file.delete(save=False)
        document.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DocumentReprocessView(APIView):
    """POST: process a document again, e.g. after a failure."""

    def post(self, request, pk):
        document = get_object_or_404(DocumentModel, pk=pk)

        if document.status == DocumentModel.STATUS_PROCESSING:
            return Response(
                {"detail": "The document is already being processed."},
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            document.status = DocumentModel.STATUS_PENDING
            document.error_message = ""
            document.save(update_fields=["status", "error_message", "updated_at"])
            start_processing(document.id)

        return Response(
            DocumentSerializer(document, context={"request": request}).data,
            status=status.HTTP_202_ACCEPTED,
        )


class AskQuestionView(APIView):
    """POST {"question": "..."}: answer a question from one document."""

    def post(self, request, pk):
        document = get_object_or_404(DocumentModel, pk=pk)

        serializer = AskQuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        question = serializer.validated_data["question"]

        if document.status != DocumentModel.STATUS_COMPLETED:
            return Response(
                {
                    "detail": (
                        "The document is not ready for questions "
                        f"(status: {document.status})."
                    ),
                    "status": document.status,
                    "error_message": document.error_message,
                },
                status=status.HTTP_409_CONFLICT,
            )

        try:
            result = answer_question(
                question=question,
                document=document,
                pdf_url=request.build_absolute_uri(document.file.url),
            )
        except Exception:
            logger.exception("Failed to answer a question on document %s.", pk)
            return Response(
                {"detail": "Unable to answer the question right now."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            {
                "document_id": document.id,
                "question": question,
                "answer": result["answer"],
                "sources": result["sources"],
            }
        )
