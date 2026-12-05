import { ErrorBanner } from "./ErrorBanner";

/** What a running or failed call looks like: the seconds so far, or the API's structured error. */
export function RunStatus(p: { busy: boolean; seconds: number; error: unknown; what: string; onDismiss: () => void }) {
  return (
    <>
      {p.busy && (
        <p className="running" role="status" aria-live="polite" data-testid="running">
          {p.what} is running ({p.seconds} s). It can take up to a minute; the answer is the model's, not a fact.
        </p>
      )}
      <ErrorBanner error={p.error} onDismiss={p.onDismiss} />
    </>
  );
}
