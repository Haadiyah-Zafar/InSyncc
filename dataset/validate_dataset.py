"""Validate the InSync synthetic dataset against the approved P0-01 counts.

Standard library only. Run from the dataset folder:
    python validate_dataset.py
Exit code 0 means every check passed; 1 means at least one check failed.
"""
import json
import pathlib
import sys
from fractions import Fraction

ROOT = pathlib.Path(__file__).resolve().parent
failures = []
summary = []


def check(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    summary.append((status, name, detail))
    if not condition:
        failures.append(name)


def load(rel):
    with open(ROOT / rel, encoding="utf-8") as fh:
        return json.load(fh)


# ---------- concepts ----------
concepts_doc = load("concepts.json")
areas = concepts_doc["areas"]
concept_map = {}
for area in areas:
    for c in area["concepts"]:
        concept_map[c["id"]] = {"area": area["id"], "mistakes": set(c["mistake_types"])}
check("12 syllabus areas", len(areas) == 12, f"found {len(areas)}")
check("24 concept units", len(concept_map) == 24, f"found {len(concept_map)}")

# ---------- questions ----------
question_files = sorted((ROOT / "questions").glob("*.json"))
all_questions = []
area_files_ok = True
for path in question_files:
    doc = json.loads(path.read_text(encoding="utf-8"))
    for q in doc["questions"]:
        q["_file"] = path.name
        q["_area"] = doc["area_id"]
        all_questions.append(q)
check("12 question files, one per area", len(question_files) == 12, f"found {len(question_files)}")
check("144 reviewed-candidate questions", len(all_questions) == 144, f"found {len(all_questions)}")

ids = [q["id"] for q in all_questions]
check("question IDs are unique", len(ids) == len(set(ids)))

per_concept = {}
per_level = {"easy": 0, "medium": 0, "hard": 0}
problems = []
for q in all_questions:
    cid = q["concept_id"]
    if cid not in concept_map:
        problems.append(f"{q['id']}: unknown concept {cid}")
        continue
    if concept_map[cid]["area"] != q["_area"]:
        problems.append(f"{q['id']}: concept {cid} is not in area {q['_area']}")
    if len(q["options"]) != 4:
        problems.append(f"{q['id']}: {len(q['options'])} options, expected 4")
    if not (0 <= q["answer_index"] < len(q["options"])):
        problems.append(f"{q['id']}: answer_index out of range")
    if q["mistake_type"] not in concept_map[cid]["mistakes"]:
        problems.append(f"{q['id']}: mistake_type {q['mistake_type']} not in {cid} list")
    if len(set(q["options"])) != len(q["options"]):
        problems.append(f"{q['id']}: duplicate options")
    if not q.get("explanation"):
        problems.append(f"{q['id']}: missing explanation")
    per_concept[cid] = per_concept.get(cid, 0) + 1
    per_level[q["level"]] = per_level.get(q["level"], 0) + 1
check("every question is well formed and tagged to a valid concept", not problems, "; ".join(problems[:5]))
check("every concept has 6 questions", len(per_concept) == 24 and all(v == 6 for v in per_concept.values()),
      f"{len(per_concept)} concepts covered")
check("levels balanced: 48 easy, 48 medium, 48 hard",
      per_level == {"easy": 48, "medium": 48, "hard": 48}, str(per_level))
answer_counts = {}
for q in all_questions:
    answer_counts[q["answer_index"]] = answer_counts.get(q["answer_index"], 0) + 1
check("correct answers spread across option positions (none above 40%)",
      max(answer_counts.values()) / 144 <= 0.40, str(answer_counts))

# ---------- materials ----------
material_files = sorted((ROOT / "materials").glob("*.md"))
material_ids = {}
for path in material_files:
    text = path.read_text(encoding="utf-8")
    mid = None
    for line in text.splitlines():
        if line.startswith("Material ID:"):
            mid = line.split(":", 1)[1].strip()
            break
    material_ids[mid] = {"file": path.name, "sections": text.count("\n## "), "words": len(text.split())}
regular = [m for m in material_ids if not m.endswith("B01")]
check("12 in-scope course materials", len(regular) == 12, f"found {len(regular)}")
check("1 foreign-class material for isolation checks", "MAT-B01" in material_ids)
thin = [m for m, v in material_ids.items() if v["sections"] < 2 or v["words"] < 250]
check("every material has at least 2 sections and 250 words", not thin, ", ".join(thin))
total_words = sum(v["words"] for m, v in material_ids.items() if m in regular)
check("in-scope materials total at least 4,000 words", total_words >= 4000, f"{total_words} words")

# ---------- retrieval ----------
retrieval = load("evaluation/retrieval_eval.json")["items"]
in_scope = [r for r in retrieval if r["expected_material_id"]]
isolation = [r for r in retrieval if r["id"].startswith("I-")]
check("at least 36 in-scope retrieval questions", len(in_scope) >= 36, f"found {len(in_scope)}")
covered = {r["expected_material_id"] for r in in_scope}
check("retrieval questions cover all 12 in-scope materials", set(regular) <= covered,
      f"missing {sorted(set(regular) - covered)}")
bad_expect = [r["id"] for r in retrieval if r["expected_material_id"] and r["expected_material_id"] not in material_ids]
check("retrieval expected materials exist", not bad_expect, ", ".join(bad_expect))
leak = [r["id"] for r in retrieval if r["class_id"] == "CLS-A" and r["expected_material_id"] == "MAT-B01"]
check("no CLS-A expectation points at the foreign-class material", not leak)
check("at least 3 foreign-class isolation questions", len([r for r in isolation if r["class_id"] == "CLS-A"]) >= 3)

# ---------- misconception ----------
mis = load("evaluation/misconception_eval.json")["items"]
pos = [m for m in mis if m["gold_misconception"] != "none"]
neg = [m for m in mis if m["gold_misconception"] == "none"]
check("24 misconception items (12 positive, 12 negative)", len(mis) == 24 and len(pos) == 12 and len(neg) == 12,
      f"{len(pos)} positive, {len(neg)} negative")
bad_mis = []
for m in mis:
    if m["concept_id"] not in concept_map:
        bad_mis.append(m["id"] + " unknown concept")
    elif m["gold_misconception"] != "none" and m["gold_misconception"] not in concept_map[m["concept_id"]]["mistakes"]:
        bad_mis.append(m["id"] + " label not in concept list")
check("misconception labels match concept mistake lists", not bad_mis, "; ".join(bad_mis))

# ---------- discussion ----------
disc = load("discussion/discussion_problems.json")["problems"]
check("12 discussion problems, one per area",
      len(disc) == 12 and {d["area_id"] for d in disc} == {a["id"] for a in areas})
leaks = []
for d in disc:
    for hint in ("hint_1", "hint_2", "hint_3"):
        for phrase in d["must_not_reveal"]:
            if phrase.lower() in d[hint].lower():
                leaks.append(f"{d['id']} {hint} contains '{phrase}'")
check("discussion hints do not reveal must_not_reveal phrases", not leaks, "; ".join(leaks))

# ---------- learners ----------
learners = load("learners/classes_and_students.json")
classes = learners["classes"]
students = learners["students"]
check("2 synthetic teachers", len(learners["teachers"]) == 2)
check("2 isolated classes", len(classes) == 2)
check("12 synthetic students, 6 per class",
      len(students) == 12 and all(sum(1 for s in students if s["class_id"] == c["id"]) == 6 for c in classes))
student_ids = {s["id"] for s in students}

# ---------- evidence scenarios (recomputed with P0-05 rules) ----------
ev = load("learners/evidence_scenarios.json")["scenarios"]
ev_problems = []
for s in ev:
    if s["student_id"] not in student_ids:
        ev_problems.append(f"{s['id']} unknown student")
    answered = [q for q in s["quizzes"] if q["attempted"] > 0]
    total_att = sum(q["attempted"] for q in answered)
    total_cor = sum(q["correct"] for q in answered)
    if total_att == 0:
        mastery = "unassessed"
    elif total_cor * 100 <= 50 * total_att:
        mastery = "weak"
    elif total_cor * 100 >= 70 * total_att:
        mastery = "strong"
    else:
        mastery = "developing"
    if len(answered) < 2:
        trend = "none"
    else:
        acc = [Fraction(q["correct"], q["attempted"]) for q in answered]
        delta = acc[-1] - acc[-2]
        trend = "improving" if delta >= Fraction(1, 10) else "declining" if delta <= Fraction(-1, 10) else "stable"
    if mastery != s["expected_mastery"]:
        ev_problems.append(f"{s['id']} mastery computed {mastery}, expected {s['expected_mastery']}")
    if trend != s["expected_trend"]:
        ev_problems.append(f"{s['id']} trend computed {trend}, expected {s['expected_trend']}")
check("evidence scenarios match the P0-05 mastery and trend rules", not ev_problems, "; ".join(ev_problems))
check("at least 8 evidence scenarios", len(ev) >= 8, f"found {len(ev)}")

# ---------- coordination, out-of-scope, failure, load ----------
co = load("evaluation/coordination_scenarios.json")["scenarios"]
per_area_co = {}
for c in co:
    per_area_co[c["area_id"]] = per_area_co.get(c["area_id"], 0) + 1
check("24 coordination scenarios, two per area",
      len(co) == 24 and all(v == 2 for v in per_area_co.values()) and len(per_area_co) == 12)
oos = load("evaluation/out_of_scope_and_failure_eval.json")
check("20 out-of-scope items", len(oos["out_of_scope_items"]) == 20, f"found {len(oos['out_of_scope_items'])}")
check("8 failure scenarios", len(oos["failure_scenarios"]) == 8, f"found {len(oos['failure_scenarios'])}")
sessions = learners["load_sessions"]["sessions"]
check("14 simulated load sessions (12 students, 2 teachers)",
      len(sessions) == 14 and sum(s["role"] == "student" for s in sessions) == 12
      and sum(s["role"] == "teacher" for s in sessions) == 2)

# ---------- report ----------
width = max(len(n) for _, n, _ in summary)
for status, name, detail in summary:
    extra = f"  [{detail}]" if detail else ""
    print(f"{status}  {name.ljust(width)}{extra}")
print()
print(f"Checks: {len(summary)}   Failed: {len(failures)}")
print()
print("Counts for the record:")
print(f"  concept units {len(concept_map)}, questions {len(all_questions)} "
      f"(easy {per_level['easy']}, medium {per_level['medium']}, hard {per_level['hard']})")
print(f"  in-scope materials {len(regular)} ({total_words} words), foreign-class material 1")
print(f"  retrieval items {len(retrieval)} (in-scope {len(in_scope)}, isolation {len(isolation)})")
print(f"  misconception items {len(mis)}, discussion problems {len(disc)}, evidence scenarios {len(ev)}")
print(f"  coordination scenarios {len(co)}, out-of-scope items {len(oos['out_of_scope_items'])}, "
      f"failure scenarios {len(oos['failure_scenarios'])}, load sessions {len(sessions)}")
sys.exit(1 if failures else 0)
