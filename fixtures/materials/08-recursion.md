# Recursion

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.

**Topic:** Recursion. **Concept units:** base case; recursive step.

A recursive function is a function that calls itself to solve a smaller version
of the same problem. Every correct recursive function has two parts: a **base
case** and a **recursive step**.

## 1. Base case

The base case is the simplest input, which the function answers directly
without calling itself. It is what makes the recursion stop.

```python
def factorial(n):
    if n == 0:          # base case
        return 1
    return n * factorial(n - 1)
```

For `factorial`, the base case is `n == 0`, because `0!` is defined as 1.

### Missing or unreachable base cases

If there is no base case, or the recursive step never reaches it, the function
keeps calling itself. Python stops it after about 1000 nested calls with a
`RecursionError`:

```python
def countdown(n):
    print(n)
    countdown(n - 1)   # no base case: never stops by itself
```

A base case can also be unreachable. `factorial(-1)` calls `factorial(-2)`,
`factorial(-3)` and so on, never reaching 0. A safer test is `if n <= 0:`, or the
function can refuse negative input.

### Choosing the base case

Ask: _what is the smallest version of this problem, and what is its answer?_

| Problem            | Base case    | Answer |
| ------------------ | ------------ | ------ |
| Sum of a list      | empty list   | 0      |
| Length of a string | empty string | 0      |
| `n`-th power of 2  | `n == 0`     | 1      |
| Countdown from `n` | `n == 0`     | stop   |

## 2. Recursive step

The recursive step solves the problem by using the answer to a **smaller**
version of it. Each call must move closer to the base case.

```python
def total(numbers):
    if not numbers:                          # base case: empty list
        return 0
    return numbers[0] + total(numbers[1:])   # smaller list each time
```

### Tracing a recursive call

`factorial(3)` unfolds like this:

```text
factorial(3)
= 3 * factorial(2)
= 3 * (2 * factorial(1))
= 3 * (2 * (1 * factorial(0)))
= 3 * (2 * (1 * 1))
= 6
```

Each call waits for the one below it to return. The waiting calls form the _call
stack_. When the base case returns, the stack unwinds and each waiting call
finishes its multiplication.

### The "leap of faith"

When writing the recursive step, assume the recursive call already works for the
smaller input, then ask: _how do I build the full answer from it?_ For
`total`, if `total(numbers[1:])` is correct, adding `numbers[0]` gives the total
of the whole list.

### Recursion versus loops

Many recursive functions can also be written with a loop:

```python
def factorial_loop(n):
    result = 1
    for i in range(1, n + 1):
        result *= i
    return result
```

Recursion is natural for problems that contain smaller copies of themselves,
such as folders inside folders or branching tree shapes. Loops use less memory
for simple repetition, because they do not build up a call stack.

## Summary

- A recursive function calls itself on a smaller version of the problem.
- The base case answers the smallest input directly and stops the recursion.
- Each recursive step must move towards the base case, or the function never
  stops (`RecursionError`).
- Trace calls on the call stack to see how the answer is built on the way back.
