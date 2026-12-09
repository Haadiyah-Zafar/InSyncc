# Algorithms and efficiency

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.

**Topic:** Algorithms and efficiency. **Concept units:** search and sort
examples; basic complexity.

An algorithm is a precise, step-by-step method for solving a problem. Different
algorithms for the same problem can take very different amounts of time.

## 1. Search and sort examples

### Linear search

Check each item in turn until the target is found:

```python
def linear_search(items, target):
    for index in range(len(items)):
        if items[index] == target:
            return index
    return -1          # not found
```

Linear search works on any list, sorted or not. For a list of `n` items it may
need up to `n` comparisons.

### Binary search

If the list is **sorted**, you can do much better. Look at the middle item and
throw away the half that cannot contain the target:

```python
def binary_search(items, target):
    low, high = 0, len(items) - 1
    while low <= high:
        mid = (low + high) // 2
        if items[mid] == target:
            return mid
        elif items[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return -1
```

Trace: searching for 23 in `[3, 8, 15, 23, 42, 57, 61]`.

| Step | `low` | `high` | `mid` | `items[mid]` | Action     |
| ---- | ----- | ------ | ----- | ------------ | ---------- |
| 1    | 0     | 6      | 3     | 23           | found at 3 |

Searching for 57 instead:

| Step | `low` | `high` | `mid` | `items[mid]` | Action             |
| ---- | ----- | ------ | ----- | ------------ | ------------------ |
| 1    | 0     | 6      | 3     | 23           | 23 < 57: `low = 4` |
| 2    | 4     | 6      | 5     | 57           | found at 5         |

Binary search gives wrong answers on an unsorted list.

### Selection sort

Repeatedly find the smallest remaining item and move it to the front:

```python
def selection_sort(items):
    items = items.copy()
    for i in range(len(items)):
        smallest = i
        for j in range(i + 1, len(items)):
            if items[j] < items[smallest]:
                smallest = j
        items[i], items[smallest] = items[smallest], items[i]
    return items

print(selection_sort([5, 2, 9, 1]))   # [1, 2, 5, 9]
```

After each pass of the outer loop, one more item is in its final place:
`[1, 2, 9, 5]`, then `[1, 2, 9, 5]`, then `[1, 2, 5, 9]`.

In practice, Python's built-in `sorted()` and `list.sort()` are much faster than
hand-written selection sort.

## 2. Basic complexity

Complexity describes how an algorithm's work **grows** as the input grows. It is
written in _big-O_ notation, which keeps only the fastest-growing part and drops
constant factors.

| Big-O      | Name         | Example                                         | Work for `n = 1000` (roughly) |
| ---------- | ------------ | ----------------------------------------------- | ----------------------------- |
| O(1)       | constant     | read `items[5]`, dictionary lookup              | 1                             |
| O(log n)   | logarithmic  | binary search                                   | 10                            |
| O(n)       | linear       | linear search, summing a list                   | 1,000                         |
| O(n log n) | linearithmic | Python's `sorted()`                             | 10,000                        |
| O(n²)      | quadratic    | selection sort, nested loops over the same list | 1,000,000                     |

### Counting steps

Look at how many times the innermost work runs:

- One loop over `n` items → about `n` steps → O(n).
- A loop inside a loop, each over `n` items → about `n × n` steps → O(n²).
- Halving the remaining range each step → about log₂ n steps → O(log n).
  Doubling the list adds only one more step.

### Best and worst case

Linear search finds the first item in one step (best case) but may check all `n`
items when the target is last or missing (worst case). Big-O usually describes
the worst case.

### Choosing an approach

If you search once, linear search is fine. If you search the same data many
times, it can pay to sort it once (O(n log n)) and then use binary search
(O(log n)) for each lookup, or to use a dictionary or set (about O(1) per
lookup).

## Summary

- Linear search works on any list; binary search needs a sorted list but is much
  faster.
- Selection sort moves the smallest remaining item to the front each pass.
- Big-O describes how work grows with input size: O(1), O(log n), O(n),
  O(n log n), O(n²).
- Nested loops over the same data usually mean O(n²).
