import json
import logging
import re

from agent_app.services.llm import chat

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You improve search queries for searching inside a document. "
    "Generate alternative queries that preserve the user's original "
    "intent while using different relevant terms and phrasing. "
    "Do not answer the question. Do not introduce new assumptions. "
    "Return only a valid JSON array of strings."
)


def expand_query(question, num_queries=3):
    """Return the original question followed by up to `num_queries`
    rephrasings. Falls back to just the question if the LLM fails."""
    if not question or not question.strip():
        raise ValueError("Question cannot be empty.")

    try:
        content = chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Original question: {question}\n"
                        f"Generate {num_queries} alternative search queries."
                    ),
                },
            ]
        )
    except Exception:
        logger.warning("Query expansion failed; using the original question.",
                       exc_info=True)
        return [question]

    # Remove Markdown code fences if the model includes them
    content = re.sub(
        r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.IGNORECASE
    )

    try:
        queries = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return [question]

    if not isinstance(queries, list):
        return [question]

    expanded = [question]
    seen = {question.strip().casefold()}

    for query in queries:
        if not isinstance(query, str):
            continue

        query = query.strip()

        if query and query.casefold() not in seen:
            expanded.append(query)
            seen.add(query.casefold())

        if len(expanded) >= num_queries + 1:
            break

    return expanded
