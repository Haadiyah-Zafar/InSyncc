# Material MAT-03: File handling

Material ID: MAT-03
Area: A03 (File handling)
Class: CLS-A
Synthetic development material written for InSync evaluation. Not a real course. Review status: draft_unreviewed.

## Reading and writing

Use open() to get a file object. Calling f.read() with no size argument returns the whole file as one string. The file position then sits at the end. A second f.read() returns an empty string, because the content has already been read.

f.readline() returns one line and keeps the newline character at its end. So a file line "apple" followed by a newline gives 'apple\n'. Use line.strip() or line.rstrip('\n') to remove it before comparing.

f.readlines() returns a list of lines, each with its newline. f.read().splitlines() returns the lines without newline characters.

f.write() accepts a string only. To write a number, convert it first with str(). Write does not add a newline for you.

## Modes and resource handling

The mode is the second argument to open(). 'r' reads and requires the file to exist. 'w' writes and creates the file if needed, but it erases any existing content when it opens. 'a' appends, so it keeps the content and adds new text at the end. 'x' creates a new file and fails if the file already exists.

Opening a file in 'w' mode inside a loop erases it on each pass. Open the file once before the loop, or use 'a' if each pass should add to the file.

Use a with-block to open files: `with open('data.txt') as f:`. The file is closed when the block ends, even if an error happens inside it.

If a file might be missing, catch FileNotFoundError around the open call. Then the program can report the problem or use a default.

## Common mistakes

A frequent error is calling read() twice and expecting the same text both times. Another is comparing a line from readline() with a plain string and getting False, because the newline is still there. A third is opening a file in 'w' mode inside a loop, which erases the file on every pass.
