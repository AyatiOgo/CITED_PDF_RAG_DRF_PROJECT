import os

from django.conf import settings
from rest_framework import serializers

from agent_app.models import DocumentModel
from agent_app.services.pdf import PDFError, inspect_pdf


class DocumentSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = DocumentModel
        fields = [
            "id",
            "title",
            "original_filename",
            "file_size",
            "file_url",
            "status",
            "error_message",
            "total_pages",
            "total_chunks",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_file_url(self, obj) -> str:
        request = self.context.get("request")
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url


class DocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    title = serializers.CharField(
        max_length=255, required=False, allow_blank=True, trim_whitespace=True
    )

    def validate_file(self, file):
        if not file.name.lower().endswith(".pdf"):
            raise serializers.ValidationError("Only PDF files are accepted.")

        max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if file.size > max_size:
            raise serializers.ValidationError(
                f"The file is larger than {settings.MAX_UPLOAD_SIZE_MB} MB."
            )

        try:
            inspect_pdf(file.read())
        except PDFError as exc:
            raise serializers.ValidationError(str(exc))
        finally:
            file.seek(0)

        return file

    def create(self, validated_data):
        file = validated_data["file"]
        original_name = os.path.basename(file.name)
        title = validated_data.get("title") or os.path.splitext(original_name)[0]

        return DocumentModel.objects.create(
            owner=validated_data["owner"],
            title=title[:255],
            file=file,
            original_filename=original_name[:255],
            file_size=file.size,
        )


class AskQuestionSerializer(serializers.Serializer):
    question = serializers.CharField(
        max_length=2000, allow_blank=False, trim_whitespace=True
    )


# --- Response shapes, used only for the API docs (Swagger) ---

class SourceSerializer(serializers.Serializer):
    source = serializers.CharField(help_text="Label cited in the answer, e.g. S1.")
    page = serializers.IntegerField()
    content = serializers.CharField()
    pdf_url = serializers.URLField(help_text="Link to that page of the PDF.")


class AnswerSerializer(serializers.Serializer):
    document_id = serializers.IntegerField()
    question = serializers.CharField()
    answer = serializers.CharField()
    sources = SourceSerializer(many=True)
