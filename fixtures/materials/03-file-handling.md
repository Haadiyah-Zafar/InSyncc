# File handling

> **Synthetic InSync pilot material.** Written for development, testing and
> evaluation under the approved first-demo syllabus (P0-01 D2, 10 Oct 2026). It
> is not real course content, and nothing produced from it is a learning result.
> Examples use made-up files only.

**Topic:** File handling. **Concept units:** reading and writing; modes and
resource handling.

## 1. Reading and writing

Programs keep data after they stop by saving it in files. Python's built-in
`open()` function connects a program to a file.

### Writing text

```python
with open("notes.txt", "w") as file:
    file.write("first line\n")
    file.write("second line\n")
```

`write()` does not add a line break by itself; `"\n"` ends each line.

### Reading a whole file

```python
with open("notes.txt", "r") as file:
    text = file.read()
print(text)
```

`read()` returns the entire file as one string.

### Reading line by line

Looping over a file gives one line at a time, which also works for files too big
to hold in memory at once:

```python
with open("notes.txt", "r") as file:
    for line in file:
        print(line.strip())   # strip() removes the trailing "\n"
```

`file.readlines()` returns a list of all the lines instead.

### Working with numbers in files

Files hold text. Convert what you read before calculating:

```python
# scores.txt contains one number per line: 12, 30, 8
total = 0
with open("scores.txt") as file:
    for line in file:
        total += int(line)
print(total)   # 50
```

When writing numbers, convert them to text first: `file.write(str(total))`.

## 2. Modes and resource handling

### File modes

The second argument of `open()` is the mode:

| Mode  | Meaning                                                    |
| ----- | ---------------------------------------------------------- |
| `"r"` | Read (the default). Fails if the file does not exist.      |
| `"w"` | Write. Creates the file, or **empties it** if it exists.   |
| `"a"` | Append. Adds to the end; creates the file if needed.       |
| `"x"` | Create. Fails if the file already exists.                  |
| `"b"` | Added to another mode for binary data, for example `"rb"`. |

A common mistake is opening an existing log with `"w"`, which erases it. Use
`"a"` to add new lines to the end instead.

### Why `with` matters

An open file uses resources from the operating system, and written data may sit
in a buffer until the file is closed. The `with` statement closes the file
automatically when the block ends, even if an error happens inside it:

```python
with open("log.txt", "a") as file:
    file.write("started\n")
# here the file is already closed
```

Without `with`, you must remember to call `file.close()` yourself, including on
every error path.

### Handling missing files

Opening a file that does not exist in `"r"` mode raises `FileNotFoundError`.
Handle it when a missing file is expected:

```python
try:
    with open("settings.txt") as file:
        settings = file.read()
except FileNotFoundError:
    settings = ""
```

### Text encoding

Text files are stored as bytes using an encoding. Naming it avoids surprises when
a file moves between computers: `open("names.txt", encoding="utf-8")`.

### Paths

A file name such as `"notes.txt"` is relative to the program's current folder.
A path such as `"data/notes.txt"` looks inside the `data` folder. In a shared
learning environment, programs should only touch the example files they are
given.

## Summary

- `open()` with `"r"`, `"w"`, `"a"` or `"x"` chooses how the file is used;
  `"w"` empties an existing file.
- Files hold text: convert numbers with `int()`, `float()` and `str()`.
- Use `with` so files are always closed, even after an error.
- Expect `FileNotFoundError` when reading a file that may be missing.
