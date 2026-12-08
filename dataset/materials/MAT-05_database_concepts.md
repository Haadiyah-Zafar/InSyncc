# Material MAT-05: Basic database concepts

Material ID: MAT-05
Area: A05 (Basic database concepts)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Tables, rows and keys

A database table stores records. Each row is one record, such as one student. Each column is one attribute of that record, such as the student's name.

A primary key is a column, or set of columns, whose value is unique for every row. A student_id is a common primary key. Names and ages can repeat, so they are poor keys.

Every row needs a stable identity so it can be found and referred to. Other tables can then point to a row by its key.

Storing several values in one cell, such as a comma-separated list of phone numbers, makes the data hard to search, check and update. Put each value in its own row in a separate table.

## Relationships and simple query concepts

A relationship links rows in two tables. In a one-to-many relationship, one teacher row can match many class rows. The class table holds a teacher_id column that refers to the teacher.

A many-to-many relationship, such as students and courses, uses a link table. Each row of the link table pairs one student_id with one course_id.

A join combines rows from two tables where a key matches. An inner join keeps only the pairs that match. A left join keeps every row from the left table and fills the missing values with empty results.

A filter keeps only the rows that satisfy a condition. Filtering removes rows. It does not join tables and does not change the order of rows.

## Common mistakes

A frequent mistake is treating one column as a list of values. Another is choosing a column that repeats, such as a name, as the primary key. A third is joining two tables with no matching key, which produces every possible pair of rows.
