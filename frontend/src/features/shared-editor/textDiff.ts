import type * as Y from "yjs";

/**
 * Applies a plain-text edit to a shared Y.Text as one deletion and one insertion.
 *
 * The textarea reports its whole value on every change, so the common prefix and suffix are kept
 * and only the middle is replaced. Lengths are UTF-16 code units, which is how Yjs counts text.
 */
export function applyTextChange(
  ytext: Y.Text,
  previous: string,
  next: string,
): void {
  if (previous === next) return;
  const limit = Math.min(previous.length, next.length);
  let prefix = 0;
  while (
    prefix < limit &&
    previous.charCodeAt(prefix) === next.charCodeAt(prefix)
  )
    prefix++;
  let suffix = 0;
  while (
    suffix < limit - prefix &&
    previous.charCodeAt(previous.length - 1 - suffix) ===
      next.charCodeAt(next.length - 1 - suffix)
  ) {
    suffix++;
  }
  const removed = previous.length - prefix - suffix;
  const inserted = next.slice(prefix, next.length - suffix);
  if (!ytext.doc)
    throw new Error("applyTextChange needs a Y.Text that belongs to a Y.Doc");
  ytext.doc.transact(() => {
    if (removed > 0) ytext.delete(prefix, removed);
    if (inserted.length > 0) ytext.insert(prefix, inserted);
  });
}
