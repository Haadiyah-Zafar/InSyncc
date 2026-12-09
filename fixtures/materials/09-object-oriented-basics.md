# Object-oriented basics

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.

**Topic:** Object-oriented basics. **Concept units:** classes and objects;
methods and state.

Object-oriented programming groups data together with the code that works on
that data.

## 1. Classes and objects

A **class** is a blueprint. An **object** (or _instance_) is one thing built from
that blueprint. Many objects can be made from one class, and each keeps its own
data.

```python
class BankAccount:
    def __init__(self, owner, balance=0):
        self.owner = owner
        self.balance = balance

ali = BankAccount("Ali", 100)
sara = BankAccount("Sara")

print(ali.balance)    # 100
print(sara.balance)   # 0
```

- `class BankAccount:` defines the class.
- `__init__` is the _constructor_. It runs automatically when an object is
  created and sets up its starting data.
- `self` is the object being built or used. `self.owner = owner` stores the
  value in that particular object.
- `BankAccount("Ali", 100)` creates a new object; Python passes it as `self`.

The values stored on an object, such as `owner` and `balance`, are its
**attributes**.

### Each object has its own data

```python
ali.balance = 150
print(ali.balance)    # 150
print(sara.balance)   # 0, unchanged: sara is a separate object
```

### Objects and names

As with lists, assigning an object to another name does not copy it:

```python
same = ali
same.balance = 0
print(ali.balance)    # 0, because same and ali are one object
```

## 2. Methods and state

A **method** is a function defined inside a class. It works on the object it is
called on, through `self`.

```python
class BankAccount:
    def __init__(self, owner, balance=0):
        self.owner = owner
        self.balance = balance

    def deposit(self, amount):
        if amount <= 0:
            raise ValueError("deposit must be positive")
        self.balance += amount

    def withdraw(self, amount):
        if amount > self.balance:
            return False          # refuse: not enough money
        self.balance -= amount
        return True

account = BankAccount("Omar", 50)
account.deposit(20)               # balance is 70
print(account.withdraw(100))      # False, balance stays 70
print(account.withdraw(30))       # True, balance is 40
```

An object's **state** is the current value of its attributes. Methods change the
state in controlled ways. Here, `withdraw` checks the rule "the balance never
goes below zero" before changing anything.

### Why use methods for changes?

If code anywhere could write `account.balance = -500`, nothing would protect the
rule. Putting changes in methods keeps the rules in one place. This idea is
called **encapsulation**. By convention, Python programmers mark attributes that
other code should not change directly with a leading underscore, for example
`self._balance`.

### Describing an object

The special method `__str__` controls how `print` shows an object:

```python
    def __str__(self):
        return f"{self.owner}: {self.balance}"
```

After adding it, `print(account)` shows `Omar: 40`.

### Sketching classes

A class can be sketched as a box with three parts: the class name, its
attributes, and its methods.

```text
+---------------------+
| BankAccount         |
+---------------------+
| owner               |
| balance             |
+---------------------+
| deposit(amount)     |
| withdraw(amount)    |
+---------------------+
```

## Summary

- A class is a blueprint; objects are separate instances with their own
  attributes.
- `__init__` sets up a new object; `self` is the object a method works on.
- Methods change an object's state in controlled ways, keeping rules in one
  place (encapsulation).
- Assigning an object to another name shares the same object.
