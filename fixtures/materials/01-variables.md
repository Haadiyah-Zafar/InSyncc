# Variables

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.

**Topic:** Variables. **Concept units:** assignment and value updates; basic
types and operators.

## 1. Assignment and value updates

A variable is a name that refers to a value. In Python, the assignment statement
`name = expression` first works out the value on the right, then makes the name
on the left refer to it.

```python
score = 10
score = score + 5   # the right side is worked out first: 10 + 5
print(score)        # 15
```

The line `score = score + 5` is not an equation. It means "take the current value
of `score`, add 5, and store the result back in `score`". Python also offers the
shorthand `score += 5`, which does the same thing.

### Tracing value changes

Tracing means following a program line by line and writing down each variable's
value after every step.

```python
a = 3
b = a
a = a * 2
b = b + a
```

| After line | `a` | `b` |
| ---------- | --- | --- |
| 1          | 3   | —   |
| 2          | 3   | 3   |
| 3          | 6   | 3   |
| 4          | 6   | 9   |

Line 2 copies the _value_ 3 into `b`. Changing `a` on line 3 does not change `b`,
because `b` was given the value 3, not a link to `a`.

### Swapping two values

A common mistake is to swap with two plain assignments:

```python
x = 1
y = 2
x = y   # x is now 2, and the old value 1 is lost
y = x   # y is still 2
```

Use a temporary variable, or Python's tuple assignment, which works out both
values before assigning either:

```python
temp = x
x = y
y = temp

x, y = y, x   # the same swap in one line
```

## 2. Basic types and operators

Every value has a type. The type decides which operations make sense.

| Type    | Examples            | Notes                              |
| ------- | ------------------- | ---------------------------------- |
| `int`   | `0`, `42`, `-7`     | Whole numbers of any size          |
| `float` | `3.5`, `0.1`, `2.0` | Numbers with a decimal point       |
| `str`   | `"hi"`, `'42'`      | Text; `'42'` is text, not a number |
| `bool`  | `True`, `False`     | Results of comparisons and logic   |

Use `type(value)` to check a value's type: `type(2.0)` is `float`.

### Arithmetic operators

| Operator | Meaning                         | Example  | Result |
| -------- | ------------------------------- | -------- | ------ |
| `+`      | add                             | `7 + 2`  | `9`    |
| `-`      | subtract                        | `7 - 2`  | `5`    |
| `*`      | multiply                        | `7 * 2`  | `14`   |
| `/`      | divide (always gives a `float`) | `7 / 2`  | `3.5`  |
| `//`     | whole-number (floor) division   | `7 // 2` | `3`    |
| `%`      | remainder                       | `7 % 2`  | `1`    |
| `**`     | power                           | `7 ** 2` | `49`   |

Python follows the usual order: `**` first, then `*`, `/`, `//` and `%`, then
`+` and `-`. Brackets change the order: `2 + 3 * 4` is `14`, but `(2 + 3) * 4` is
`20`.

### Type mistakes

The same operator can mean different things for different types:

```python
print(2 + 3)       # 5   (adding numbers)
print("2" + "3")   # 23  (joining text)
print("2" + 3)     # TypeError: text and a number cannot be added
```

Values typed by a user arrive as text. Convert them before doing arithmetic:

```python
age_text = "15"
age = int(age_text)
print(age + 1)     # 16
```

`int("3.5")` fails, because `"3.5"` is not a whole number; use `float("3.5")`.
Converting a `float` to an `int` drops the fractional part: `int(3.9)` is `3`.

### Floating-point surprises

Computers store most decimal fractions approximately, so `0.1 + 0.2` prints
`0.30000000000000004`. When comparing floats, check whether they are close
instead of exactly equal, for example with `abs(a - b) < 1e-9`.

## Summary

- Assignment works out the right side first, then stores the value under the
  name on the left.
- Copying a value into another variable does not link the two variables.
- The type of a value decides what operators do; convert text before arithmetic.
- `/` always gives a `float`; `//` and `%` give the whole-number quotient and
  remainder.
