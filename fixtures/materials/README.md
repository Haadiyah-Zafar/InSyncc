# Synthetic pilot materials

Teaching materials for development, tests and the demo. **They are synthetic:**
written for InSync, not taken from a real course, and nothing produced from them
counts as a learning result.

They follow the approved first-demo syllabus and fixture plan (P0-01 D2,
approved 10 Oct 2026; `planning/decisions/P0-01-pilot-scope.md` §4):

- **Twelve source materials**, one for each syllabus area. Each covers that
  area's two approved concept units and stays within them.
- **One material from another class** (`other-class/`), for retrieval-isolation
  checks. It covers Loops on purpose, so a search for loop questions would find
  it if class filtering were missing. It contains the marker
  `KESTREL-ISOLATION-7Q4`; seeing that marker in another class's retrieval
  result or tutor answer means isolation failed.

`manifest.json` lists every file with its class, topic and concept units, so
tests and seed scripts don't hard-code them.

| File                               | Topic                          | Concept units                                                  |
| ---------------------------------- | ------------------------------ | -------------------------------------------------------------- |
| `01-variables.md`                  | Variables                      | Assignment and value updates; basic types and operators        |
| `02-loops.md`                      | Loops                          | Iteration and state updates; termination and bounds            |
| `03-file-handling.md`              | File handling                  | Reading and writing; modes and resource handling               |
| `04-data-structures.md`            | Introductory data structures   | Lists and sequences; dictionaries and key-value lookup         |
| `05-database-basics.md`            | Basic database concepts        | Tables, rows and keys; relationships and simple query concepts |
| `06-conditionals.md`               | Conditionals                   | Boolean logic; branch selection                                |
| `07-functions.md`                  | Functions and modularity       | Parameters and return values; decomposition                    |
| `08-recursion.md`                  | Recursion                      | Base case; recursive step                                      |
| `09-object-oriented-basics.md`     | Object-oriented basics         | Classes and objects; methods and state                         |
| `10-algorithms-efficiency.md`      | Algorithms and efficiency      | Search and sort examples; basic complexity                     |
| `11-sets-and-mappings.md`          | Sets and mappings              | Membership and uniqueness; key-value operations                |
| `12-relational-querying.md`        | Relational querying and design | Simple queries and joins; introductory normalisation           |
| `other-class/loops-other-class.md` | Loops (another class)          | Iteration and state updates; termination and bounds            |

## Rules for these files

- **Format.** Markdown, which is one of the approved upload formats (P0-07 S5:
  PDF, DOCX, Markdown, TXT; 10 MB at most). Each file is well under that limit.
- **Code.** Examples are Python, the only editable language in the pilot. The
  SQL in the two database topics is for reading only; InSync has no SQL runtime.
  File-handling examples use made-up files only.
- **Content.** No answer keys or hidden solutions, and no personal data. Names
  in examples are invented.
- **Review.** A teammate should check the teaching content for correctness
  before the materials are used in the evaluation (P0-01 §6, quality rubric).
- **Changes.** If a file changes after it is embedded (#28), the stored chunks
  and embeddings for it must be rebuilt.

## Who uses them

- **#27 material upload:** realistic files for upload tests.
- **#28 extraction, chunking and embeddings:** each file is long enough to give
  several chunks.
- **#29 retrieval:** class and topic filtering, plus the isolation marker.
- **#30 Tutor Agent:** grounded explanations that cite these sources.
- **#57 evaluation:** the twelve areas of the paired scenarios.
