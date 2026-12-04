# Whiteboard session and tutor panel

Related to #69, #32, #71 and parent #68. Implemented on branch
`feat/69-session-whiteboard-panel`. This is a frontend delivery slice. Live Tutor
integration and durable session acceptance remain open.

## Open and test

From the repository root, `InSyncc`, run the following commands. Use `npm ci` first
if the dependencies are not already installed.

```powershell
npm run dev:frontend
```

Open <http://127.0.0.1:5173/whiteboard>. The top navigation on the home page also
contains a Learning whiteboard link. This screen uses authored examples and needs
no backend or API key.

1. Check the initial navigation, blank board and closed tutor. Click Start session.
   The focused board opens with no lesson objects and the tutor stays closed.
2. Select The tree rule. Inspect the notes and editable tree nodes. Use the other
   milestones or Previous/Next topic to navigate all three sample topics.
3. Add a note or code card. Select its header to move it, or focus its header and
   use arrow keys. Edit its content in the form below the board. Delete, Undo and
   Redo should preserve the expected object history.
4. Activate Pen and draw. A stroke appears and can be undone, selected in the
   object list and deleted. Drawing never submits a tutor request.
5. Activate Ask + circle. Draw a closed loop around the center of node 30 and
   release. The tutor opens with a prepared explanation and proposed board card.
   The board changes only after Approve addition. Dismiss leaves it unchanged.
6. For keyboard selection, use the checkboxes below the board, open the tutor and
   press Ask about selection. Drawings receive explicit unsupported-input feedback.
7. Type a question and close/reopen the tutor. The draft remains. Escape closes
   the panel and returns focus to its launcher. Sending without a selection records
   the question and explains that live replies await integration.
8. Change the board with a pending proposal. That proposal becomes stale and
   cannot be approved. Repeating approval cannot insert a second card.
9. Zoom out/in, then select or circle objects. Coordinates should match the zoomed
   view. Scroll the board to reach content outside the viewport.
10. Switch topics, return, exit and resume. Each topic retains its board, history,
    selected objects, conversation and question draft while this route is mounted.
    Scratch board returns to the board available before selecting a topic.
11. Reload. The authored lesson and empty session start over. Leaving this route
    also discards its in-memory work, as the visible notice states.

## Code changes

- `WhiteboardSession.tsx` implements the four screen states, the sample lesson,
  topic navigation, exit/resume and tutor launcher. The second and third topics
  extend the illustrative tree lesson with authored examples for navigation testing.
- `WhiteboardPreview.tsx` reuses the existing reducer, object editor, pointer
  selection and approval controls. It adds session composition, preserved panel
  state, freehand strokes, zoom, structured lesson explanations and unique IDs.
- `model.ts` adds stroke point data and an authored lesson source marker. These
  remain local view types, rather than API or database contracts.
- `session.css` adds the neutral canvas, focused navigation, tool rail, floating
  panel and responsive layout using the existing React/CSS stack and Button.
- `App.tsx` registers `/whiteboard` and its page title. The original
  `/whiteboard-preview` route retains its existing entry point.
- Component and browser tests cover navigation, retained work, approval and pen
  behavior. Existing preview tests continue to exercise its original behavior.

Topic content is authored sample material. Selecting a topic reveals its sample
board without generating AI content. Tutor additions still require learner approval.
The topic count measures opened screens and does not indicate mastery.

## Validation

```powershell
npm run typecheck:frontend
npm run test:frontend
npm run build:frontend
npm run test:frontend:e2e
```

The browser command starts the frontend and backend through the existing Playwright
configuration. Install its Chromium browser first if needed using
`npm exec --workspace @insync/frontend -- playwright install chromium`. Backend
dependencies and the pinned toolchain are described in the project README.

On 4 December 2026, TypeScript and production build passed, and all 27 component
and model tests passed. The two new Playwright session tests also passed against
the intercepted production bundle. A separate Chromium walkthrough of that bundle
verified circle selection, approval, undo/redo, pen isolation, zoom, topic
preservation, exit/resume, unique IDs and the narrow tutor panel with no page errors.
The bundle was served through Playwright request interception because the sandbox
denied Chromium access to localhost. This checks actual rendered UI and mouse
events, but provides no backend or live-provider acceptance evidence. The normal
full browser suite remains to be run against the development services.

Dependency installation encountered unavailable networking and a Windows workspace
symlink restriction. For this session, the locked packages were recovered from
the existing npm cache with integrity checks, and local command shims restored.
The dependency manifest and lockfile were kept intact.

## Remaining work

- Real authorized session creation, course/topic loading and history APIs in #24,
  #25, #30 and #32. Exit currently leaves focused view while retaining local work.
- Tutor/LangGraph, provider fallback and course retrieval in #17, #18, #29 and #30.
  Replies are explicitly prepared fixtures. General questions receive an honest
  integration notice, rather than a generated answer.
- Production selection/revision/action payloads, durable board storage and recovery,
  ownership checks and pending action restoration under the approved contracts.
- Grounded starter activities in #70, live circle-to-ask in #71 and integrated
  learning-loop verification in #72, including check-answer evaluation and evidence.
- Image and handwriting interpretation, runtime code execution and group editing.
  The current pen stores strokes, and code cards display text.
- Original Figma pencil mascot, exact icon assets and final visual matching. Asset
  downloads failed because Figma could not be resolved from this sandbox. The
  launcher currently uses the text Ask tutor. The design also includes hand/pan
  and eraser tools. This slice uses native scrollbars and object deletion instead.
- Fresh-main integration and human review. Git fetch failed in this session. The
  three modified existing source files were checked against live GitHub main and
  their baseline blob hashes matched. The local branch still starts from its
  existing older main commit.

The Figma reference is the four frames linked from design-handoff PR #81. That PR
remains a draft. This implementation does not close #69 or the parent module.

## Review handoff

After reviewing the diff and running the checks, stage and publish the scoped work.
The user retains commit, push, PR and merge steps under the repository workflow.

```powershell
git add frontend/src/app/App.tsx frontend/src/features/whiteboard frontend/e2e/session.spec.ts docs/issue-69-session-whiteboard.md
git commit -m "feat: add whiteboard session screens and tutor panel"
git push -u origin feat/69-session-whiteboard-panel
```

Use the PR title `feat: add whiteboard session screens and tutor panel`. Reference
#69, #32, #71 and #68 with `Related to`, and include the validation and remaining
integration work above. Review and integrate with latest main before merge.
