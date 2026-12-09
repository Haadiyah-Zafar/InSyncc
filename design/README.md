# InSync design, V1

The redesigned student and teacher screens, ready to build from. Snapshot taken 9 Dec 2026.

The live design is the InSync design canvas: <https://claude.ai/artifact/SC8RBJB1Zxr6X5GTFwyb71>. It is private to its owner until shared, so teammates need it shared with them before the links below open.

| What | Where |
|---|---|
| Clickable student prototype | [Play from student sign-in](https://claude.ai/artifact/SC8RBJB1Zxr6X5GTFwyb71#play-V1-SignIn) |
| Clickable teacher prototype | [Play from teacher sign-in](https://claude.ai/artifact/SC8RBJB1Zxr6X5GTFwyb71#play-T-SignIn) |
| Tokens to build with | [`tokens.css`](tokens.css): type, colour (provisional), shape, buttons, motion |
| Board sources | [`canvas/`](canvas/): every screen's source and `canvas.json`. Reference only: they need the canvas runtime to render, so open them on the canvas. |

## What is decided

| Area | Decision | Date |
|---|---|---|
| Type | Bricolage Grotesque condensed for display (26 px and up), Figtree for reading, JetBrains Mono for code and anything copied | 8 Dec 2026 |
| Cards | Soft-lift white cards, 24 px radius, on a warm ground | 8 Dec 2026 |
| Buttons | Soft: filled ink primary, outlined secondary, yellow for tutor, coral for shared work. 44 px minimum | 8 Dec 2026 |
| Edit control (shared board) | Corner chip on the board showing the holder, with Request / Cancel / Hand back | 8 Dec 2026 |
| Tutor suggestion card | Checklist: the learner picks which changes to approve. Kept until it is decided whether one approval may cover several changes | 8 Dec 2026 (provisional) |
| Motion | Calm everywhere; Soft spring only when a tutor suggestion arrives; reduced motion becomes short fades | 9 Dec 2026 |
| Colours | Roles fixed (ink, tutor, personal, shared, teacher, states); exact values provisional | Open |

Product rules the screens follow come from `planning/decisions/` (P0-03 access, P0-04 quiz lifecycle, P0-05 tutor and progress, P0-06 grouping and workspace, P0-07 service choices). The screens do not add rules of their own; where a rule is undecided the screen says so in its copy or the canvas notes.

## Screens

### Student (canvas page "Prototype V1")

| # | Screen | Covers | Code today |
|---|---|---|---|
| 00 | Sign in | Sign in, wrong password, expired session, sign up, confirm email, forgot and reset password, accept or decline a class invitation. No role picker: self sign-up makes a student (P0-03 A1, B3, E) | `features/auth/AuthPages.tsx` |
| 01 | Home | Continue personal session, upcoming group session, class, progress, history | `features/home/Home.tsx` |
| 02 | Session welcome | Start a personal session on the current topic | new |
| 03 | Scratch board | Empty personal board, tools | `features/whiteboard/` |
| 04 | Lesson board | Ask + circle to ask the tutor about part of the board | `features/whiteboard/` (#68) |
| 05 | Tutor suggestion | Suggestion in a separate review card; approve some or all changes, dismiss, out-of-date state. Nothing reaches the board before approval | `features/whiteboard/` (#68) |
| 06 | Check understanding | Check question, answer, feedback | `features/quiz-preview/` |
| 07 | Session history | Past sessions and what was approved | new |
| 08 | Shared group workspace | Shared board and Python editor, each with its own control holder; teacher-observing notice | `features/shared-editor/`, `features/whiteboard/` |
| — | Design system starter | Type, colour roles, spacing, cards, buttons, board objects, motion, accessibility rules | `styles.css`, `components/` |

### Teacher (canvas page "Teacher V1")

| # | Screen | Covers | Code today |
|---|---|---|---|
| T00 | Sign in | Teacher accounts are set up by the team; no sign-up (P0-03 A1) | `features/auth/AuthPages.tsx` |
| T01 | Dashboard | What is waiting (recommendations, quiz questions, group proposals), the urgent mid-quiz question, concept snapshot, next session, material gaps | new |
| T02 | Recommendations | Evidence with exact fractions, what happens on approval and who carries it out. Approve / Dismiss (P0-05) | new |
| T03 | Quiz question review | Question needed mid-quiz plus drafts. Approve / Edit (new version) / Reject. Correct answer visible to the teacher only (P0-04) | `features/quiz-preview/` (student side only today) |
| T04 | Group proposal | Balanced groups worked out from topic scores; no-data student placed by the teacher. Approve / Edit (P0-06) | `features/grouping-preview/` |
| T05 | Class | Enrolled, invited and declined students; invite by email (P0-03 B3) | new; backend in #23 |
| T06 | Observe a live group | Students see a notice; whiteboard and editor each with their own holder; teacher can take and hand back control (P0-06 H1) | new |
| T07 | Insights | Students × concepts with fractions, quiz average, trend, AI-written summary, class-level proposal | `features/progress-preview/` |
| T08 | Materials | Ready, processing and failed files with reasons; upload PDF, DOCX, Markdown or TXT up to 10 MB (P0-07 S5) | new |
| T09 | Quizzes | In review, open, failed draft, closed | new |
| T10 | New quiz | Topic, concepts, questions per attempt; Quiz Agent drafts or write your own; every-model-busy state | new |
| T11 | Learning session | Set up, start, running, confirm end, ended; ending makes a draft quiz (#24) | new |

## Still open (do not build a guess)

- Whether one learner approval may cover several tutor changes (the checklist card is provisional).
- Q05 mechanics: what a student waiting mid-quiz sees and how the teacher is alerted (T01 banner is a proposal).
- Q12: assigning a quiz to particular students or groups; how a student's own tutoring links to a class session.
- How many weak students trigger a class-level proposal (P0-05 row 7 has no approved number; T07 uses three as an example).
- Whether a teacher can run code or post in group chat while observing.
- Whether a session can start before its groups are approved, or without groups.
- How boards and code from a session are kept afterwards (#10).
- Edit-control time-out and request queue (H1 covers pass-on, release on disconnect and teacher take-over only).
- Choosing balanced or strength-based grouping (T04 shows balanced).
- Sign-in assumptions to confirm in #22: email confirmation, 8-character minimum, one-time reset links.
- Final colour values.

## Prototype limits

- The sample people, classes and numbers are synthetic and consistent across screens; they are not fixtures.
- Each screen keeps its own state, so an approval on one screen does not carry to the next.
- Board tools on the scratch and lesson boards, the tutor chat's Send, and the live group list's other groups are drawn but not wired.
- Not designed yet: class settings and creating a class, a page for one student, reopening a quiz attempt, celebration moments, the optional mascot.
