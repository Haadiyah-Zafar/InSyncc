# Relational querying and design

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.
> The SQL examples are for reading and discussion only; InSync has no SQL
> execution interface.

**Topic:** Relational querying and design. **Concept units:** simple queries and
joins; introductory normalisation.

This topic builds on "Basic database concepts" and uses its tables:

`student(student_id, name, year)` · `course(course_code, title, teacher)` ·
`enrolment(student_id, course_code)`

## 1. Simple queries and joins

SQL (Structured Query Language) is the standard language for asking a relational
database questions.

### Choosing columns and rows

```sql
SELECT name, year
FROM student
WHERE year = 1;
```

- `SELECT` lists the columns to show.
- `FROM` names the table.
- `WHERE` keeps only the rows that match the condition.

Result: Ali (1) and Omar (1).

Conditions can be combined with `AND` and `OR`, and results sorted with
`ORDER BY`:

```sql
SELECT name
FROM student
WHERE year = 1 OR year = 2
ORDER BY name;
```

### Counting

```sql
SELECT COUNT(*)
FROM enrolment
WHERE course_code = 'CS101';
```

`COUNT(*)` counts matching rows. Other summary functions include `SUM`, `AVG`,
`MIN` and `MAX`.

### Joins

A join combines rows from two tables where key values match. "Which students
take CS101?":

```sql
SELECT student.name
FROM student
JOIN enrolment ON enrolment.student_id = student.student_id
WHERE enrolment.course_code = 'CS101';
```

The `ON` clause says how rows pair up: a student row matches the enrolment rows
with the same `student_id`. Students with no matching enrolment are left out of
this kind of join (an _inner_ join).

Joining three tables answers "which course titles does Sara take?":

```sql
SELECT course.title
FROM student
JOIN enrolment ON enrolment.student_id = student.student_id
JOIN course ON course.course_code = enrolment.course_code
WHERE student.name = 'Sara';
```

Result: Programming Basics and Data Organisation.

### A common mistake

Combining two tables without a matching condition, for example
`SELECT * FROM student, enrolment;`, pairs every row of one table with every row
of the other. With 3 students and 3 enrolments that gives 9 rows, most of them
meaningless. Always say how the rows match.

## 2. Introductory normalisation

Normalisation is a way of designing tables so that each fact is stored **once**.
This prevents _anomalies_: situations where the data becomes inconsistent.

Consider one wide table:

| student_id | name | course_code | course_title       | teacher |
| ---------- | ---- | ----------- | ------------------ | ------- |
| S1         | Ali  | CS101       | Programming Basics | Ms Khan |
| S2         | Sara | CS101       | Programming Basics | Ms Khan |
| S2         | Sara | DB110       | Data Organisation  | Mr Raza |

Problems:

- **Update anomaly:** if Ms Khan's course is renamed, every CS101 row must be
  changed; missing one leaves two different titles.
- **Insertion anomaly:** a new course cannot be recorded until a student enrols.
- **Deletion anomaly:** if Ali leaves and his row is deleted, and he was the only
  student on a course, the course details disappear with him.

### Splitting the table

The fix is to give each kind of fact its own table, linked by keys:

- facts about a student (name) → `student`, keyed by `student_id`;
- facts about a course (title, teacher) → `course`, keyed by `course_code`;
- who takes what → `enrolment`, keyed by both columns together.

### First steps of the normal forms

- **First normal form (1NF):** each cell holds a single value, not a list.
  A cell such as `"CS101, DB110"` breaks 1NF; use one row per enrolment.
- **Second normal form (2NF):** with a key made of several columns, every other
  column depends on the **whole** key. In
  `enrolment(student_id, course_code, course_title)`, the title depends only on
  `course_code`, so it belongs in `course`.
- **Third normal form (3NF):** non-key columns depend only on the key, not on
  each other. If `course` also stored `teacher_room`, which depends on the
  teacher rather than the course, it should move to a `teacher` table.

## Summary

- `SELECT ... FROM ... WHERE` chooses columns and rows; `ORDER BY` sorts;
  `COUNT` and friends summarise.
- A join matches rows across tables using key columns in the `ON` clause.
- Storing each fact once (normalisation) avoids update, insertion and deletion
  anomalies.
- 1NF: single values per cell; 2NF: depend on the whole key; 3NF: depend only on
  the key.
