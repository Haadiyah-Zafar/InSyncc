# Conditionals

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.

**Topic:** Conditionals. **Concept units:** Boolean logic; branch selection.

## 1. Boolean logic

A Boolean value is either `True` or `False`. Comparisons produce Boolean values:

| Comparison | Meaning                  | `5 ? 3` gives |
| ---------- | ------------------------ | ------------- |
| `==`       | equal to                 | `False`       |
| `!=`       | not equal to             | `True`        |
| `<`        | less than                | `False`       |
| `<=`       | less than or equal to    | `False`       |
| `>`        | greater than             | `True`        |
| `>=`       | greater than or equal to | `True`        |

`=` assigns a value; `==` compares two values. Mixing them up is a common error.

### Combining conditions

| Operator | True when                 | Example                        |
| -------- | ------------------------- | ------------------------------ |
| `and`    | both sides are true       | `age >= 13 and age <= 19`      |
| `or`     | at least one side is true | `day == "Sat" or day == "Sun"` |
| `not`    | the condition is false    | `not finished`                 |

Truth table for `and` and `or`:

| `p`     | `q`     | `p and q` | `p or q` |
| ------- | ------- | --------- | -------- |
| `True`  | `True`  | `True`    | `True`   |
| `True`  | `False` | `False`   | `True`   |
| `False` | `True`  | `False`   | `True`   |
| `False` | `False` | `False`   | `False`  |

Python checks `not` first, then `and`, then `or`. Brackets make intent clear:
`(a or b) and c` differs from `a or (b and c)`.

Python also allows chained comparisons: `13 <= age <= 19` means
`13 <= age and age <= 19`.

### De Morgan's laws

To negate a combined condition, flip each part and swap `and`/`or`:

- `not (a and b)` is the same as `(not a) or (not b)`.
- `not (a or b)` is the same as `(not a) and (not b)`.

## 2. Branch selection

An `if` statement runs a block only when its condition is true:

```python
temperature = 31
if temperature > 30:
    print("hot")
```

### `if`, `elif` and `else`

With several branches, Python checks them **from top to bottom** and runs only
the **first** one whose condition is true:

```python
def grade(mark):
    if mark >= 80:
        return "A"
    elif mark >= 65:
        return "B"
    elif mark >= 50:
        return "C"
    else:
        return "Fail"
```

Order matters. If the `mark >= 50` test came first, a mark of 90 would get "C",
because that branch would match first and the rest would be skipped.

### Boundary values

Test values on and around each boundary, because that is where mistakes hide:

| `mark` | Result | Why                        |
| ------ | ------ | -------------------------- |
| 80     | A      | `>=` includes the boundary |
| 79     | B      | just below the A boundary  |
| 65     | B      | on the B boundary          |
| 49     | Fail   | just below the C boundary  |

If the first test were written `mark > 80`, a mark of exactly 80 would wrongly
get "B".

### Nested conditions

An `if` can sit inside another `if`, but deep nesting is hard to read. Combining
conditions often helps:

```python
# Nested
if logged_in:
    if is_teacher:
        print("teacher menu")

# Combined
if logged_in and is_teacher:
    print("teacher menu")
```

## Summary

- Comparisons give `True` or `False`; `==` compares and `=` assigns.
- `and` needs both sides true; `or` needs at least one; `not` flips a value.
- In an `if`/`elif`/`else` chain only the first true branch runs, so order
  matters.
- Test boundary values, and check `>` versus `>=` carefully.
