# [P3-03] Authorized top-three material retrieval (#29)

Refs #29. This is the last step before the Tutor Agent. The order is:

1. #23 classes and topics (done);
2. #27 material upload (done);
3. #28 extraction, chunking and embeddings (done);
4. #29 retrieval (this PR);
5. #30 the Tutor Agent.

A different contributor must review this before #29 is closed.

## Sources

- **P0-07 S6 (approved 3 Nov 2026):** the top 3 chunks.
- **P0-07 S3a (8 Dec 2026):** the approved embedding space is
  `nvidia/nemotron-3.5-embed-1b:free`, 2048 dimensions, with no index.
- **AGENTS.md:** filter by authorized class and current topic before similarity
  selection. Backend authorization must enforce the access matrix.
- **P0-03:** the class teacher and enrolled students read class materials.
  Rule E: a removal ends access at once.
- **P0-05 G:** "missing material" means no chunk above the relevance threshold.
  The tutor's response to it, including the instructor flag, belongs to #30.
- **Q14** left "similarity acceptance" open.
- **Decisions made by the user on 9 Dec 2026:**
  1. The threshold is **0.15**, chosen from a measurement with the approved model
     (below).
  2. Retrieval is **internal**: the Tutor Agent uses it, and there's no API
     endpoint of its own.

### The threshold measurement (real model, 9 Dec 2026)

The 36 chunks of the 12 pilot materials were scored against 34 questions:

| Questions                                   | Best chunk in the student's topic |
| ------------------------------------------- | --------------------------------- |
| 25 on-topic (2 per topic, varied phrasing)  | 0.19–0.53                         |
| 6 off-topic (photosynthesis, football, ...) | 0.03–0.10                         |
| 3 asked under the wrong topic               | 0.09–0.18                         |

At 0.15, every on-topic question finds material and every off-topic question
gets "not covered", with a margin of 0.05. One wrong-topic question (binary
search, asked under Recursion, 0.18) would still return a weak chunk.

## Changes

- **`app/services/retrieval.py`:** `Retriever.retrieve(db, user, topic_id,
question, request_id)` works in four steps.
  1. **Access, on every call.** It allows the class teacher or a currently
     enrolled student. Anyone else gets `RetrievalDenied`: `not_found`, or
     `not_enrolled` for invitees. This is checked before any provider call.
  2. **Material state.** A topic with no materials gives `no_material`. If its
     materials are all processing or failed, it gives `not_ready`, with counts.
  3. **Search inside the topic only.** The SQL `WHERE` limits candidates to that
     topic's `ready` materials in the topic's class. Only then does `ORDER BY`
     rank by cosine distance. The operator is schema-qualified
     (`OPERATOR(extensions.<=>)`).
  4. **Results.** Up to 3 chunks scoring at least 0.15 give `found`; none gives
     `no_match`. Each chunk carries its material, title, position, text and
     score.
- **Embedding failures** raise `RetrievalUnavailable`: `embedding_unavailable`,
  `embedding_mismatch` or `embeddings_not_configured`. A failed call is never
  reported as `no_match`.
- **The question** is embedded once, with the interactive deadline (S8a), and is
  never logged.
- **Docs:** a Retrieval section in `backend/README.md`.
- No migration, no new dependency and no API change.

## Checks run (9 Dec 2026)

- `npm run lint:python` and `npm run format:python:check`: passed. Prettier on the
  changed Markdown: passed.
- `npm run test:backend`: **635 passed, 0 failed**.
- `tests/db/test_retrieval.py` (18). The vectors are built by hand, so every
  score is exact; the embedder is a stand-in.
  - The top 3 are returned in order. Chunks below the threshold are dropped,
    and fewer than three is fine. No relevant chunk gives `no_match`.
  - A perfect match planted in another class, and in another topic of the same
    class, is never returned.
  - Only `ready` materials are searched. `no_material` and `not_ready` are
    reported without any provider call.
  - Provider down, a model mismatch and a missing key raise distinct errors, not
    `no_match`.
  - Invitees, declined students, other classes' students, unlinked students and
    other teachers are refused before any provider call. A removed student is
    refused at once.
- **Real-provider check on the disposable test database.** It used synthetic
  users (no accounts were created), real local Storage, the real worker and real
  embeddings.
  - The pilot Loops material went into class A, and the other class's Loops
    material, with `KESTREL-ISOLATION-7Q4`, into class B.
  - Class A's student got 3 Loops chunks (0.39–0.52) for "Why does range(1, 5)
    stop at 4?" and for a while-loop question.
  - "What is photosynthesis?" gave `no_match`.
  - The marker never appeared for class A.
  - Class B's student got their own class's chunks.
  - Asking in class B's topic as a class A student was refused (`not_found`).
    So was an invitee (`not_enrolled`), and a student just removed from the
    class.

### How the acceptance checks are covered

- **Known questions retrieve the expected sources from the allowed class and
  topic:** shown by the real-provider check, and by the ordered, exact-score
  tests.
- **A closer vector from another class can never be returned, and membership
  changes are respected:** shown by the planted perfect matches, the
  removed-student test, and the live isolation check with the marker.
- **No match, fewer than three matches, and ingestion or provider failures stay
  distinguishable:** they give `no_match`; `found` with fewer chunks;
  `no_material` or `not_ready`; and `RetrievalUnavailable` with a code,
  respectively.

## Not covered / follow-ups

- **#30:** the Tutor Agent uses `Retriever`.
  - It maps `no_match` to P0-05 G's "the course material does not cover this"
    message and the instructor-review flag.
  - It maps `RetrievalUnavailable` to the S22 friendly message.
- **No vector index** (S3 option B). Every search scans one topic's chunks, which
  is fine at pilot scale.
- **Not run:** the hosted Supabase project and CI.
