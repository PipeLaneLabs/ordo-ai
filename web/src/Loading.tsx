import { ArrowLeft } from "lucide-react";

/** Shown until the first answer arrives, or instead of it. */
export const Loading = ({
  what,
  error,
  back,
}: {
  what: string;
  error: string | null;
  back: () => void;
}) => (
  <main className="loading">
    {error ? (
      <>
        <p className="error" role="alert">
          {error}
        </p>
        <button className="ghost" onClick={back}>
          <ArrowLeft /> Back
        </button>
      </>
    ) : (
      <span className="shimmer">Loading {what}</span>
    )}
  </main>
);
