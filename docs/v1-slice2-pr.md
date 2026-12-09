# V1 redesign, slice 2: live teacher screens

Related to #25 and #31. This builds on slice 1 (`feat/32-v1-student-screens`):
merge that first, or open this PR against it. It doesn't close an issue. The
remaining teacher screens follow in slice 3. Plan: `docs/demo-pathway.md`.

## Issue and outcome

The teacher side is rebuilt on the V1 design (`design/README.md`, "Teacher"
pages). Screens with a backend use the live API; the rest of each page uses
sample values, with no on-screen tag (user decision, 9 Dec 2026).

| V1 screen       | Route                       | Data                                                                                                                                                                                                                                                                                                 |
| --------------- | --------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Teacher shell   | `/teacher/*`                | **Live:** the class switcher lists the teacher's classes, and the chosen class is remembered. "+ New class" creates one; that screen isn't designed yet, so this is the smallest form. **Sample:** the counts beside Recommendations, Quiz questions and Group proposals                             |
| T01 Dashboard   | `/teacher`                  | **Live:** material gaps (the tutor's "not covered" questions, grouped by topic, which the teacher can mark as handled) and counts of ready, processing and failed files. **Sample:** the mid-quiz banner, Waiting for you, the concept snapshot and Live now                                         |
| T05 Class       | `/teacher/class`            | **Live:** the student table (enrolled, invited, declined); inviting by email, one per line, with any address that has no account reported; withdrawing an invitation or removing a student; topics and concepts; rename; archive after typing the class name again                                   |
| T08 Materials   | `/teacher/materials`        | **Live:** every file in the class with Ready, Processing or Failed and a plain-language reason (for example, "No text was found (a scanned PDF?)"); Retry, Open and Delete; upload by drag-and-drop or Choose file, with a title and topic. Statuses refresh every 4 s while something is processing |
| Other nav items | questions, groups, insights | The existing previews until slice 3. Recommendations, Sessions, Live groups and Quizzes show "coming next"                                                                                                                                                                                           |

After sign-in, teachers land on `/teacher` and students on `/student`.

## Changes

- `src/lib/insync.ts` adds the teacher calls:
  - classes: create, rename, archive;
  - members: list, invite, remove;
  - topics and concepts;
  - materials: upload (multipart, 120 s timeout), retry, delete;
  - tutoring flags: list and resolve.
- `src/features/teacher/` adds `TeacherLayout` (with the class context),
  `TeacherDashboard`, `ClassPage` and `MaterialsPage`.
- `src/styles/v1.css` adds the teacher sidebar, class picker, fields, tables,
  split layout, drop zone and concept-state grid.
- `App.tsx` adds the `/teacher/*` routes behind `RequireTeacher`. `/dashboard`
  now sends teachers to `/teacher`.

## Acceptance evidence

- `npx tsc --noEmit`: passed.
- `npx vitest run --testTimeout=30000`: **97 passed**. The longer timeout is
  explained in the slice 1 notes.
- `npx vite build`: passed.
- **New tests** (`teacher.test.tsx`, against a fake API):
  - **Class:** members and their counts are listed. An invitation posts the
    email. An address without an account is reported back by name.
  - **Materials:** a failed file shows the plain-language reason for `no_text`.
    Retry posts to `/materials/{id}/retry`. Upload sends multipart `FormData`
    with the file.
  - **Dashboard:** two flags on one topic show as "2 times", with the student's
    question. "Mark handled" posts to the resolve endpoint.

**Not checked in a browser:** the signed-in teacher screens. They need the
frontend's Supabase settings and a seeded teacher.

## Contracts and shared files

- No backend change. The routes in `App.tsx` changed (described above).

## Review

Reviewer: <!-- a different contributor's GitHub handle -->

- [ ] A different contributor has reviewed the change.
- [ ] Relevant checks pass and review conversations are resolved.
- [x] Documentation matches the change; no credentials are included.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
