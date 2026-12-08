# Material MAT-09: Object-oriented basics

Material ID: MAT-09
Area: A09 (Object-oriented basics)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Classes and objects

A class is a blueprint that describes a kind of thing. An object is one instance made from the class. Creating an instance is written as `Dog('Rex')`.

The method __init__ runs when an object is created. It sets the starting state of the new object. Inside it, self refers to the object being created.

An instance attribute is stored on one object with self, for example `self.name = name`. A variable created inside a method without self exists only while that method runs and is not stored on the object.

A class attribute is defined directly in the class body. It is shared by all instances. If a class attribute is a list, every instance sees changes made to that list through any one instance. Put per-object data in __init__ with self.

## Methods and state

A method is a function defined in a class. Its first parameter is self. A method that should change an object must write to self, for example `self.n += 1`. Assigning to a plain local name such as `n = self.n + 1` changes nothing on the object.

Calling a method needs parentheses: b.add() runs it. The expression b.add without parentheses refers to the method but does not run it.

To give each account its own balance, set `self.balance` in __init__. A shared class attribute would make every account share one balance.

## Common mistakes

Students often assign to a local name inside a method and expect the object to change. They forget self in __init__, so the attribute is never stored. They also store per-student data as a class attribute, which every student then shares.
