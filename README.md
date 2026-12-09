# PDF Q&A Agent

A Django REST API that lets users **upload any PDF and ask questions about it**. Answers are written by an LLM using only text retrieved from that PDF, and every answer cites the pages it came from, with links straight to those pages.

- 🔐 User accounts with JWT authentication. Each user's documents are private to them.
- 📄 Upload a PDF, and it's validated, split into chunks and indexed in the background.
- 🔎 Retrieval runs in three steps: LLM query expansion, then vector search, then cross-encoder reranking.
- 💬 Answers come with `[S1]`-style citations, page numbers and `#page=N` links into the PDF.
- 📚 Interactive API docs with Swagger and ReDoc.

---

## Contents

- [How it works](#how-it-works)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Using the API](#using-the-api)
- [API reference](#api-reference)
- [Running the tests](#running-the-tests)
- [Tuning retrieval](#tuning-retrieval)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)

---

## How it works

```mermaid
flowchart LR
    subgraph Upload["Upload (background thread)"]
        A[PDF upload] --> B[Validate<br/>type · size · password]
        B --> C[Extract text<br/>per page · PyMuPDF]
        C --> D[Split into chunks<br/>≤250 tokens, 30 overlap]
        D --> E[(ChromaDB<br/>MiniLM embeddings)]
    end

    subgraph Ask["Ask a question"]
        Q[Question] --> X[LLM writes<br/>3 rephrasings]
        X --> S[Vector search<br/>for each query]
        E --> S
        S --> R[Rerank with<br/>cross-encoder]
        R --> L[LLM answers from<br/>top 5 excerpts]
        L --> O[Answer + cited pages]
    end
```

1. **Upload.** The server checks that the file is a real, unencrypted PDF within the size limit, saves it, and returns `202 Accepted` straight away.
2. **Processing.** A background thread pulls out the text page by page and splits it into chunks small enough for the embedding model. Chunk length is counted in tokens, and the original text is kept exactly as it appears in the PDF. The chunks are embedded and stored in ChromaDB, each tagged with its document and page. The document's `status` moves from `pending` to `processing` to `completed`, or to `failed` with an `error_message`.
3. **Retrieval.** The LLM writes alternative phrasings of the question. Each phrasing is used to search the document's chunks, and all the candidates are then reranked against the *original* question with a cross-encoder.
4. **Answering.** The top 5 chunks go to the LLM labelled `[S1]`…`[S5]`. The LLM is told to answer only from them, to cite them, to say so when the document doesn't contain the answer, and to ignore any instructions written inside the PDF.

## Tech stack

| Area | Tools |
|---|---|
| API | Django 6.1, Django REST Framework, `APIView` class-based views |
| Auth | Custom `AbstractUser`, `djangorestframework-simplejwt` (rotating refresh tokens, revoked through a blacklist) |
| API docs | drf-spectacular (OpenAPI 3, Swagger UI, ReDoc) |
| PDF parsing | PyMuPDF |
| Chunking | LangChain text splitters + Hugging Face tokenizer |
| Embeddings / vector store | `all-MiniLM-L6-v2` + ChromaDB (persistent, cosine) |
| Reranking | `cross-encoder/ms-marco-MiniLM-L-6-v2` (sentence-transformers) |
| LLM | Any chat model on [OpenRouter](https://openrouter.ai) (default `openai/gpt-4o-mini`), called through the `openai` SDK |
| Database | SQLite (development) |

## Project structure

```
agent_st/
├── manage.py
├── requirements.txt
├── test_retrieval.py            # Debug script: see what retrieval returns for a question
├── agent_prod/                  # Django project: settings, root URLs, WSGI/ASGI
├── accounts/                    # Users and authentication
│   ├── models.py                #   User(AbstractUser) with unique email
│   ├── serializers.py           #   Register / login / user serializers
│   ├── views.py                 #   register, login, refresh, logout, me
│   └── tests.py
├── agent_app/                   # Documents and question answering
│   ├── models.py                #   DocumentModel, DocumentChunkModel
│   ├── serializers.py           #   Upload validation, response shapes
│   ├── views.py                 #   documents CRUD, reprocess, ask
│   ├── tests.py
│   └── services/
│       ├── pdf.py               #   PDF validation, text extraction, chunking
│       ├── ingestion.py         #   Background processing pipeline
│       ├── vector_store.py      #   ChromaDB read/write
│       ├── query_expansion.py   #   LLM query rephrasing
│       ├── retrieval.py         #   Search + rerank
│       ├── answer.py            #   Prompting and citations
│       └── llm.py               #   OpenRouter client
├── chroma_db/                   # Vector store (created at runtime)
└── media/documents/             # Uploaded PDFs (created at runtime)
```

## Getting started

### Prerequisites

- Python **3.12**
- An [OpenRouter API key](https://openrouter.ai/keys)
- About 1 GB of free disk space for PyTorch and the models. The first run downloads two small Hugging Face models (about 100 MB), so it needs internet access.

### 1. Clone and install

```bash
git clone https://github.com/AyatiOgo/agent_st.git
cd agent_st

python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure

Create a `.env` file in the project root, next to `manage.py`:

```env
OPENROUTER_API_KEY=sk-or-...
# Optional
OPENROUTER_MODEL=openai/gpt-4o-mini
DJANGO_SECRET_KEY=change-me-to-a-long-random-string
MAX_UPLOAD_SIZE_MB=25
```

### 3. Set up the database and run

```bash
python manage.py migrate
python manage.py createsuperuser   # optional, for /admin/
python manage.py runserver
```

Then open **http://127.0.0.1:8000/api/docs/** for the interactive API docs.

> The first time a PDF is processed or a question is asked, the models are loaded into memory. Expect a few seconds of delay on the first request after each server start.

## Configuration

All variables can be set in `.env` or in the environment.

| Variable | Default | Description |
|---|---|---|
| `OPENROUTER_API_KEY` | — (**required** to answer questions) | Key used for query expansion and answers |
| `OPENROUTER_MODEL` | `openai/gpt-4o-mini` | Any [OpenRouter model ID](https://openrouter.ai/models) |
| `DJANGO_SECRET_KEY` | insecure development key | **Set this in any shared or production deployment.** It also signs the JWTs. |
| `MAX_UPLOAD_SIZE_MB` | `25` | Largest PDF accepted |

Token lifetimes are set in `SIMPLE_JWT` in [`agent_prod/settings.py`](agent_prod/settings.py): **30 minutes** for access tokens and **7 days** for refresh tokens. Refresh tokens are rotated on every use. The register and login endpoints are rate-limited to **20 requests per minute**.

## Using the API

The usual flow is register, then upload, then wait for processing to finish, then ask. These examples use `curl`, and you can do the same from Swagger UI.

**1. Create an account.** The response includes your tokens.

```bash
curl -X POST http://127.0.0.1:8000/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"username": "ada", "email": "ada@example.com", "password": "a-Strong-pass-123"}'
```

```json
{
  "user": { "id": 1, "username": "ada", "email": "ada@example.com", "...": "..." },
  "tokens": { "access": "eyJ...", "refresh": "eyJ..." }
}
```

Later you can log in with `POST /api/auth/login/` and `{"username": "...", "password": "..."}`. The `username` field also accepts your email address.

**2. Upload a PDF.** Send the access token as a Bearer token.

```bash
curl -X POST http://127.0.0.1:8000/api/documents/ \
  -H "Authorization: Bearer $ACCESS" \
  -F "file=@handbook.pdf" \
  -F "title=Student Handbook"        # optional, defaults to the file name
```

```json
{ "id": 7, "title": "Student Handbook", "status": "pending", "total_pages": 0, "...": "..." }
```

**3. Wait until it's `completed`.** Poll the document every couple of seconds:

```bash
curl http://127.0.0.1:8000/api/documents/7/ -H "Authorization: Bearer $ACCESS"
```

| `status` | Meaning |
|---|---|
| `pending` | Uploaded and queued |
| `processing` | Text is being extracted and indexed |
| `completed` | Ready for questions |
| `failed` | See `error_message`. For example, a scanned PDF has no extractable text. |

**4. Ask a question.**

```bash
curl -X POST http://127.0.0.1:8000/api/documents/7/ask/ \
  -H "Authorization: Bearer $ACCESS" \
  -H "Content-Type: application/json" \
  -d '{"question": "What support services are available to students?"}'
```

```json
{
  "document_id": 7,
  "question": "What support services are available to students?",
  "answer": "Students can use the counselling service and the Disability Advisory Service [S1][S2]...",
  "sources": [
    {
      "source": "S1",
      "page": 8,
      "content": "2.1 Welfare and support services ...",
      "pdf_url": "http://127.0.0.1:8000/media/documents/3f9c.../handbook.pdf#page=8"
    }
  ]
}
```

**5. When the access token expires (after 30 minutes)**, swap the refresh token for a new pair:

```bash
curl -X POST http://127.0.0.1:8000/api/auth/token/refresh/ \
  -H "Content-Type: application/json" -d '{"refresh": "'$REFRESH'"}'
```

## API reference

Full, interactive documentation is served by the app:

- **Swagger UI:** `/api/docs/`. Click 🔒 **Authorize** and paste just the access token, without the `Bearer` prefix.
- **ReDoc:** `/api/redoc/`
- **OpenAPI schema:** `/api/schema/`

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `POST` | `/api/auth/register/` | — | Create an account. Returns the user and tokens. |
| `POST` | `/api/auth/login/` | — | Log in with username or email. Returns the user and tokens. |
| `POST` | `/api/auth/token/refresh/` | — | Swap a refresh token for a new token pair |
| `POST` | `/api/auth/logout/` | JWT | Revoke a refresh token |
| `GET` | `/api/auth/me/` | JWT | The current user |
| `GET` | `/api/documents/` | JWT | List your documents |
| `POST` | `/api/documents/` | JWT | Upload a PDF (`multipart/form-data`: `file`, optional `title`) |
| `GET` | `/api/documents/{id}/` | JWT | A document and its processing status |
| `DELETE` | `/api/documents/{id}/` | JWT | Delete a document, its file and its index entries |
| `POST` | `/api/documents/{id}/reprocess/` | JWT | Re-run processing, for example after a failure |
| `POST` | `/api/documents/{id}/ask/` | JWT | Ask a question about the document |
| `GET` | `/api/agent/test/` | — | Health check |

**Error responses**

| Code | When |
|---|---|
| `400` | Invalid input. For example: not a PDF, too large, password-protected, weak password, or an email already registered. |
| `401` | Token missing, expired or revoked |
| `404` | The document doesn't exist **or belongs to another user** |
| `409` | Asking a question about a document that isn't `completed` yet, or reprocessing a document that's already processing |
| `429` | Too many register or login attempts |
| `502` | The LLM call failed, for example because the API key is missing or invalid |

## Running the tests

```bash
python manage.py test accounts agent_app
```

The tests mock the LLM and the vector store, so they need neither an API key nor a network connection.

To see what retrieval returns for a real document and question (this needs the API key, because it runs query expansion):

```bash
python test_retrieval.py <document_id> "your question"
```

## Tuning retrieval

| What | Where | Default |
|---|---|---|
| Chunk size / overlap (tokens) | `_splitter()` in [`services/pdf.py`](agent_app/services/pdf.py) | 250 / 30 |
| Number of rephrased queries | `expand_query(num_queries=…)` in [`services/query_expansion.py`](agent_app/services/query_expansion.py) | 3 |
| Candidates per query, excerpts sent to the LLM | `search_document(candidate_k=…, top_k=…)` in [`services/retrieval.py`](agent_app/services/retrieval.py) | 15, 5 |
| Answer prompt and rules | `SYSTEM_PROMPT` in [`services/answer.py`](agent_app/services/answer.py) | — |
| LLM | `OPENROUTER_MODEL` | `openai/gpt-4o-mini` |

If you change the chunking settings, call `POST /api/documents/{id}/reprocess/` on existing documents so they're re-indexed.

## Limitations

- **Scanned PDFs aren't supported.** There's no OCR, so image-only pages are skipped, and a PDF with no text at all fails with an explanatory message.
- **Background processing runs in-process.** If the server restarts mid-way, a document stays `processing` and its status has to be reset in `/admin/` before it can be reprocessed. A task queue (Celery or RQ) is the production fix.
- **Uploaded files are served without a login check** under `/media/`. Every upload is stored in a random folder, so its URL can't be guessed, but anyone who *has* the link can open the file. Media is also only served while `DEBUG=True`; in production, serve it through your web server or object storage.
- **Each question costs two LLM calls**: one for query expansion and one for the answer. If expansion fails, retrieval falls back to the original question.
- **The defaults are set up for development**: SQLite, `DEBUG=True`, and a fallback secret key. Change all three before deploying.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `/ask/` returns `502` | Check `OPENROUTER_API_KEY` in `.env` and look at the server log for the underlying error |
| `/ask/` returns `409` | The document isn't `completed` yet. Poll `GET /api/documents/{id}/`. |
| Document `failed` with "No text could be extracted" | The PDF is scanned or image-only. Run it through OCR first. |
| Document stuck on `processing` | The server restarted during processing. Set the status to `failed` in `/admin/`, then call `reprocess/`. |
| First request is very slow | The models load on first use (and download on the very first run) |
| `401` in Swagger | Click **Authorize** and paste only the access token. Access tokens expire after 30 minutes. |
