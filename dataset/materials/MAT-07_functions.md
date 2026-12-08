# Material MAT-07: Functions and modularity

Material ID: MAT-07
Area: A07 (Functions and modularity)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Parameters and return values

A function is defined with def. The names in the definition are parameters. The values passed in a call are arguments. In `def greet(name)`, name is a parameter. In `greet('Ali')`, 'Ali' is the argument.

return sends a value back to the caller. A function with no return statement gives back None. Printing inside a function is not the same as returning, because print only displays the value and gives nothing to the caller.

A function can return several values with a comma, such as `return 1, 2`. The caller receives them as a tuple.

A default argument such as `def f(x, bag=[])` is created once, when the function is defined. Every call that uses the default shares the same list. Use `bag=None` and create the list inside the function instead.

## Decomposition

Decomposition means splitting a program into functions, each with one clear job. A program that reads marks, checks them and saves them is easier to test as three functions than as one.

A function should depend on its parameters rather than on global variables. When a function reads a global value, its result depends on hidden state, and the same call can give different results at different times.

Duplicate code is a risk. If two functions contain the same tax calculation, a later change may be made in only one of them. Move the shared logic into one function and pass in the parts that differ as parameters.

## Common mistakes

Students often print a value inside a function and then expect the caller to receive it. They confuse the parameter in the definition with the argument in the call. A mutable default argument such as an empty list keeps its contents between calls.
