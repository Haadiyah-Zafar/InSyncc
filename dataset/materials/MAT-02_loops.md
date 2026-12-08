# Material MAT-02: Loops

Material ID: MAT-02
Area: A02 (Loops)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Iteration and state updates

A for loop visits each item of a sequence in turn. The loop variable takes the next item on each pass. For example, `for n in [1, 2, 3]:` runs three times with n equal to 1, then 2, then 3.

To build a total, the variable must be updated from its previous value on every pass: `total = total + n`. Writing `total = n` only keeps the last value.

The range function produces numbers. range(3) gives 0, 1 and 2. range(1, 4) gives 1, 2 and 3. The end value is never included.

Nested loops run the inner loop completely for each pass of the outer loop. Two nested loops over range(3) with an inner range(a) run 0 + 1 + 2 = 3 inner passes in total when a goes from 0 to 2.

## Termination and bounds

A while loop repeats while its condition is true. Every while loop needs a change inside its body that will eventually make the condition false. Without that change, the loop never ends.

Off-by-one errors are common. A list of length n has valid indexes 0 to n - 1. The loop `for i in range(len(items))` visits every item. Using `range(len(items) + 1)` goes one step too far and raises IndexError.

To count down from 10 in steps of 4, subtract 4 each pass: 10, 6, 2, -2. The loop stops when the condition `n > 0` becomes false, so the value after the loop can be negative.

A safe index loop uses `while i < n`, which stops before the end of a list of length n.

## Common mistakes

Students often forget to update the accumulator inside the loop, so the total stays at its starting value or keeps only the last item. Another common error is range(len(items) + 1), which reads one index past the end. A third is a while loop whose condition never changes, which runs forever.
