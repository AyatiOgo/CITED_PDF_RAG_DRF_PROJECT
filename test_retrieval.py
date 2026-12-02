"""Debug script: show what retrieval returns for a question.

Usage: python test_retrieval.py <document_id> "your question"
"""
import os
import sys

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "agent_prod.settings")
django.setup()

from agent_app.services.retrieval import search_document  # noqa: E402


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)

    document_id, question = int(sys.argv[1]), sys.argv[2]
    results = search_document(question, document_id=document_id, top_k=10)

    if not results:
        print("No chunks retrieved.")
        return

    for result in results:
        print(
            f"\nPage: {result['page']} | "
            f"Rerank score: {result['rerank_score']:.4f} | "
            f"Distance: {result['distance']:.4f}"
        )
        print(result["content"][:300])
        print("-" * 70)


if __name__ == "__main__":
    main()
