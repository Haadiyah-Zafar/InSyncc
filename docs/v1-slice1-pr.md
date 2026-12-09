# V1 redesign, slice 1: design system, API client and live student screens

Related to #22, #32 and #69. This slice doesn't close any of them; their
remaining screens follow in slices 2 and 3. Plan: `docs/demo-pathway.md`.

## Issue and outcome

The student side is rebuilt on the V1 design handoff (`design/README.md`). Where
the backend exists, screens use the live API; elsewhere they show sample values,
as the user decided on 9 Dec 2026, without an on-screen tag.

| V1 screen               | Route                                               | Data                                                                                                                                                                                                                                    |
| ----------------------- | --------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 00 Sign in              | `/login`, `/signup`, `/reset-password`              | **Live** (Supabase Auth; existing forms in the V1 layout)                                                                                                                                                                               |
| 01 Home                 | `/student`                                          | **Live:** invitations (accept or decline), classes, topics, tutoring sessions, ready materials with download links. **Sample:** the group card, My progress                                                                             |
| 02 Session welcome      | `/student/topics/:id/start`                         | **Live:** starts a tutoring session                                                                                                                                                                                                     |
| 04 Lesson board + tutor | `/student/sessions/:id`                             | **Live:** Ask + circle and typed questions go to the Tutor Agent (#30); replies show the explanation, worked example and sources, and the note waits for the learner's approval. Board cards are built from the live topic and concepts |
| 06 Check understanding  | the panel on the session screen                     | **Live:** a multiple-choice check, marked by the server; the level updates                                                                                                                                                              |
| 07 Session history      | `/student/sessions/:id/history`, `/student/history` | **Live:** timeline, filters and summary from the stored session                                                                                                                                                                         |
| Group work, My progress | `/student/group`, `/student/progress`               | The existing previews for now; rebuilt with sample data in slice 3                                                                                                                                                                      |

## Changes

- **Design system:**
  - `src/styles/tokens.css` is copied from `design/tokens.css`.
  - `src/styles/v1.css` adds the shell, sidebar, cards, chips, session bar,
    panels, timeline and sign-in layout.
  - Google Fonts in `index.html`: Bricolage Grotesque, Figtree and JetBrains Mono.
- **API client** (`src/lib/api.ts`):
  - `apiRequest` handles GET, POST, PATCH and DELETE, JSON or multipart.
  - Every change sends an `Idempotency-Key` (P0-09 C2).
  - It returns the envelope's error `code` and `message` (C1).
  - Timeouts are configurable; tutor questions get 60 s, covering the 45 s
    interactive deadline.
- **Typed endpoint calls** in `src/lib/insync.ts`: `/me`, classes, invitations,
  topics, concepts, materials, download links, and the tutoring session, ask,
  answer and end calls.
- **Student screens** in `src/features/student/`.
- **Whiteboard** (from the local branch `feat/69-session-whiteboard-panel`, the
  user's own commits from 4 and 7 Dec):
  - The board, Ask + circle, inline editing and the approve-or-dismiss card come
    in as they were.
  - `WhiteboardPreview` gains an optional `askTutor` prop. Circled or selected
    cards and typed questions are sent to the live tutor; without the prop, the
    board keeps its sample behaviour.
- **Routing.** V1 routes render without the old header. `/dashboard` sends
  students to `/student`. The teacher area and the previews keep the old shell
  until slice 2.

## Acceptance evidence

**Checks:**

- `npx tsc --noEmit`: passed.
- `npx vitest run --testTimeout=30000`: **94 passed**.
  - At the default 5 s timeout, a full run on this machine timed out in
    unrelated preview tests while the machine was under load. The same tests
    pass when given more time.
- `npx vite build`: passed.
- **New tests** (`student.test.tsx`):
  - the client sends JSON and an idempotency key, and surfaces the backend's
    error code;
  - the check panel posts the selected option, reveals the correct option only
    after marking, and asks for a question first when there is none;
  - Ask + circle composes the learner's words plus the circled content (capped
    at 1,000 characters), shows the live AI-labelled reply with its sources,
    and keeps the suggested note waiting for approval.
- **App test:** the 404 example moved from `/student/private`, now a real area,
  to `/no-such-page`.
- **Browser check:** the V1 sign-in renders with its hero and card.

**Not checked in a browser:** the signed-in screens. They need
`VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` in `frontend/.env`, plus a
student account.

## Contracts and shared files

- `App.tsx` routing changed (described above).
- `WhiteboardPreview.tsx` now includes the 7 Dec whiteboard work and the
  optional `askTutor` and `onTutorReply` props.
- No backend change.
- `.claude/launch.json` (a local dev-server entry) is not part of this PR.

## Review

Reviewer: <!-- a different contributor's GitHub handle -->

- [ ] A different contributor has reviewed the change.
- [ ] Relevant checks pass and review conversations are resolved.
- [x] Documentation matches the change; no credentials are included.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
