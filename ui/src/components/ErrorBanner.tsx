import { ApiError } from "../api";

/** An API failure, never blank: code, message and the API's hint. */
export function ErrorBanner({ error, onDismiss }: { error: unknown; onDismiss?: () => void }) {
  if (!error) return null;
  const e = error instanceof ApiError ? error : null;
  return (
    <div className="error" role="alert" data-testid="error-banner">
      <strong>{e ? e.code : "ERROR"}</strong> {e ? e.message : String(error)}
      {e && e.hint && <span className="hint"> {e.hint}</span>}
      {onDismiss && (
        <button className="link" onClick={onDismiss}>
          dismiss
        </button>
      )}
    </div>
  );
}
