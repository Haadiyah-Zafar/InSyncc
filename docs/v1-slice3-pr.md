# V1 redesign, slice 3: the remaining screens with sample data

Related to #25, #31 and #68. This builds on slices 1 and 2, which are merged in
#115 and #116. It doesn't close an issue. Plan: `docs/demo-pathway.md`.

## Issue and outcome

Every V1 design screen (`design/README.md`) is now built. This slice covers the
screens whose backend doesn't exist yet. As decided on 9 Dec 2026, they use
made-up values with no on-screen "sample" tag. The values come from one roster
and the demo class's Loops topic, so the numbers match across screens and with
the slice 2 dashboard. They are never sent to the API. Decisions taken on these
screens stay on the page and are lost on reload.

| V1 screen                 | Route                      | What works                                                                                                                                                           |
| ------------------------- | -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 03 Scratch board          | `/student/scratch`         | An empty personal board ("A clean slate.") with the board tools; linked from every live session                                                                      |
| 05 Tutor suggestion       | `/student/example`         | A Loops lesson with a separate suggestion card. Each change is approved on its own; editing the note makes the suggestion out of date, which turns Approve off       |
| 08 Shared group workspace | `/student/group`           | Group Maple: members, live activity, the teacher-observing notice, chat, and a whiteboard and Python editor that each have their own control holder                  |
| My progress               | `/student/progress`        | Correct answers out of all answers per concept, the state, and quiz accuracy beside weighted score. Not drawn on the canvas, so it follows the Home progress card    |
| T02 Recommendations       | `/teacher/recommendations` | Evidence with exact fractions, what happens on approval and who carries it out; Approve / Dismiss                                                                    |
| T03 Quiz question review  | `/teacher/questions`       | The question needed mid-quiz and two drafts. The correct answer is shown to the teacher only. Approve, Edit (saving makes a new version) and Reject                  |
| T04 Group proposal        | `/teacher/groups`          | Balanced groups with scores and means. The student with no data must be placed before Approve is available; a full group is refused                                  |
| T06 Observe a live group  | `/teacher/live`            | Group switcher, the notice students see, Take control and Hand back for each surface separately, read-only chat and activity                                         |
| T07 Insights              | `/teacher/insights`        | Students × concepts with fractions, quiz average, trend, the AI-written summary, the class-level proposal and recurring mistakes                                     |
| T09 Quizzes               | `/teacher/quizzes`         | In review, open, needs retry and closed; Try again on the failed draft                                                                                               |
| T10 New quiz              | `/teacher/quizzes/new`     | **Live:** the class's topics and concepts. **Sample:** drafting and its result. Writing your own questions works on the page                                         |
| T11 Learning session      | `/teacher/sessions`        | **Live:** the class's topics and each topic's ready and processing file counts, with a warning when nothing is ready. **Sample:** start, running, confirm end, ended |

The open decisions stay visible as copy on the screens instead of being guessed:

- one approval for several tutor changes: each change is approved on its own;
- Q05, what a waiting student sees;
- Q12, who takes a quiz;
- the class-level threshold, where three is shown as an example;
- whether a teacher can run code or post in chat while observing;
- how session boards are kept (#10);
- balanced or strength-based grouping, where balanced is shown.

## Changes

- `src/features/teacher/samples.ts` and `src/features/student/samples.ts` hold
  every made-up value.
- New teacher screens:
  - `ReviewPages.tsx`: T02, T03 and T04;
  - `InsightsPage.tsx`: T07;
  - `QuizPages.tsx`: T09 and T10;
  - `SessionPages.tsx`: T06 and T11.
- New student and group screens:
  - `student/SampleScreens.tsx`: 03, 05 and My progress;
  - `group/GroupWorkspace.tsx`: 08;
  - `group/SharedSurfaces.tsx`: the board and editor, shared by 08 and T06.
- `WhiteboardPreview.tsx`:
  - The empty-board message for a session board.
  - The tutor intro no longer says live AI is "awaiting integration" when the
    board is connected to the live tutor. That was wrong in slice 1.
- `StudentHome.tsx` reads the progress card from the shared samples and links
  to My progress. `Session.tsx` links to the scratch board.
- `App.tsx` replaces the old previews and the "coming next" placeholders with
  these screens. The standalone previews and the #20 Yjs proof stay at their
  public routes.
- `src/styles/v1.css` adds the list-and-detail layout, concept-state cells, the
  shared board and editor, chat, and the suggestion card. Motion uses the
  design's `m-suggest` and `m-applied` classes, so reduced motion is respected.
- `docs/demo-pathway.md` lists where each screen lives and what is sample.

## Acceptance evidence

- `npx tsc --noEmit`: passed.
- `npx vitest run --testTimeout=30000`: **108 passed** (97 before, plus 11 new).
- `npm run build`: passed.
- `npx prettier --check` on the changed files: passed.
- **New tests** (`teacher/samples.test.tsx`, against a fake API):
  - **T02:**
    - approving reports "Sent to Tutor Agent" and the waiting count drops;
    - dismissing works;
    - no request other than a GET is sent.
  - **T03:** the correct answer is marked on all three questions. Editing a
    draft saves it as version 2.
  - **T04:** Approve is off until Mei is placed. A full group shows an error.
  - **T07:** the fractions and trend are shown; the class-level proposal can be
    approved.
  - **T09:** Try again turns the failed draft into Drafting.
  - **T10:** uses the class's topics and concepts. Drafting needs a topic and a
    concept, then shows the drafts.
  - **T11:**
    - a topic with nothing ready shows the warning;
    - with ready files the session can be started, ended after confirmation,
      and then points to Quizzes.
  - **T06:** the teacher takes and hands back whiteboard control while the
    editor stays free.
  - **08:**
    - a request is granted after the holder passes control on;
    - the student can then place a step;
    - the Python editor stays read-only.
  - **05:** approving one change puts it on the board. Editing the note turns
    Approve off until an updated suggestion is fetched.
  - **03:** the board starts empty.

**Not checked in a browser:** these screens sit behind sign-in. That needs the
frontend's Supabase settings and the seeded accounts.

## Contracts and shared files

- No backend or API change. The routes in `App.tsx` changed (described above).

## Review

Reviewer: <!-- a different contributor's GitHub handle -->

- [ ] A different contributor has reviewed the change.
- [ ] Relevant checks pass and review conversations are resolved.
- [x] Documentation matches the change; no credentials are included.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
