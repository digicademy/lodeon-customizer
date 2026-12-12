// Build the local confirmation request from the story versions approved in the review.
/**
 * @typedef {"push" | "pull"} StoryTransfer
 * @typedef {{ action: string, result: { storyId: string, direction: string, changed?: boolean,
 *   credentialId?: string, push?: { changed?: boolean } } }} StoryReviewChoice
 * @typedef {{ name: string, email: string }} CommitAuthor
 * @typedef {{ form: HTMLFieldSetElement, values: () => CommitAuthor }} AuthorForm
 * @typedef {{path: "confirm-pull", fields: {reviewId: string, useGitVersion?: true}}
 *   | {path: "confirm-push", fields: {reviewId: string, message?: string, name?: string, email?: string}}
 *   | {path: "confirm-all", fields: {reviewId: string, choices: {storyId: string, action: StoryTransfer}[],
 *       message: string, authors: Record<string, CommitAuthor>}}} StoryConfirmation
 */

/** @param {StoryReviewChoice} row */
function storyAddsCommit(row) {
  return row.action === "push" && (row.result.push || row.result).changed !== false;
}

/**
 * @param {string} reviewId
 * @param {boolean} batch
 * @param {(StoryReviewChoice & {action: StoryTransfer})[]} selected
 * @param {string} message
 * @param {Map<string, AuthorForm>} authors
 * @returns {StoryConfirmation}
 */
function storyConfirmation(reviewId, batch, selected, message, authors) {
  if (batch) {
    const choices = selected.map((row) => ({ storyId: row.result.storyId, action: row.action }));
    const activeAuthors = Object.fromEntries(
      [...authors].filter(([, author]) => !author.form.disabled).map(([id, author]) => [id, author.values()])
    );
    return { path: "confirm-all", fields: { reviewId, choices, message, authors: activeAuthors } };
  }
  const [row] = selected;
  if (row.action === "pull") {
    return {
      path: "confirm-pull",
      fields: row.result.direction === "conflict" ? { reviewId, useGitVersion: true } : { reviewId }
    };
  }
  if (!storyAddsCommit(row)) return { path: "confirm-push", fields: { reviewId } };
  const author = row.result.credentialId && authors.get(row.result.credentialId);
  if (!author) throw new Error("Enter a commit identity for this repository.");
  return { path: "confirm-push", fields: { reviewId, message, ...author.values() } };
}
