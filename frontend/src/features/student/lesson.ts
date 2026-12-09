import type { BoardObject } from "../whiteboard/model";
import type { LessonPreview } from "../whiteboard/WhiteboardPreview";
import type { Concept, Topic } from "../../lib/insync";

// Starter cards for the lesson board, built from the live topic and its concepts
// (#23). Code examples are short illustrations for the pilot syllabus topics.
const EXAMPLES: Record<string, string> = {
  variables: "score = 10\nscore = score + 5\nprint(score)  # 15",
  loops: "total = 0\nfor n in range(1, 5):\n    total += n\nprint(total)  # 10",
  "file handling":
    'with open("notes.txt") as f:\n    for line in f:\n        print(line.strip())',
  "introductory data structures":
    'phone = {"Ali": "0300-111"}\nprint(phone.get("Sara", "none"))',
  conditionals:
    'if mark >= 80:\n    grade = "A"\nelif mark >= 50:\n    grade = "C"\nelse:\n    grade = "Fail"',
  "functions and modularity":
    "def area(w, h):\n    return w * h\n\nprint(area(3, 4))  # 12",
  recursion:
    "def factorial(n):\n    if n == 0:\n        return 1\n    return n * factorial(n - 1)",
  "object-oriented basics":
    "class Account:\n    def __init__(self, owner):\n        self.owner = owner\n        self.balance = 0",
  "algorithms and efficiency":
    "def linear_search(items, target):\n    for i, item in enumerate(items):\n        if item == target:\n            return i\n    return -1",
  "sets and mappings":
    'visits = ["Ali", "Sara", "Ali"]\nprint(len(set(visits)))  # 2',
  "relational querying and design":
    "SELECT name\nFROM student\nWHERE year = 1;",
  "basic database concepts":
    "student(student_id PK, name, year)\nenrolment(student_id FK, course_code FK)",
};

function card(
  id: string,
  kind: BoardObject["kind"],
  content: string,
  x: number,
  y: number,
  width: number,
  height: number,
): BoardObject {
  return { id, kind, content, x, y, width, height, author: "lesson" };
}

export function buildLesson(topic: Topic, concepts: Concept[]): LessonPreview {
  const objects: BoardObject[] = [
    card(
      "lesson-topic",
      "text",
      `${topic.name}\n${topic.description ?? "Work through this topic, then circle anything unclear to ask your tutor."}`,
      40,
      40,
      440,
      150,
    ),
    ...concepts.map((concept, i) =>
      card(
        `concept-${concept.concept_id}`,
        "text",
        concept.name,
        540,
        40 + i * 120,
        320,
        96,
      ),
    ),
  ];
  const example = EXAMPLES[topic.name.toLowerCase()];
  if (example)
    objects.push(card("lesson-code", "code", example, 40, 240, 440, 190));
  return {
    title: topic.name,
    heading: topic.name,
    description: topic.description ?? "",
    objects,
    explanation: `Ask the tutor about ${topic.name} to get an explanation from your class materials.`,
  };
}
