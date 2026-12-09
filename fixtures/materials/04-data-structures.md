# Introductory data structures

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.

**Topic:** Introductory data structures. **Concept units:** lists and sequences;
dictionaries and key-value lookup.

A data structure is a way of organising values so that a program can store, find
and update them efficiently. Choosing the right one makes code simpler and
faster.

## 1. Lists and sequences

A list holds values in order. Each value has a position, its _index_, starting
at 0.

```python
marks = [72, 85, 64]
print(marks[0])     # 72, the first item
print(marks[-1])    # 64, the last item
print(len(marks))   # 3
```

### Changing a list

Lists are _mutable_: they can change after they are created.

```python
marks.append(90)      # add to the end      → [72, 85, 64, 90]
marks[1] = 88         # replace by index    → [72, 88, 64, 90]
marks.insert(0, 50)   # insert at a place   → [50, 72, 88, 64, 90]
marks.remove(64)      # remove a value      → [50, 72, 88, 90]
last = marks.pop()    # remove the last     → last is 90
```

### Slices

A slice `items[start:stop]` copies part of a list, from `start` up to but not
including `stop`:

```python
letters = ["a", "b", "c", "d", "e"]
print(letters[1:3])   # ['b', 'c']
print(letters[:2])    # ['a', 'b']
```

### Two names, one list

Assigning a list to another name does not copy it. Both names refer to the same
list:

```python
first = [1, 2]
second = first
second.append(3)
print(first)          # [1, 2, 3], changed through second
```

Use `second = first.copy()` to get an independent list.

### Finding a value

`value in items` checks whether a list contains a value. Python looks through the
items one by one, so the time grows with the length of the list.

## 2. Dictionaries and key-value lookup

A dictionary stores pairs of _keys_ and _values_. You find a value by its key,
not by its position.

```python
phone = {"Ali": "0300-111", "Sara": "0300-222"}
print(phone["Sara"])          # 0300-222
phone["Omar"] = "0300-333"    # add a new pair
phone["Ali"] = "0300-999"     # update an existing key
```

Keys are unique: assigning to an existing key replaces its value.

### Missing keys

Looking up a key that is not there raises `KeyError`. Check first, or use `get`
with a default:

```python
print("Zara" in phone)           # False
print(phone.get("Zara", "none")) # none
```

### Looping over a dictionary

```python
for name, number in phone.items():
    print(name, number)
```

`phone.keys()` gives the keys and `phone.values()` gives the values.

### Counting with a dictionary

Dictionaries are well suited to counting how often something appears:

```python
counts = {}
for word in ["red", "blue", "red"]:
    counts[word] = counts.get(word, 0) + 1
print(counts)   # {'red': 2, 'blue': 1}
```

## Choosing between a list and a dictionary

| Need                                           | Better choice |
| ---------------------------------------------- | ------------- |
| Keep items in order; access by position        | List          |
| Look up a value by a name or ID                | Dictionary    |
| Count occurrences of each item                 | Dictionary    |
| Repeat the same action on every item, in order | List          |

Looking up a key in a dictionary takes about the same time however large the
dictionary is. Searching a list for a value takes longer as the list grows.

## Summary

- Lists keep order and use indexes from 0; slices copy part of a list.
- Assigning a list to a new name shares it; use `copy()` for a separate list.
- Dictionaries map unique keys to values; use `in` or `get` to avoid `KeyError`.
- Choose a dictionary for lookups by key and a list for ordered collections.
