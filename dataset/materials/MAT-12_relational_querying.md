# Material MAT-12: Relational querying and design

Material ID: MAT-12
Area: A12 (Relational querying and design)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Simple queries and joins

SELECT chooses the columns to return and FROM names the table. `SELECT name FROM students;` returns only the name column.

WHERE keeps the rows that meet a condition. `SELECT * FROM students WHERE age > 20;` returns the students older than 20. WHERE does not sort rows. ORDER BY sorts.

GROUP BY puts rows into groups that share a value. COUNT(*) counts the rows in each group. `SELECT customer_id, COUNT(*) FROM orders GROUP BY customer_id;` gives one row per customer. A condition on a count goes in HAVING, not WHERE.

A join needs a join condition, such as orders.customer_id = customers.id. Without one, every row of one table is paired with every row of the other.

A LEFT JOIN from students to enrolments keeps every student, including students with no enrolment row. The missing enrolment values are left empty.

## Introductory normalization

Normalization arranges data so that each fact is stored in one sensible place. Repetition is the problem it solves. If a customer's address is copied into every order, a change of address must be made in every copy, and any missed copy becomes wrong.

A partial dependency exists when a non-key column depends on only part of a composite key. In a table keyed by (student_id, course_id), a course_title that depends only on course_id belongs in a course table.

A transitive dependency exists when a column depends on another non-key column. If student_id determines class_id and class_id determines class_room, class_room belongs in a class table.

Normalization should follow real dependencies. Splitting every column into its own table adds joins and complexity without removing real repetition. This is called over-normalization.

## Common mistakes

Students write a condition on a count inside WHERE, when it belongs in HAVING after GROUP BY. They leave out the join condition, which creates a cross join. They also split tables so finely that queries become harder to read without removing any real repetition.
