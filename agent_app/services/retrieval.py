from functools import lru_cache

from sentence_transformers import CrossEncoder

from agent_app.services.query_expansion import expand_query
from agent_app.services.vector_store import (
    count_document_chunks,
    get_collection,
)


@lru_cache(maxsize=1)
def get_reranker():
    return CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")


def search_document(question, document_id, top_k=5, candidate_k=15):
    """Find the chunks of one document that best answer `question`.

    Retrieves candidates for the question and its rephrasings, then
    reranks them all against the original question."""
    if not question or not question.strip():
        raise ValueError("Question cannot be empty.")

    if top_k < 1 or candidate_k < 1:
        raise ValueError("top_k and candidate_k must be at least 1.")

    available = count_document_chunks(document_id)
    if available == 0:
        return []

    collection = get_collection()
    where = {"document_id": document_id}
    candidates = {}

    for query in expand_query(question):
        retrieved = collection.query(
            query_texts=[query],
            n_results=min(candidate_k, available),
            where=where,
            include=["documents", "metadatas", "distances"],
        )

        for chunk_id, content, metadata, distance in zip(
            retrieved["ids"][0],
            retrieved["documents"][0],
            retrieved["metadatas"][0],
            retrieved["distances"][0],
        ):
            if chunk_id not in candidates:
                candidates[chunk_id] = {
                    "chunk_id": chunk_id,
                    "content": content,
                    "page": metadata["page"],
                    "distance": float(distance),
                }

    if not candidates:
        return []

    candidate_list = list(candidates.values())
    scores = get_reranker().predict(
        [(question, candidate["content"]) for candidate in candidate_list]
    )

    for candidate, score in zip(candidate_list, scores):
        candidate["rerank_score"] = float(score)

    candidate_list.sort(key=lambda item: item["rerank_score"], reverse=True)

    return candidate_list[:top_k]
