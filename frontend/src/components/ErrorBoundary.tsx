import React from 'react';

interface ErrorBoundaryState {
  hasError: boolean;
}

export class ErrorBoundary extends React.Component<React.PropsWithChildren, ErrorBoundaryState> {
  constructor(props: React.PropsWithChildren) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    if (import.meta.env.DEV) {
      console.error('UI ErrorBoundary caught error:', error, info.componentStack);
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen flex items-center justify-center bg-[#030407] text-white p-6">
          <div className="max-w-md w-full rounded-2xl border border-slate-800 bg-slate-950 p-6 space-y-4 text-center">
            <span className="inline-block px-3 py-1 rounded-full text-[11px] font-mono font-bold bg-[#D4FF24] text-[#030407]">
              LOGIFLOWS OPERATIONS RECOVERY
            </span>
            <h1 className="text-lg font-bold">Something went wrong loading this view</h1>
            <p className="text-xs text-slate-300">
              Your shipment records remain safely stored on the server. Reload the workspace to continue.
            </p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="px-4 py-2 rounded-xl bg-[#1558C9] hover:bg-blue-600 text-white text-xs font-semibold cursor-pointer"
            >
              Reload Workspace
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
