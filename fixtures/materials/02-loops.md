# Loops

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.

**Topic:** Loops. **Concept units:** iteration and state updates; termination
and bounds.

## 1. Iteration and state updates

A loop repeats a block of code. Each repetition is called an iteration. Most
loops update some _state_, such as a running total or a counter, on every
iteration.

### The `for` loop

A `for` loop visits each item of a sequence in turn:

```python
total = 0
for number in [4, 7, 1]:
    total = total + number
print(total)   # 12
```

| Iteration | `number` | `total` after the body |
| --------- | -------- | ---------------------- |
| 1         | 4        | 4                      |
| 2         | 7        | 11                     |
| 3         | 1        | 12                     |

The variable `total` is the _accumulator_: it starts at a neutral value (0 for
sums, 1 for products, `""` for joined text) and is updated on every iteration.

### Counting with `range`

`range(start, stop)` produces whole numbers from `start` up to, **but not
including**, `stop`. `range(stop)` starts at 0.

```python
for i in range(1, 4):
    print(i)   # prints 1, 2, 3
```

`range(1, 11, 2)` counts in steps of 2: 1, 3, 5, 7, 9.

### The `while` loop

A `while` loop repeats as long as its condition is true. It is useful when the
number of iterations is not known in advance:

```python
balance = 100
years = 0
while balance < 200:
    balance = balance * 1.1
    years = years + 1
print(years)   # 8
```

Each iteration changes `balance`, which eventually makes the condition false.

## 2. Termination and bounds

### Loops must end

A `while` loop ends only when its condition becomes false. If the body never
changes the variables in the condition, the loop runs forever:

```python
count = 0
while count < 5:
    print(count)
    # forgot: count = count + 1  → this loop never ends
```

To check that a loop terminates, ask: _which value changes each time, and does
that change move it towards making the condition false?_

### Off-by-one errors

An off-by-one error runs a loop one time too many or one time too few. They
usually come from the wrong boundary:

```python
# Intended: print 1 to 5
for i in range(1, 5):
    print(i)        # prints only 1 to 4, because 5 is excluded

for i in range(1, 6):
    print(i)        # prints 1 to 5
```

With `while` loops, the choice between `<` and `<=` matters in the same way:

```python
i = 1
while i <= 5:       # includes 5
    print(i)
    i += 1
```

A quick check: count how many times the body runs. `range(a, b)` runs
`b - a` times.

### Indexes and bounds

List positions run from `0` to `len(items) - 1`. Using `len(items)` as an index
raises `IndexError`:

```python
items = ["a", "b", "c"]
for i in range(len(items)):   # i is 0, 1, 2
    print(i, items[i])
```

### Stopping early with `break`

`break` leaves the loop at once. It is useful for searching:

```python
for name in ["Ali", "Sara", "Omar"]:
    if name == "Sara":
        print("found")
        break
```

`continue` skips the rest of the current iteration and moves to the next one.

## Summary

- A loop repeats its body; an accumulator collects a result across iterations.
- `range(a, b)` includes `a` and excludes `b`, so it runs `b - a` times.
- A `while` loop must change something in its condition, or it never ends.
- Check boundaries (`<` versus `<=`, the `stop` of `range`) to avoid off-by-one
  errors.
