# Material MAT-04: Introductory data structures

Material ID: MAT-04
Area: A04 (Introductory data structures)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Lists and sequences

A list holds an ordered collection of items. Indexing starts at 0, so nums[0] is the first item. Negative indexes count from the end, so nums[-1] is the last item.

len(nums) returns the number of items. For a list of four items the last index is 3, not 4.

Reading an index that does not exist raises IndexError. For a list of three items, nums[3] is an error.

A slice such as s[1:] gives a new list from index 1 to the end. Slicing copies the items into a new list.

Assignment does not copy a list. After `b = a`, both names refer to the same list, so `b.append(9)` also changes a. To make an independent copy, use `b = a[:]` or `b = list(a)`.

Writing `[[0] * 2] * 2` creates two references to the same inner list. Changing one row changes both. Use a comprehension such as `[[0] * 2 for _ in range(2)]` to make separate rows.

## Dictionaries and key-value lookup

A dictionary maps keys to values. Lookup with d[key] returns the value. If the key is missing, Python raises KeyError. The method d.get(key, default) returns the default instead.

Assigning to an existing key replaces its value. A dictionary holds one value per key, so storing two values under the same key loses the first one.

Keys must be hashable. Strings, numbers and tuples of such items are allowed. Lists and dictionaries are not, because they can change.

Since Python 3.7, dictionaries keep their insertion order. They are not sorted automatically.

## Common mistakes

Students mix up positions and lengths: the last index of a list of four items is 3, not 4. They expect d[key] to return None for a missing key, when it raises KeyError. They also expect assignment to copy a list, when both names share one list.
