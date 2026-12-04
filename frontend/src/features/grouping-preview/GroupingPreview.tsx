import { useState } from "react";
import { Button } from "../../components/Button";
import { propose, toNumber, topicState, type Strategy } from "./model";
import { SAMPLE_CLASSES } from "./samples";
import "./grouping-preview.css";

const SIZES = [2, 3, 4, 5];
const STRATEGY_TEXT: Record<Strategy, string> = {
  balanced:
    "Balanced: strongest students are spread out so every group has a similar average.",
  strength_based:
    "Strength-based: each student joins the group where they help most, pairing someone strong in a topic with someone weak in it.",
};

const decimal = (value: number, places = 2) => value.toFixed(places);

export function GroupingPreview() {
  const [classId, setClassId] = useState(SAMPLE_CLASSES[0].id);
  const sample =
    SAMPLE_CLASSES.find((c) => c.id === classId) ?? SAMPLE_CLASSES[0];
  const [size, setSize] = useState(sample.defaultSize);
  const [strategy, setStrategy] = useState<Strategy>("balanced");
  const proposal = propose(sample.learners, size, strategy);

  return (
    <div className="grouping-page">
      <header className="grouping-heading">
        <div>
          <p className="eyebrow">For teachers</p>
          <h1>Groups that work well together.</h1>
          <p>
            Pick a class, a group size and a strategy. The Teacher Assistant
            Agent proposes groups for the teacher to approve.
          </p>
        </div>
        <span className="grouping-tag">Interactive preview</span>
      </header>
      <p className="grouping-notice">
        Sample students and scores · No live agent · Nothing is saved, and no
        group is approved or activated in this preview.
      </p>

      <section className="grouping-controls" aria-label="Grouping options">
        <div className="grouping-field">
          <label htmlFor="grouping-class">Sample class</label>
          <select
            id="grouping-class"
            value={classId}
            onChange={(event) => {
              const next = SAMPLE_CLASSES.find(
                (c) => c.id === event.target.value,
              );
              setClassId(event.target.value);
              if (next) setSize(next.defaultSize);
            }}
          >
            {SAMPLE_CLASSES.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </select>
        </div>
        <div className="grouping-field">
          <label htmlFor="grouping-size">Maximum group size</label>
          <select
            id="grouping-size"
            value={size}
            onChange={(event) => setSize(Number(event.target.value))}
          >
            {SIZES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
        <div className="strategy-switch" role="group" aria-label="Strategy">
          <span>Strategy</span>
          <div>
            <Button
              aria-pressed={strategy === "balanced"}
              onClick={() => setStrategy("balanced")}
            >
              Balanced
            </Button>
            <Button
              aria-pressed={strategy === "strength_based"}
              onClick={() => setStrategy("strength_based")}
            >
              Strength-based
            </Button>
          </div>
        </div>
      </section>
      <p className="grouping-explain">{STRATEGY_TEXT[strategy]}</p>
      <p className="grouping-explain">{sample.note}</p>

      <dl className="grouping-summary" aria-label="Proposal summary">
        <div>
          <dt>Groups</dt>
          <dd>
            {proposal.groups.length} (sizes{" "}
            {proposal.groups.map((g) => g.members.length).join(", ")})
          </dd>
        </div>
        <div>
          <dt>Balance B (smaller is more even)</dt>
          <dd>
            {proposal.balance ? decimal(toNumber(proposal.balance), 3) : "—"}
          </dd>
        </div>
        <div>
          <dt>Total complementarity</dt>
          <dd>{proposal.totalComplementarity}</dd>
        </div>
      </dl>

      <div className="group-grid">
        {proposal.groups.map((group) => (
          <article
            key={group.number}
            className="group-card"
            aria-labelledby={`group-${group.number}`}
          >
            <h2 id={`group-${group.number}`}>Group {group.number}</h2>
            {group.members.length === 1 && (
              <p className="group-flag">Group of one: needs teacher review.</p>
            )}
            <ul>
              {group.members.map((member) => (
                <li key={member.studentId}>
                  <span className="member-name">{member.name}</span>
                  <span className="member-score">
                    {decimal(toNumber(member.score))}
                  </span>
                  <span className="member-topics">
                    {member.strong.map((t) => (
                      <span key={`s-${t}`} className="topic-chip strong">
                        Strong: {t}
                      </span>
                    ))}
                    {member.weak.map((t) => (
                      <span key={`w-${t}`} className="topic-chip weak">
                        Weak: {t}
                      </span>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
            <p className="group-footer">
              Average {decimal(toNumber(group.mean))} · Complementarity{" "}
              {group.complementarity}
            </p>
          </article>
        ))}
      </div>

      {proposal.noData.length > 0 && (
        <section className="no-data" aria-label="Needs teacher placement">
          <h2>Needs teacher placement</h2>
          <p>
            {proposal.noData.map((l) => l.name).join(", ")}: no quiz answers
            yet, so the agent does not guess a group. The teacher places them.
          </p>
        </section>
      )}

      <p className="grouping-status">
        Status: <strong>Proposed</strong>. In InSync the teacher approves or
        edits these groups before any student sees them.
      </p>

      <details className="class-data">
        <summary>See the class scores used</summary>
        <table>
          <thead>
            <tr>
              <th scope="col">Student</th>
              {sample.topics.map((t) => (
                <th scope="col" key={t}>
                  {t}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sample.learners.map((learner) => (
              <tr key={learner.studentId}>
                <th scope="row">{learner.name}</th>
                {sample.topics.map((topic) => {
                  const result = learner.topics.find((t) => t.topic === topic);
                  if (!result)
                    return (
                      <td key={topic} className="unassessed">
                        No answers
                      </td>
                    );
                  return (
                    <td key={topic} className={topicState(result)}>
                      {result.correct}/{result.attempted}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="grouping-explain">
          Strong is 0.70 or above, weak is 0.50 or below; topics in between or
          with no answers count as neither.
        </p>
      </details>
    </div>
  );
}
