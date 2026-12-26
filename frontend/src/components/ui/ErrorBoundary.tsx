import React from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || "An unexpected error occurred while rendering this page.",
    };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error("[TwiggyGenie ErrorBoundary]", error, info.componentStack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
          <div className="tg-card max-w-md p-8 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-rose-50 text-rose-600">
              <AlertTriangle className="h-6 w-6" />
            </div>
            <h1 className="mt-4 text-xl font-bold text-ink">Something went wrong</h1>
            <p className="mt-2 text-sm text-ink-muted">{this.state.message}</p>
            <div className="mt-6 flex flex-wrap justify-center gap-2">
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="tg-btn-primary"
              >
                <RotateCcw className="h-4 w-4" />
                Reload App
              </button>
              <a href="/" className="tg-btn-secondary">
                Go to Overview
              </a>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
