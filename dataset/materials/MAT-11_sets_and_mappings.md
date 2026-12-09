# Material MAT-11: Sets and mappings

Material ID: MAT-11
Area: A11 (Sets and mappings)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Membership and uniqueness

A set holds unique values. If the same value is added twice, it is stored once. For example, {1, 2, 2, 3} has three items.

The in operator tests membership and returns True or False. `3 in {1, 2, 3}` is True.

Sets have no index positions. s[0] raises TypeError. Sets also have no guaranteed order, so a printed set should not be relied on to show items in a particular sequence.

The & operator gives the intersection, the items in both sets. The | operator gives the union, the items in either set. To remove duplicates from a list, convert it with set() and, if a list is needed again, convert it back with list(). That list's order is not guaranteed.

## Key-value operations and choosing a representation

A dictionary maps a key to a value. The key is the lookup name and the value is what is stored. The expression d['cat'] returns the value stored under the key 'cat'. Position numbers are not used for dictionary lookup.

Setting a key that already exists replaces its value. If two students share a score and the score is used as the key, the second student overwrites the first. Use the student's ID as the key instead, or store a list of names under each score.

A value can be a list. Then d['x'].append(2) changes the list stored under 'x'.

Choose a list when order and position matter. Choose a set when you need membership tests and uniqueness. Choose a dictionary when you need to look up a value by a key.

## Common mistakes

Students expect sets to keep duplicates or to keep an order, and they try to index a set with [0]. In dictionaries they reuse a key such as a score without noticing that the earlier entry is overwritten.
