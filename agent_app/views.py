import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.serializers import DetailSerializer
from agent_app.models import DocumentModel
from agent_app.serializers import (
    AnswerSerializer,
    AskQuestionSerializer,
    DocumentSerializer,
    DocumentUploadSerializer,
)
from agent_app.services.answer import answer_question
from agent_app.services.ingestion import start_processing
from agent_app.services.vector_store import delete_document_chunks

logger = logging.getLogger(__name__)

TAGS = ["documents"]


class TestView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["health"],
        summary="Check the API is up",
        responses=inline_serializer("TestResponse", {"message": serializers.CharField()}),
        auth=[],
    )
    def get(self, request):
        return Response({"message": "Hello This endpoint is working"})


class DocumentListCreateView(APIView):
    """All document endpoints require login, and only show the
    logged-in user's own documents (others' give 404).

    GET: list your documents. POST: upload a PDF (multipart,
    fields `file` and optional `title`); it is processed in the
    background, so poll the document until `status` is `completed`."""

    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        tags=TAGS,
        summary="List your documents",
        responses=DocumentSerializer(many=True),
    )
    def get(self, request):
        documents = DocumentModel.objects.filter(owner=request.user)
        serializer = DocumentSerializer(
            documents, many=True, context={"request": request}
        )
        return Response(serializer.data)

    @extend_schema(
        tags=TAGS,
        summary="Upload a PDF",
        description=(
            "Processing runs in the background: poll GET /api/documents/{id}/ "
            "until `status` is `completed` before asking questions."
        ),
        request={"multipart/form-data": DocumentUploadSerializer},
        responses={202: DocumentSerializer, 400: None},
    )
    def post(self, request):
        upload = DocumentUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)

        with transaction.atomic():
            document = upload.save(owner=request.user)
            start_processing(document.id)

        return Response(
            DocumentSerializer(document, context={"request": request}).data,
            status=status.HTTP_202_ACCEPTED,
        )


class DocumentDetailView(APIView):
    """GET: a document and its processing status. DELETE: remove the
    document, its file and its stored chunks."""

    @extend_schema(
        tags=TAGS,
        summary="Get a document and its processing status",
        responses={200: DocumentSerializer, 404: DetailSerializer},
    )
    def get(self, request, pk):
        document = get_object_or_404(DocumentModel, pk=pk, owner=request.user)
        serializer = DocumentSerializer(document, context={"request": request})
        return Response(serializer.data)

    @extend_schema(
        tags=TAGS,
        summary="Delete a document",
        responses={204: None, 404: DetailSerializer},
    )
    def delete(self, request, pk):
        document = get_object_or_404(DocumentModel, pk=pk, owner=request.user)
        delete_document_chunks(document.id)
        document.file.delete(save=False)
        document.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DocumentReprocessView(APIView):
    """POST: process a document again, e.g. after a failure."""

    @extend_schema(
        tags=TAGS,
        summary="Process a document again",
        request=None,
        responses={202: DocumentSerializer, 404: DetailSerializer, 409: DetailSerializer},
    )
    def post(self, request, pk):
        document = get_object_or_404(DocumentModel, pk=pk, owner=request.user)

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

    @extend_schema(
        tags=TAGS,
        summary="Ask a question about a document",
        request=AskQuestionSerializer,
        responses={
            200: AnswerSerializer,
            404: DetailSerializer,
            409: DetailSerializer,
            502: DetailSerializer,
        },
    )
    def post(self, request, pk):
        document = get_object_or_404(DocumentModel, pk=pk, owner=request.user)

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
