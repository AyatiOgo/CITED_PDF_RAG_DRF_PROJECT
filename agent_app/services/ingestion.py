import logging
import threading

from django.db import close_old_connections, transaction

from agent_app.models import DocumentChunkModel, DocumentModel
from agent_app.services.pdf import (
    PDFError,
    extract_pdf_pages,
    split_pages_into_chunks,
)
from agent_app.services.vector_store import store_chunks

logger = logging.getLogger(__name__)


def process_document(document_id):
    """Extract, chunk and embed a document. Sets its status to
    `completed` or `failed`."""
    document = DocumentModel.objects.get(id=document_id)
    document.status = DocumentModel.STATUS_PROCESSING
    document.error_message = ""
    document.save(update_fields=["status", "error_message", "updated_at"])

    try:
        total_pages, pages = extract_pdf_pages(document.file.path)
        if not pages:
            raise PDFError(
                "No text could be extracted from this PDF. "
                "Scanned documents (images of text) are not supported."
            )

        chunks = split_pages_into_chunks(pages)
        store_chunks(document.id, chunks)

        with transaction.atomic():
            DocumentChunkModel.objects.filter(document=document).delete()
            DocumentChunkModel.objects.bulk_create(
                [
                    DocumentChunkModel(
                        document=document,
                        content=chunk.page_content,
                        page=chunk.metadata["page"],
                        chunk_index=index,
                    )
                    for index, chunk in enumerate(chunks)
                ]
            )

            document.total_pages = total_pages
            document.total_chunks = len(chunks)
            document.status = DocumentModel.STATUS_COMPLETED
            document.save(
                update_fields=[
                    "total_pages",
                    "total_chunks",
                    "status",
                    "updated_at",
                ]
            )

    except Exception as exc:
        logger.exception("Processing document %s failed.", document_id)
        document.status = DocumentModel.STATUS_FAILED
        document.error_message = (
            str(exc) if isinstance(exc, PDFError)
            else "The document could not be processed."
        )
        document.save(update_fields=["status", "error_message", "updated_at"])

    return document


def _run_in_background(document_id):
    close_old_connections()
    try:
        process_document(document_id)
    finally:
        close_old_connections()


def start_processing(document_id):
    """Process the document in a background thread once the current
    transaction has committed (so the thread can see the row)."""
    transaction.on_commit(
        lambda: threading.Thread(
            target=_run_in_background,
            args=(document_id,),
            daemon=True,
        ).start()
    )
