# Sets and mappings

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.

**Topic:** Sets and mappings. **Concept units:** membership and uniqueness;
key-value operations.

## 1. Membership and uniqueness

A **set** is an unordered collection with **no duplicates**.

```python
colours = {"red", "blue", "red", "green"}
print(colours)          # {'red', 'blue', 'green'} — the second "red" is dropped
print(len(colours))     # 3
```

Sets have no positions, so `colours[0]` is an error. The printed order may
differ from the order you typed.

### Removing duplicates

Turning a list into a set is the quickest way to remove repeats:

```python
visits = ["Ali", "Sara", "Ali", "Omar", "Sara"]
unique_visitors = set(visits)
print(len(unique_visitors))   # 3
```

If the original order matters, keep a list and a set of what you have seen:

```python
seen = set()
ordered = []
for name in visits:
    if name not in seen:
        seen.add(name)
        ordered.append(name)
print(ordered)   # ['Ali', 'Sara', 'Omar']
```

### Fast membership tests

`x in some_set` takes about the same time however large the set is, while
`x in some_list` checks items one by one. For repeated "have I seen this?"
checks, a set is the better choice.

### Set operations

```python
python_club = {"Ali", "Sara", "Omar"}
chess_club = {"Sara", "Zara"}

print(python_club | chess_club)   # union: in either club
print(python_club & chess_club)   # intersection: in both → {'Sara'}
print(python_club - chess_club)   # difference: only Python → {'Ali', 'Omar'}
```

Add with `add(item)`; remove with `discard(item)`, which does nothing if the item
is missing (`remove(item)` raises `KeyError` instead).

Set items must be unchangeable values such as numbers, strings or tuples; a list
cannot be put inside a set.

## 2. Key-value operations

A **mapping** links each key to a value. Python's dictionary is a mapping. Its
keys behave like a set: they are unique and can be looked up quickly.

```python
stock = {"pen": 12, "book": 4}
stock["eraser"] = 7          # insert
stock["pen"] -= 2            # update → 10
del stock["book"]            # delete
print("book" in stock)       # False (checks keys, not values)
```

### Safe lookups and defaults

```python
print(stock.get("ruler", 0))     # 0, no KeyError
stock.setdefault("ruler", 0)     # inserts 0 only if "ruler" is missing
```

### Grouping with a mapping

Mappings can collect items into groups:

```python
students = [("Ali", 1), ("Sara", 2), ("Omar", 1)]
by_year = {}
for name, year in students:
    by_year.setdefault(year, []).append(name)
print(by_year)   # {1: ['Ali', 'Omar'], 2: ['Sara']}
```

### Inverting a mapping

Swapping keys and values only works safely if the values are unique:

```python
code_of = {"Ali": "A1", "Sara": "S2"}
name_of = {code: name for name, code in code_of.items()}
```

If two keys share a value, one of them is lost when inverting.

## List, set or dictionary?

| Need                                        | Choice     |
| ------------------------------------------- | ---------- |
| Keep order or repeated items                | List       |
| Unique items; fast "is it there?" checks    | Set        |
| Look up information by a key                | Dictionary |
| Compare two groups (both, either, only one) | Set        |

## Summary

- Sets hold unique items with no order; converting a list to a set removes
  duplicates.
- Membership tests are fast for sets and dictionary keys, slower for lists.
- Union `|`, intersection `&` and difference `-` compare groups.
- Dictionaries map unique keys to values; use `get`, `setdefault` and `del` for
  safe lookups and changes.
