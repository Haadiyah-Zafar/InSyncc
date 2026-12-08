# Material MAT-08: Recursion

Material ID: MAT-08
Area: A08 (Recursion)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Base case

A recursive function calls itself on a smaller problem. The base case is the condition under which it returns directly, without calling itself again.

Factorial is a standard example. The base case is n = 0 or n = 1, where the result is 1. The recursive step is n times factorial(n - 1).

A recursive function must reach its base case. If the input moves away from the base case, the calls never stop. In a function that adds 1 to n while it stops only at n = 0, starting from 3 never reaches 0. Python then raises RecursionError because the call stack is full.

The base case must be correct for the operation. An empty list sums to 0, so that is the base case for summing. For a binary search over indexes from low to high, an empty range, where low > high, means the item is not found.

Fibonacci needs two base cases, fib(0) = 0 and fib(1) = 1, because each step uses the two previous values.

## Recursive step

Each recursive call must make progress toward the base case. For a sum from 1 to n, the call is for n - 1, which is one step smaller. A call with the same input does not progress and never ends.

The result of the recursive call must be used. If total(n - 1) is called but its value is not added to anything, the function returns only the local part of the answer.

The combination step must add the right piece on each level. Summing a list recursively adds the first item to the sum of the rest. Reversing a string recursively adds the first character after the reversed rest: rev(s) = rev(s[1:]) + s[0].

## Common mistakes

Students often write a recursive call that does not reduce the input, so it never reaches the base case. They compute the recursive result and then discard it. An incomplete set of base cases is also common in Fibonacci-style recursion.
