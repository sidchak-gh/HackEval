import { Component } from "react";

/** Shows a short message instead of a blank page if part of the UI crashes. */
export default class ErrorBoundary extends Component {
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error(error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      this.props.fallback ?? (
        <div className="rounded-md bg-danger-soft text-danger text-sm px-3 py-2">
          This part of the page couldn't be shown.{" "}
          <button type="button" className="underline cursor-pointer" onClick={() => window.location.reload()}>
            Reload
          </button>
        </div>
      )
    );
  }
}
