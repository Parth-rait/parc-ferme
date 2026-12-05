import { ApiError } from "../api";

/** An API failure, never blank: code, message, the API's hint and the endpoint it came from. Dismissible. */
export function ErrorBanner({ error, onDismiss }: { error: unknown; onDismiss?: () => void }) {
  if (!error) return null;
  const e = error instanceof ApiError ? error : null;
  const endpoint = e ? e.endpoint : undefined;
  return (
    <div className="error" role="alert" data-testid="error-banner">
      {onDismiss && (
        <button className="link" onClick={onDismiss} aria-label="Dismiss this error">
          dismiss
        </button>
      )}
      <strong>{e ? e.code : "ERROR"}</strong> {e ? e.message : String(error)}
      {e && e.hint && <span className="hint"> {e.hint}</span>}
      {endpoint && <span className="endpoint">{endpoint}</span>}
    </div>
  );
}
