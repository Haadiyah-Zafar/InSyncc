# Material MAT-06: Conditionals

Material ID: MAT-06
Area: A06 (Conditionals)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Boolean logic

A boolean value is True or False. The operator `and` is True only when both sides are True. The operator `or` is True when at least one side is True. The operator `not` reverses a value, so `not False` is True.

Precedence matters. `not` binds more tightly than `and`, and `and` binds more tightly than `or`. So `not a or b` means `(not a) or b`.

Python allows chained comparisons. `1 < x < 5` means `1 < x and x < 5`. It is not the same as comparing 1 < x and then comparing the result with 5.

## Branch selection

An if statement runs its block only when the condition is True. An elif is checked only when the earlier conditions were False. An else runs when no earlier branch matched.

Order matters in an if-elif chain. The first branch whose condition is True runs, and the rest are skipped. In `if temp > 20` followed by `elif temp > 25`, the second branch can never run, because any temperature above 25 is also above 20.

Two separate if statements are independent. Both are tested, and both blocks can run.

Boundary values need care. `score > 18` excludes 18, while `score >= 18` includes it. For a range from 50 to 60 inclusive, write `50 <= score <= 60`.

## Common mistakes

Students often read 'not a or b' as 'not (a or b)'. They write 'score > 18' when they mean 'score of 18 or more', which excludes 18. They also put a broad elif condition first, so the more specific branch never runs.
