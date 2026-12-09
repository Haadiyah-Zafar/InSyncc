# Loops (other class)

> **Synthetic InSync pilot material for retrieval-isolation tests.** It belongs
> to a _different_ class from the twelve syllabus materials (P0-01 D2, 10 Oct
> 2026). A student who is not enrolled in that class must never receive any of
> this text. Not real course content.
>
> Isolation marker: **KESTREL-ISOLATION-7Q4** (this token appears only in this
> file; finding it in another class's answer or retrieval result means isolation
> failed).

**Topic:** Loops. **Concept units:** iteration and state updates; termination
and bounds.

This material covers the same topic as the main Loops material, on purpose, so a
similarity search for loop questions would rank it highly if class filtering
were missing (AGENTS.md: filter by authorized class and current topic before
similarity selection).

## 1. Iteration and state updates: the Kestrel counter

A bird-watching club counts kestrels seen each day. The running total is the
loop's state:

```python
daily_kestrels = [2, 0, 5, 1]
season_total = 0
for seen in daily_kestrels:
    season_total += seen
print(season_total)   # 8
```

The Kestrel counter starts at 0 and adds each day's sightings in order. After the
loop, `season_total` holds the season's total.

### Counting matching days

```python
busy_days = 0
for seen in daily_kestrels:
    if seen >= 2:
        busy_days += 1
print(busy_days)   # 2
```

## 2. Termination and bounds: the Kestrel countdown

The club leaves the hide when the light runs out. A `while` loop must move its
condition towards false on every pass:

```python
light_minutes = 30
while light_minutes > 0:
    light_minutes -= 10
    print("still watching, minutes left:", light_minutes)
```

This loop runs exactly three times: 30 → 20 → 10 → 0. If the line
`light_minutes -= 10` were removed, the loop would never end.

### Python's `while ... else`

A `while` loop may have an `else` block that runs only if the loop ended because
its condition became false, not because of `break`:

```python
nests = ["empty", "empty", "kestrel", "empty"]
i = 0
while i < len(nests):
    if nests[i] == "kestrel":
        print("kestrel nest found at", i)
        break
    i += 1
else:
    print("no kestrel nest found")
```

## Summary

- The Kestrel counter is an accumulator updated on every iteration.
- The Kestrel countdown shows a `while` loop that moves towards its stopping
  condition.
- `while ... else` runs the `else` block only when the loop was not stopped by
  `break`.
