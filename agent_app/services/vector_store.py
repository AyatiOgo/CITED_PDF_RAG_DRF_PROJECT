from functools import lru_cache

import chromadb
from chromadb.utils.embedding_functions import (
    SentenceTransformerEmbeddingFunction,
)
from django.conf import settings

COLLECTION_NAME = "documents"


@lru_cache(maxsize=1)
def get_collection():
    """Open the Chroma collection on first use (loading the embedding
    model is slow, so it is not done at import time)."""
    client = chromadb.PersistentClient(path=str(settings.CHROMA_PATH))
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        ),
        metadata={"hnsw:space": "cosine"},
    )


def chunk_id(document_id, index):
    return f"document_{document_id}_chunk_{index}"


def store_chunks(document_id, chunks):
    """Replace all stored chunks of a document with `chunks`."""
    collection = get_collection()
    delete_document_chunks(document_id)

    if not chunks:
        return 0

    collection.upsert(
        ids=[chunk_id(document_id, i) for i in range(len(chunks))],
        documents=[chunk.page_content for chunk in chunks],
        metadatas=[
            {
                "document_id": document_id,
                "chunk_index": i,
                "page": chunk.metadata["page"],
            }
            for i, chunk in enumerate(chunks)
        ],
    )
    return len(chunks)


def delete_document_chunks(document_id):
    get_collection().delete(where={"document_id": document_id})


def count_document_chunks(document_id):
    found = get_collection().get(where={"document_id": document_id}, include=[])
    return len(found["ids"])
