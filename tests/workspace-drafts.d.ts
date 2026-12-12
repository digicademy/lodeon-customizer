// The graph connection page uses this member of the shared workspace-drafts.js script.
interface Window {
  workspaceDrafts: { conflict(reload: () => void): void };
}
