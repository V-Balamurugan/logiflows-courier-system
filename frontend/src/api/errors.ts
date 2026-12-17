/** Shared frontend error contract and message formatter aligned with FastAPI `ErrorResponse`. */

export interface ApiErrorShape {
  detail?: unknown;
  error_code?: string;
  request_id?: string;
  errors?: unknown[];
}

export function getApiErrorCode(err: unknown): string | null {
  const data = (err as any)?.response?.data as ApiErrorShape | undefined;
  return typeof data?.error_code === 'string' ? data.error_code : null;
}

export function formatApiError(err: unknown, fallback: string): string {
  const data = (err as any)?.response?.data as ApiErrorShape | undefined;
  const detail = data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object') {
          const loc = Array.isArray((item as any).loc)
            ? (item as any).loc.filter((seg: any) => seg !== 'body').join('.')
            : '';
          const msg = (item as any).msg || (item as any).message || JSON.stringify(item);
          return loc ? `${loc}: ${msg}` : String(msg);
        }
        return String(item);
      })
      .filter(Boolean);
    if (msgs.length > 0) return msgs.join('; ');
  }
  if (detail && typeof detail === 'object') {
    const msg = (detail as any).message || (detail as any).msg;
    if (typeof msg === 'string' && msg.trim()) return msg;
  }
  const message = (err as any)?.message;
  if (typeof message === 'string' && message.trim() && !message.startsWith('Request failed')) {
    return message;
  }
  return fallback;
}
