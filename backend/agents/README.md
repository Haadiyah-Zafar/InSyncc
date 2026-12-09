# Agent modules

Tutor Agent, Quiz Agent, Progress Agent, Teacher Assistant Agent, and Discussion
Agent belong within this backend, coordinated through LangGraph. Read the assigned
issue and approved decisions before adding code.

- `heuristics/`: pure calculations (difficulty, progress, recommendations,
  grouping), tested against the approved worked examples.
- `core/` (issue #17): the shared infrastructure. **It does not implement any of
  the five agents**; feature issues register them.

## `core/` in short

| Module          | Purpose                                                                                                                                                                                                              |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `state.py`      | `InSyncState`: one per workflow run (P0-02 Q01). Agents write only `outputs[<own name>]` and evidence tagged with their own name. Evidence is append-only; a repeat from the same source and key is ignored.         |
| `base.py`       | `BaseAgent`: implement `run(state)` returning an `AgentResult`. `node()` validates the output model, tags evidence, enforces ownership and turns failures into `AgentFailed` with a safe code.                       |
| `router.py`     | `EventRouter`: `add_workflow(name, graph)`, then `route(event_type, workflow=..., producers=...)`. `dispatch(Event)` refuses unknown events and other producers, and deduplicates on the idempotency key (P0-09 C2). |
| `review.py`     | `review_node(...)` pauses a run for the class teacher or the learner; `ReviewService.decide(...)` checks who decides and which decision, records it once, and resumes the run.                                       |
| `checkpoint.py` | LangGraph's Postgres saver on the private `insync_graph` schema, with strict deserialization. A checkpoint is saved after every step (Q01 C1).                                                                       |
| `jobs.py`       | The `job` table: one row per run. Claims, leases, outcomes, cancel and retry, all compare-and-set; the attempt count fences a claim (#19).                                                                           |
| `worker.py`     | The background worker (#19): resumes decided reviews, claims due jobs with `SKIP LOCKED`, recovers jobs whose lease expired. `workflow_runtime` builds it for the app.                                               |

Register application workflows in `workflows.py`; requests `submit` events and
the worker runs them. Build graphs with `context.workflow_graph()`. Nodes run synchronously in a
worker thread; use `BaseAgent.call_async` for the async model gateway (#18).
Keep state values plain JSON. Clients never call agents directly: application
code dispatches events.
