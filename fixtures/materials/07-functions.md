# Functions and modularity

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.

**Topic:** Functions and modularity. **Concept units:** parameters and return
values; decomposition.

## 1. Parameters and return values

A function is a named block of code that does one job. You _define_ it once and
_call_ it whenever you need it.

```python
def area(width, height):
    return width * height

print(area(3, 4))   # 12
print(area(5, 2))   # 10
```

- `width` and `height` are **parameters**: names for the inputs.
- `3` and `4` are **arguments**: the actual values passed in a call.
- `return` sends a value back to the caller and ends the function.

### Return versus print

`print` shows a value on the screen; `return` hands it back so the program can
use it. A function without a `return` gives back `None`:

```python
def show_area(width, height):
    print(width * height)

result = show_area(3, 4)   # prints 12
print(result)              # None — nothing was returned
```

If you need the value later, for example `area(3, 4) + area(1, 1)`, the function
must `return` it.

### Default and keyword arguments

A parameter can have a default value, used when the caller leaves it out:

```python
def greet(name, greeting="Hello"):
    return f"{greeting}, {name}!"

print(greet("Sara"))                  # Hello, Sara!
print(greet("Sara", greeting="Hi"))   # Hi, Sara!
```

### Local variables

Variables created inside a function are _local_: they exist only while the
function runs and cannot be seen outside it.

```python
def double(x):
    result = x * 2
    return result

double(4)
print(result)   # NameError: result only existed inside double
```

Passing values in through parameters and out through `return` keeps functions
independent and easy to test.

## 2. Decomposition

Decomposition means breaking a large problem into smaller parts, each solved by
its own function.

Problem: _report the average of the marks above a pass mark._

```python
def passing(marks, pass_mark):
    return [m for m in marks if m >= pass_mark]

def average(values):
    if not values:
        return 0
    return sum(values) / len(values)

def passing_average(marks, pass_mark=50):
    return average(passing(marks, pass_mark))

print(passing_average([40, 60, 80]))   # 70.0
```

Each function has one clear job:

| Function          | Input            | Output                     |
| ----------------- | ---------------- | -------------------------- |
| `passing`         | marks, pass mark | marks at or above the mark |
| `average`         | list of numbers  | their mean (0 if empty)    |
| `passing_average` | marks, pass mark | mean of the passing marks  |

### Why decompose?

- **Readability:** a good function name explains what the code does.
- **Reuse:** `average` can be used anywhere, not just here.
- **Testing:** each small function can be checked on its own, including edge
  cases such as an empty list.
- **Teamwork:** different people can write different functions once they agree
  on each function's interface (its name, parameters and return value).

### Designing an interface

Before writing a function, decide:

1. What is it called? Use a verb or a clear noun: `average`, `is_valid`.
2. What does it need? Those become the parameters.
3. What does it give back? That is the return value.
4. What happens with unusual input, such as an empty list?

## Summary

- Parameters name a function's inputs; arguments are the values passed in.
- `return` gives a value back to the caller; `print` only displays it.
- Variables inside a function are local to it.
- Decompose a problem into small functions with clear interfaces, and test each
  one separately.
