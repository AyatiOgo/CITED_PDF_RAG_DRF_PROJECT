from functools import lru_cache

import pymupdf
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from transformers import AutoTokenizer

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class PDFError(Exception):
    """The PDF cannot be read or has no usable text."""


def inspect_pdf(data):
    """Check raw bytes are a readable PDF. Returns the page count."""
    if not data.startswith(b"%PDF-"):
        raise PDFError("The file is not a PDF.")

    try:
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise PDFError("Password-protected PDFs are not supported.")
            if pdf.page_count == 0:
                raise PDFError("The PDF has no pages.")
            return pdf.page_count
    except PDFError:
        raise
    except Exception as exc:
        raise PDFError("The PDF could not be opened.") from exc


def extract_pdf_pages(pdf_path):
    """Extract text page by page, keeping the 1-based page number.
    Pages with no text (e.g. scanned images) are skipped.
    Returns (total page count, pages with text)."""
    pages = []

    with pymupdf.open(pdf_path) as pdf:
        total_pages = pdf.page_count
        for page_index in range(total_pages):
            text = pdf.load_page(page_index).get_text("text").strip()

            if not text:
                continue

            pages.append(
                Document(
                    page_content=text,
                    metadata={"page": page_index + 1},
                )
            )

    return total_pages, pages


@lru_cache(maxsize=1)
def _splitter():
    # Chunk length is measured in the embedding model's tokens, so every
    # chunk fits what the model reads (256, minus room for special
    # tokens), while the chunk text itself stays exactly as in the PDF.
    tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL)
    return RecursiveCharacterTextSplitter.from_huggingface_tokenizer(
        tokenizer,
        separators=["\n\n", "\n", ". ", " ", ""],
        chunk_size=250,
        chunk_overlap=30,
    )


def split_pages_into_chunks(pages):
    """Split each page into overlapping chunks. Each chunk keeps its page."""
    chunks = _splitter().split_documents(pages)
    return [chunk for chunk in chunks if chunk.page_content.strip()]
