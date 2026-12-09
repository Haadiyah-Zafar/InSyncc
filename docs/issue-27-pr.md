# [P3-01] Learning-material upload and access (#27)

Refs #27. This is the second step toward the Tutor Agent. The order is:

1. #23 classes and topics (done);
2. #27 material upload (this PR);
3. #28 extraction, chunking and embeddings;
4. #29 retrieval;
5. #30 the Tutor Agent.

The user chose to build each of these to its full scope, one at a time. A
different contributor must review this before #27 is closed.

## Sources

- **P0-07 (approved by Anum, 3 Nov 2026):**
  - S4: Supabase Storage.
  - S5: PDF, DOCX, Markdown and TXT, at most 10 MB.
  - S7 and S10: the background job contract (#19).
  - S22: friendly failure messages.
- **P0-03:** the read and write matrix. The class teacher writes; the teacher
  and enrolled students read class materials. D2: FastAPI plus RLS.
- **Candidate schema** (`INSYNC_SCHEMA_INVENTORY.md` §6): `LEARNING_MATERIAL` is
  `material_id`, `topic_id`, `title`, `file_path`, `status` (processing, ready,
  failed) and `uploaded_at`.
- **P0-09:** C1 envelope, C2 idempotency keys.
- **Decisions made by the user on 9 Dec 2026:**
  1. The agent to build toward is the **Tutor Agent**.
  2. Build #27 to #30 to their full scope, one at a time.
  3. Accept all four formats now.
  4. Provide an upload API and a demo seed command.
  5. Use **only the candidate-schema fields**: no uploader, size or hash
     columns.
  6. **The same file again is the same material**, and the teacher deletes a
     material to replace it. There are no versions.
  7. **The teacher and enrolled students** may download originals through a
     short-lived private link.

## Changes

- **Migration `0006_learning_material`:**
  - Creates the table with exactly the candidate fields, plus `material_status`.
  - `file_path` is unique.
  - RLS: clients may only SELECT, with the same readers as topics.
- **`app/services/material_storage.py`:** the Storage client.
  - It creates the private bucket on first use, with a 10 MB limit and only the
    approved types.
  - It supports upload, download, delete and 5-minute signed links.
  - It uses the service-role key, server-side only. Errors carry a safe reason,
    never response bodies.
- **`app/services/material_files.py`:** upload checks.
  - It checks the extension and size, and that the content matches the type:
    `%PDF-`, a DOCX package, or UTF-8 text without NUL bytes.
  - It makes file names safe, and gives a default title from the file name.
- **`app/services/material_upload.py`:**
  - Stores the material and finds an identical file through the hash in its path.
  - Builds the ingestion event.
  - The API and the seed command share it.
- **`app/api/materials.py`:** upload, list, read, download link, delete and
  retry.
- **`agents/materials.py`:** the `material_ingestion` workflow for
  `material.uploaded`.
  - Its #27 step checks that the stored file is intact (the hash matches) and
    that the material still exists.
  - When the job finally fails, the material is marked `failed`.
- **`agents/core/router.py`:**
  - `on_failure(workflow, hook)`: runs a hook when a job finally fails.
  - `storage_unavailable` is a temporary failure, so the worker retries it.
- **`agents/workflows.py`:** registers the ingestion workflow when Storage is
  configured.
- **`app/main.py`:** builds the Storage client and mounts the router.
- **`app/demo_seed.py`** and `npm run demo:seed`:
  - Creates the demo class with the 12 syllabus topics, 24 concept units and the
    12 materials from `fixtures/materials`, through the same upload code.
  - Optionally adds the other teacher's isolation class and invites students.
  - Running it again changes nothing.
- **Dependency:** `python-multipart==0.0.34`, which FastAPI needs for file
  uploads. `uv.lock` is updated.
- **Docs:** the "Learning materials" section of `backend/README.md`, and
  `backend/.env.example`.

## Decisions made within approved scope (please review)

- **The duplicate check uses the content hash in `file_path`**
  (`<class>/<topic>/<sha256>/<name>`). That keeps the approved columns only. The
  ingestion step also uses it to detect a changed file.
- **The bucket is private, and downloads use signed links.** The API checks
  access, then returns a link valid for 5 minutes. No Storage policies are
  needed.
- **Status codes:**
  - 413 for oversized files; 422 for other refused files;
  - 503 `storage_unavailable` when Storage is down (nothing is recorded);
  - 410 `file_missing` when a download finds no file.
- **A material stays `processing` after the #27 check.** It becomes `ready` only
  once #28 has extracted, chunked and embedded it, so nothing claims it is
  searchable before then.
- **Error codes are for the teacher only.** `processing_error` and `job_id` are
  shown only to the class teacher. Students see the status.
- **Delete:** the file is removed first, then the row, then the processing job
  is cancelled. If Storage is down, nothing is deleted.

## Checks run (9 Dec 2026)

- `npm run lint:python` and `npm run format:python:check`: passed. Prettier on the
  changed Markdown and `package.json`: passed.
- `npm run test:backend`: **584 passed, 0 failed**.
- New tests (an in-memory Storage stand-in, the local Supabase Postgres, and the
  real worker):
  - `test_material_files.py` (24): checks, names, and the Storage client.
  - `test_materials_api.py` (25): upload, duplicates, refusals, access, RLS,
    download, delete, outages and retry.
  - `test_material_ingestion.py` (5): the real worker; the file check; missing,
    changed and unreachable files; retry; a material deleted first.
  - `test_demo_seed.py` (2).
  - Updated migration and schema tests: 0005 ↔ 0006 both ways.
- **Real-service check, local Supabase Storage** (the key was loaded from
  `supabase status` into the environment and never printed). It ran with
  `fixtures/materials/02-loops.md`:
  - The upload created or found the bucket, and the download matched the file.
  - The 5-minute signed link served the same bytes.
  - The public URL and an unauthenticated request were both refused (400): the
    bucket is private.
  - Delete removed the file.
- `npm run db:migrate` applied `0005 → 0006_learning_material` locally.

### How the acceptance checks are covered

- **An authorized teacher uploads a supported file; invalid, oversized and
  foreign-class requests are refused:**
  - All four formats are accepted.
  - An `.exe`, a renamed binary, an empty file and an 11 MB file are refused,
    and nothing is stored or queued.
  - Students, invitees, other teachers and other classes' students can't upload
    (403 or 404).
  - Reads are refused for everyone except the teacher and enrolled students. RLS
    gives the same answer for every user in the world fixture.
- **Stored originals are traceable to material, topic and class, under the
  approved access policy:**
  - The path is `<class>/<topic>/<sha256>/<name>`, and the bucket is private.
  - Links are signed and short-lived, and handed out only after the API's access
    check.
- **Upload, storage and job failures give actionable states; duplicates follow
  the approved policy:**
  - A Storage outage gives 503 with no record. A queue outage marks the material
    `failed` (`not_queued`), and retry requeues it.
  - A missing, changed or unreachable file fails the job with its code, and the
    material shows `failed`. A temporary outage is retried automatically
    first.
  - An identical re-upload returns the same material. After a delete, the same
    file can be uploaded again.

## Not covered / follow-ups

- **Anum:** no new columns were added, so there's no extra schema sign-off.
  0006 creates the candidate table as specified.
- **#28:** text extraction (PDF, DOCX, Markdown, TXT), about 500-token chunks
  with 50 overlap, embeddings, and marking materials `ready`.
- **#31:** the teacher material screens can use these endpoints.
- **Not run:** the hosted Supabase project and CI. The API was not exercised
  end to end against live Storage; the live check covered the Storage client
  directly.
