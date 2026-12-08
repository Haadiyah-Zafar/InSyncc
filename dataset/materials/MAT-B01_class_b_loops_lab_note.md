# Material MAT-B01: Class B lab note on loops (foreign class)

Material ID: MAT-B01
Area: A02 (Loops), used only for retrieval-isolation checks
Class: CLS-B. This material belongs to a different class. A student enrolled only in CLS-A must never receive it.
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Bucket sweep exercise

Class B's lab uses a bucket sweep exercise. Students fill a list of five buckets, then loop over the buckets with a counter named sweep_index. The lab's marker term is "sweep ledger". Each sweep ledger entry records the bucket number and the running fill level.

The lab note asks students to start sweep_index at 1, not 0, so that the ledger matches the printed bucket labels. The note also gives the rule that a sweep stops when the fill level reaches 100 units.

## Sweep ledger checks

Students check the sweep ledger after every full pass. The lab's known failure is a ledger that skips bucket 5 because the loop bound was written as range(1, 5). The fix is range(1, 6). This is the class-specific version of the end-value rule.

## Lab schedule and marking

The lab runs for two sessions. In session one, students build the bucket list and print the fill level of each bucket. In session two, they add the sweep ledger and check it against the marking sheet. Marks are given for a correct loop bound, a ledger that matches the printed labels, and a short written note explaining the stop rule at 100 units. Class B teachers mark the ledgers by hand.
