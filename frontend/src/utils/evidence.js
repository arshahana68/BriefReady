function escapeRegex(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function buildEvidenceRegex(evidence) {
  if (typeof evidence !== "string") return null;
  const trimmed = evidence.trim();
  if (!trimmed) return null;

  const tokens = trimmed.split(/\s+/).filter(Boolean).map(escapeRegex);
  if (tokens.length === 0) return null;

  // Match across any whitespace run (spaces, tabs, newlines) case-insensitively
  return new RegExp(tokens.join("\\s+"), "gi");
}

/**
 * Finds all whitespace-resilient occurrences of Confirmed and Unclear evidence
 * phrases inside originalText, resolving overlaps deterministically.
 */
export function findEvidenceSpans(originalText, confirmed = [], unclear = []) {
  if (typeof originalText !== "string" || !originalText) {
    return [];
  }

  const spans = [];
  const collectSpans = (items, type) => {
    if (!Array.isArray(items)) return;
    for (const item of items) {
      if (!item || !item.evidence) continue;
      const regex = buildEvidenceRegex(item.evidence);
      if (!regex) continue;

      let match;
      while ((match = regex.exec(originalText)) !== null) {
        if (match[0].length === 0) {
          regex.lastIndex += 1;
          continue;
        }
        spans.push({
          start: match.index,
          end: match.index + match[0].length,
          type,
          label: item.name || type,
        });
      }
    }
  };

  collectSpans(unclear, "unclear");
  collectSpans(confirmed, "confirmed");

  // Sort by start position ascending; on tie, prefer longer match; then unclear over confirmed
  const typePriority = { unclear: 0, confirmed: 1 };
  spans.sort((a, b) => {
    if (a.start !== b.start) return a.start - b.start;
    const lenDiff = b.end - b.start - (a.end - a.start);
    if (lenDiff !== 0) return lenDiff;
    return (typePriority[a.type] ?? 1) - (typePriority[b.type] ?? 1);
  });

  const nonOverlapping = [];
  let cursor = 0;
  for (const span of spans) {
    if (span.start >= cursor) {
      nonOverlapping.push(span);
      cursor = span.end;
    }
  }

  return nonOverlapping;
}
