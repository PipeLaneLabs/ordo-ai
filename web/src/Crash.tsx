import { Component, type ReactNode } from "react";

/** Says what went wrong in the page itself, which would otherwise turn blank. */
export class Crash extends Component<{ children: ReactNode }, { error: Error | null }> {
  override state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  override render() {
    if (!this.state.error) return this.props.children;
    return (
      <main className="loading">
        <h1>This page stopped working</h1>
        <p className="error" role="alert">
          {this.state.error.message}
        </p>
        <p className="hint">Your runs are safe on the server.</p>
        <button className="primary" onClick={() => window.location.reload()}>
          Load it again
        </button>
      </main>
    );
  }
}
