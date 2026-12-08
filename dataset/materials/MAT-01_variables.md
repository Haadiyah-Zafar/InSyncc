# Material MAT-01: Variables

Material ID: MAT-01
Area: A01 (Variables)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Assignment and value updates

A variable is a name that refers to a value. The statement `x = 5` makes the name x refer to the value 5. Assignment does not compare two things. The equals sign means "store this value under this name".

When you write `y = x`, Python takes the value that x refers to and attaches the name y to it. Later changes to x do not change y. Writing `x = 10` makes x refer to a new value. y still refers to 5.

To update a variable from its own value, the right side is evaluated first. For example, `total = total + 3` reads the old total, adds 3, and stores the result back in total. If total was 4, it becomes 7.

Swapping two values needs care. The statement `p, q = q, p` evaluates both right-hand values before assigning, so neither value is lost.

## Basic types and operators

Python has several basic types. An int holds whole numbers such as 7. A float holds numbers with a decimal point such as 7.0. A str holds text in quotes. A bool holds True or False.

The operator `/` always gives a float, so 7 / 2 is 3.5. The operator `//` is floor division and gives 3 for 7 // 2. The operator `%` gives the remainder, so 10 % 3 is 1.

The `+` operator adds numbers but joins strings. "5" + "5" gives "55", not 10. To add a number read from text, convert it first with int() or float().

The power operator `**` groups from the right. The expression 2 ** 3 ** 2 means 2 ** (3 ** 2), which is 512.

## Common mistakes

Students often read = as a comparison. In `x = 5` the equals sign stores a value. It does not test equality, which is written with ==. Another mistake is expecting y to change after x changes, when y keeps the value it received. A third is forgetting that 7 / 2 gives a float while 7 // 2 gives an int.
