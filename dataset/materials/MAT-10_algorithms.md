# Material MAT-10: Algorithms and efficiency

Material ID: MAT-10
Area: A10 (Algorithms and efficiency)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Search and sort examples

Linear search checks items one at a time from the start until it finds the target or reaches the end. It works on any list, sorted or not.

Binary search needs a sorted list. It checks the middle item and discards the half that cannot contain the target. Searching a list of 16 sorted items needs at most about four comparisons, because log2(16) = 4.

sorted(lst) returns a new sorted list and leaves lst unchanged. The method lst.sort() sorts lst in place and returns None.

Bubble sort compares neighbouring items and swaps them when they are out of order. The inner loop compares a[j] with a[j + 1], so j must stop at len(a) - 2. Otherwise j + 1 would go past the last index.

## Basic complexity

Complexity describes how work grows with the input size n. Reading a list item by index takes about the same time for any length, which is constant time, O(1).

Searching an unsorted list may check every item, which is linear time, O(n).

Two nested loops that each run n times do about n x n steps, which is quadratic time, O(n^2). A nested loop inside another loop often causes this growth.

Two separate loops over inputs of sizes 1000 and 10 cost about 1010 steps in total. Their costs add, and both grow with the input.

A loop that doubles its counter until it reaches n runs about log2(n) times.

Membership tests on a set take about constant time on average. Membership tests on a list take linear time, because the list may need to be scanned.

## Common mistakes

Students often run binary search on unsorted data. They assume sorted() changes the original list, when it returns a new one. They also write inner loops that read one index past the end.
