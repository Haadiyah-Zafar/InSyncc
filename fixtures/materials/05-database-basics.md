# Basic database concepts

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.
> No SQL execution is part of this topic; the examples are for reading and
> discussion.

**Topic:** Basic database concepts. **Concept units:** tables, rows and keys;
relationships and simple query concepts.

A database stores data so that many people and programs can find, share and
update it reliably. A _relational_ database keeps data in tables.

## 1. Tables, rows and keys

A **table** describes one kind of thing, such as students or courses. Each
**row** (also called a record) is one of those things. Each **column** (also
called a field or attribute) is one property they all have.

`student` table:

| student_id | name | year |
| ---------- | ---- | ---- |
| S1         | Ali  | 1    |
| S2         | Sara | 2    |
| S3         | Omar | 1    |

Every value in a column has the same type: `year` holds whole numbers, `name`
holds text.

### Primary keys

A **primary key** is a column (or set of columns) whose value identifies exactly
one row. Here it is `student_id`. A primary key must be:

- **unique**: no two rows share it;
- **always present**: it cannot be empty.

Names are poor keys, because two students can share a name. Using an ID avoids
that problem.

### Why not one big table?

Suppose course details were repeated on every enrolment line:

| student_name | course_code | course_title       | teacher |
| ------------ | ----------- | ------------------ | ------- |
| Ali          | CS101       | Programming Basics | Ms Khan |
| Sara         | CS101       | Programming Basics | Ms Khan |

If the course title changes, every matching line must be updated. Missing one
leaves the data inconsistent. Splitting data into separate tables, each storing
a fact once, avoids this.

## 2. Relationships and simple query concepts

### Foreign keys

A **foreign key** is a column that refers to the primary key of another table.
It links rows across tables.

`course` table:

| course_code | title              | teacher |
| ----------- | ------------------ | ------- |
| CS101       | Programming Basics | Ms Khan |
| DB110       | Data Organisation  | Mr Raza |

`enrolment` table:

| student_id | course_code |
| ---------- | ----------- |
| S1         | CS101       |
| S2         | CS101       |
| S2         | DB110       |

`enrolment.student_id` refers to `student.student_id`, and
`enrolment.course_code` refers to `course.course_code`. The database can refuse
an enrolment for a student or course that does not exist.

### Kinds of relationship

- **One-to-many:** one teacher teaches many courses, but each course here has
  one teacher.
- **Many-to-many:** a student takes many courses, and a course has many
  students. This needs a linking table, like `enrolment` above.
- **One-to-one:** one student has one locker record. Less common.

You can sketch relationships as boxes for tables and lines between them, marking
the "many" end of each line.

### Asking questions of the data

A query asks the database for the rows that match a condition. In words:

- "Which students are in year 1?" → look in `student` for rows where
  `year = 1`: Ali and Omar.
- "Which courses does Sara take?" → find Sara's `student_id` (S2), find her
  rows in `enrolment` (CS101, DB110), then look up their titles in `course`.

The second question combines information from several tables by matching key
values. Relational databases do this with a _join_. The topic "Relational
querying and design" continues from here.

## Summary

- A table holds one kind of thing: rows are records, columns are properties.
- A primary key is unique and always present; IDs make better keys than names.
- A foreign key refers to another table's primary key and links the tables.
- Many-to-many relationships need a linking table.
- Storing each fact once avoids inconsistent copies.
