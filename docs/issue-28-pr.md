# [P3-02] Extraction, chunking and embeddings (#28)

Refs #28. This is the third step toward the Tutor Agent. The order is:

1. #23 classes and topics (done);
2. #27 material upload (done);
3. #28 extraction, chunking and embeddings (this PR);
4. #29 retrieval;
5. #30 the Tutor Agent.

A different contributor must review this before #28 is closed.

## Sources

- **P0-07 (approved by Anum):**
  - S3, amended 8 Dec 2026: the embedding model is
    `nvidia/nemotron-3.5-embed-1b:free`, 2048 dimensions, with no vector index
    for the pilot.
  - S6, 3 Nov 2026: chunks of about 500 tokens with 50 overlap.
  - S5: PDF, DOCX, Markdown and TXT.
  - S7 and S10: the job and worker contract (#19).
- **Candidate schema** (`INSYNC_SCHEMA_INVENTORY.md` §7): `MATERIAL_CHUNK` is
  `chunk_id`, `material_id`, `chunk_index`, `chunk_text` and
  `embedding vector(2048)`.
- **#18:** `EmbeddingClient`. It accepts one approved space, rejects another
  model or dimension, and never falls back to another model.
- **Decisions made by the user on 9 Dec 2026:**
  1. Extract with pypdf (PDF) and python-docx (DOCX).
  2. Estimate tokens from word counts.
  3. Use the candidate chunk fields, plus a unique `(material_id, chunk_index)`
     and nothing else.

## Changes

- **Migration `0007_material_chunk`:**
  - Installs `vector` in Supabase's `extensions` schema, creating the schema in
    a plain database.
  - Creates `material_chunk` with exactly the candidate fields, a unique
    `(material_id, chunk_index)`, and a check that `chunk_index >= 0`.
  - `embedding extensions.vector(2048) NOT NULL`, with no index.
  - RLS: clients may SELECT chunks with the same rule as their material.
    `insync_private.material_class_id` is a helper for that rule.
  - The downgrade keeps the `vector` extension.
- **`app/services/material_text.py`:** extraction.
  - pypdf reads PDFs page by page, python-docx reads paragraphs and tables, and
    Markdown and TXT are read as UTF-8.
  - The safe failure codes are `unreadable_file`, `encrypted_file` and
    `no_text`. There is no OCR.
- **`app/services/chunking.py`:** about 500 and 50 tokens, estimated from words.
  - It keeps paragraphs together, splits long ones at sentence ends, and splits
    a very long sentence between words.
  - The same text always gives the same chunks.
- **`agents/materials.py`:** the ingestion step now runs the whole pipeline:
  1. check the file;
  2. extract the text;
  3. chunk it;
  4. embed the chunks, in batches of 64 or fewer;
  5. in one transaction, replace the chunks and mark the material `ready`.
- **Failure handling:** each failure has its own code.
  - `embedding_unavailable` (including quota exhaustion) is temporary and is
    retried by the #19 policy, as `storage_unavailable` already is.
  - No key gives `embeddings_not_configured`.
- **Wiring:** `WorkflowServices.llm`, and the app passes its `LLMServices`. The
  demo seed only queues jobs and never embeds.
- **Dependencies:** `pypdf==7.3.1`, `python-docx==1.2.0` (which brings `lxml`)
  and `pgvector==0.5.1` (the SQLAlchemy vector type). `uv.lock` is updated.
- **Docs:** the "Learning materials" section of `backend/README.md`.

## Decisions made within approved scope (please review)

- **Calibrated token ratio.** It is 1.65 tokens per word, measured with the
  approved model on 9 Dec 2026. The 12 pilot materials (8,367 words) counted
  13,840 prompt tokens. That gives chunks of up to 303 words with a 30-word
  overlap.
  - Before calibration, the common rule of thumb (1.3) produced chunks of about
    560 real tokens. These materials are Markdown with Python code.
  - After calibration, the Loops material is estimated at 1,126 tokens, and the
    provider counted 1,145.
- **All or nothing.** Every chunk is embedded before anything is written. A
  failed run leaves no chunks and never a `ready` material.
- **Retries replace, never add.** A rerun deletes the old chunks in the same
  transaction, so retries and reprocessing can't leave duplicates.
- **Temporary versus permanent.** Provider outages and free-quota exhaustion
  get the approved automatic retries (3 attempts, waiting 1 then 5 minutes).
  Authentication and invalid requests fail at once. A model or dimension
  mismatch fails at once as `embedding_mismatch`.
- **Vector type.** The column is written as `extensions.vector(2048)`, so it
  doesn't depend on `search_path`. #29's similarity query should name the
  operator's schema in the same way.
- **No cap on chunks per material.** A 10 MB text file could mean many
  embedding calls on the free quota. Most PDFs that size are mostly images.

## Checks run (9 Dec 2026)

- `npm run lint:python` and `npm run format:python:check`: passed. Prettier on the
  changed Markdown: passed.
- `npm run test:backend`: **617 passed, 0 failed**.
- **New tests**, using deterministic doubles: the real `EmbeddingClient` over the
  scripted #18 transport, and the in-memory Storage stand-in.
  - `test_material_text.py` (18):
    - PDF extraction (real PDFs built in memory), DOCX paragraphs and tables,
      and Markdown and TXT;
    - scanned, encrypted, corrupt, empty and badly encoded input;
    - chunk sizes, overlap, sentence and word splits, determinism, and every
      pilot material.
  - `test_material_ingestion.py` (18, with the real #19 worker on the local
    Postgres):
    - a pilot material becomes `ready` with ordered 2048-dimension chunks;
    - all formats work;
    - reprocessing replaces the chunks;
    - corrupt, empty or unreadable files leave no chunks;
    - a provider outage is retried, never exposed as `ready`, and then
      recovers;
    - an exhausted provider marks the material `failed`;
    - a wrong dimension, a wrong model, a refused authentication and a missing
      key each fail at once;
    - missing, changed or unreachable files, plus retry;
    - deleted materials: their chunks go with them, and a waiting job skips
      them.
  - `test_material_chunk_access.py` (2):
    - RLS lets only the class teacher and enrolled students read chunks;
    - chunk positions are unique, and the column takes only 2048 dimensions.
  - Migration test: 0006 ↔ 0007 both ways. The model and migration comparison is
    empty.
- **Real-provider checks** (OpenRouter, the key from `backend/.env`, never
  printed):
  - One call with the 2 chunks of `08-recursion.md`: 2 vectors, 2048 dimensions,
    finite, unit norm, distinct, 1.3 s.
  - Two calibration calls with all the pilot chunks (27, then 36 after
    calibration).
- **Real-service end-to-end check** on the disposable test database:
  - It used synthetic users (no accounts were created), the real upload service,
    real local Supabase Storage, the real worker and real embeddings.
  - `02-loops.md` went from `processing` to `ready` with 3 chunks of 2048
    dimensions each.
  - The stored test file was removed afterwards.
- `npm run db:migrate` applied `0006 → 0007_material_chunk` locally.

### How the acceptance checks are covered

- **Real sample Programming Fundamentals materials produce retrievable,
  source-traceable chunks:**
  - The pilot materials pass both through the doubles and end to end with the
    real provider.
  - Every chunk carries its material and position (`material_id`,
    `chunk_index`), in text order. The material leads to its topic and class.
- **Empty, corrupt and unsupported input, provider failure, dimension mismatch
  and repeated processing are tested:** see the test list above.
- **Failed or partial ingestion is never shown as ready; updated materials
  follow the approved rules:**
  - Chunks are written only with the `ready` status, in one transaction.
  - Delete-to-replace (#27) removes the chunks with the material.

## Not covered / follow-ups

- **#29:** retrieval of the top 3 chunks by similarity, filtered by class and
  topic first (AGENTS.md).
- **Anum:** no columns were added beyond the candidate table, only the unique
  rule the user chose.
- **Not run:** the hosted Supabase project and CI. In the running app, the
  worker calls embeddings on the app's event loop; the end-to-end check ran the
  worker in a script.
