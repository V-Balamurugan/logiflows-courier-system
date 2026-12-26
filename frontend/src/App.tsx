import React, { useEffect, useState } from 'react';
import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from './contexts/AuthContext';
import { CompanyProvider } from './contexts/CompanyContext';
import { ThemeProvider } from './contexts/ThemeContext';
import { ErrorBoundary } from './components/ErrorBoundary';
import { AppRoutes } from './routes/AppRoutes';
import { BACKEND_STATUS_EVENT, BackendWakeStatus } from './api/client';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

function ColdStartStatusBanner() {
  const [status, setStatus] = useState<BackendWakeStatus | null>(null);

  useEffect(() => {
    const handler = (event: Event) => {
      const detail = (event as CustomEvent<{ status?: BackendWakeStatus }>).detail;
      if (detail?.status === 'ready') {
        setStatus(null);
      } else if (detail?.status === 'waking' || detail?.status === 'unavailable') {
        setStatus(detail.status);
      }
    };
    window.addEventListener(BACKEND_STATUS_EVENT, handler);
    return () => window.removeEventListener(BACKEND_STATUS_EVENT, handler);
  }, []);

  if (!status) return null;

  const apiBase = import.meta.env.VITE_API_BASE_URL || '';
  const isLocalBackend =
    !apiBase || apiBase.includes('localhost') || apiBase.includes('127.0.0.1');

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-3 right-3 z-50 max-w-sm rounded-xl border border-[#1558C9]/30 bg-[#030407] text-white px-3.5 py-2.5 shadow-lg text-xs flex items-start justify-between gap-3"
    >
      <div>
        <div className="font-semibold text-[#D4FF24]">
          {status === 'waking'
            ? isLocalBackend
              ? 'Connecting to local backend…'
              : 'Waking cloud backend…'
            : 'Backend connection interrupted'}
        </div>
        <p className="text-slate-300 mt-0.5 leading-relaxed">
          {status === 'waking'
            ? isLocalBackend
              ? 'Waiting for local FastAPI server on localhost:8000. Safe reads retry automatically.'
              : 'Free-tier API sleeps after inactivity (up to ~45s cold start). Safe reads retry automatically.'
            : 'Please retry once the server responds. Mutations are not auto-replayed to avoid duplicates.'}
        </p>
      </div>
      <button
        type="button"
        onClick={() => setStatus(null)}
        className="text-slate-400 hover:text-white text-xs font-semibold cursor-pointer"
        aria-label="Dismiss status notice"
      >
        ×
      </button>
    </div>
  );
}

export const App: React.FC = () => {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <AuthProvider>
            <CompanyProvider>
              <ErrorBoundary>
                <ColdStartStatusBanner />
                <AppRoutes />
              </ErrorBoundary>
            </CompanyProvider>
          </AuthProvider>
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  );
};

export default App;
