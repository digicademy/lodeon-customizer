// Apply the ordered member list of a router, worker, candidate or fallback slot.
/**
 * @param {string[]} current
 * @param {string} member
 * @param {boolean} sameSlot
 * @param {boolean} single
 * @param {string} [before]
 * @returns {string[] | null} null when the same model was already assigned from elsewhere.
 */
function brokerSlotAssignment(current, member, sameSlot, single, before) {
  if (!sameSlot && current.includes(member)) return null;
  if (single) return [member];
  const ordered = current.filter((entry) => entry !== member);
  const position = before === undefined ? -1 : ordered.indexOf(before);
  ordered.splice(position < 0 ? ordered.length : position, 0, member);
  return ordered;
}
