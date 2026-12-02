from django.contrib import admin

from agent_app.models import DocumentChunkModel, DocumentModel


@admin.register(DocumentModel)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ["id", "title", "status", "total_pages", "total_chunks", "created_at"]
    list_filter = ["status"]
    search_fields = ["title", "original_filename"]


@admin.register(DocumentChunkModel)
class DocumentChunkAdmin(admin.ModelAdmin):
    list_display = ["id", "document", "page", "chunk_index"]
    list_filter = ["document"]
