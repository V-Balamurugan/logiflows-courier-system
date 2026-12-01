import { useEffect, useRef, useState, useCallback } from 'react';
import { routeApi } from '../api';

export type StreamStatus = 'CONNECTING' | 'LIVE' | 'RECONNECTING' | 'OFFLINE';

export interface UseEventStreamOptions {
  enabled?: boolean;
  useStreamToken?: boolean;
  onMessage?: (event: { type: string; [key: string]: any }) => void;
  onError?: (error: any) => void;
  fallbackPollingIntervalMs?: number;
  onPollFallback?: () => Promise<void>;
}

export interface UseEventStreamResult {
  status: StreamStatus;
  lastEvent: { type: string; [key: string]: any } | null;
  reconnectCount: number;
  reconnect: () => void;
}

export function useEventStream(
  urlOrEndpoint: string,
  options: UseEventStreamOptions = {}
): UseEventStreamResult {
  const {
    enabled = true,
    useStreamToken = false,
    onMessage,
    onError,
    fallbackPollingIntervalMs = 15000,
    onPollFallback,
  } = options;

  const [status, setStatus] = useState<StreamStatus>('CONNECTING');
  const [lastEvent, setLastEvent] = useState<{ type: string; [key: string]: any } | null>(null);
  const [reconnectCount, setReconnectCount] = useState<number>(0);

  const eventSourceRef = useRef<EventSource | null>(null);
  const reconnectTimeoutRef = useRef<any>(null);
  const pollingIntervalRef = useRef<any>(null);
  const attemptsRef = useRef<number>(0);
  const unmountedRef = useRef<boolean>(false);

  const cleanup = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }
    if (pollingIntervalRef.current) {
      clearInterval(pollingIntervalRef.current);
      pollingIntervalRef.current = null;
    }
  }, []);

  const connect = useCallback(async () => {
    if (!enabled || unmountedRef.current) return;
    cleanup();

    setStatus(attemptsRef.current === 0 ? 'CONNECTING' : 'RECONNECTING');

    let fullUrl = urlOrEndpoint;
    const baseUrl = import.meta.env.VITE_API_URL || '/api/v1';

    if (!fullUrl.startsWith('http') && !fullUrl.startsWith('/api')) {
      fullUrl = `${baseUrl}${fullUrl.startsWith('/') ? '' : '/'}${fullUrl}`;
    }

    try {
      if (useStreamToken) {
        try {
          const tokenRes = await routeApi.getStreamToken();
          if (tokenRes?.token) {
            const separator = fullUrl.includes('?') ? '&' : '?';
            fullUrl = `${fullUrl}${separator}token=${encodeURIComponent(tokenRes.token)}`;
          }
        } catch (tokenErr) {
          console.warn('[useEventStream] Stream token acquisition fallback:', tokenErr);
          const storedToken = localStorage.getItem('logiflows_token');
          if (storedToken) {
            const separator = fullUrl.includes('?') ? '&' : '?';
            fullUrl = `${fullUrl}${separator}token=${encodeURIComponent(storedToken)}`;
          }
        }
      } else {
        const storedToken = localStorage.getItem('logiflows_token');
        if (storedToken) {
          const separator = fullUrl.includes('?') ? '&' : '?';
          fullUrl = `${fullUrl}${separator}token=${encodeURIComponent(storedToken)}`;
        }
      }

      if (unmountedRef.current) return;

      const es = new EventSource(fullUrl);
      eventSourceRef.current = es;

      es.onopen = () => {
        if (unmountedRef.current) return;
        setStatus('LIVE');
        attemptsRef.current = 0;
        if (pollingIntervalRef.current) {
          clearInterval(pollingIntervalRef.current);
          pollingIntervalRef.current = null;
        }
      };

      es.onmessage = (event) => {
        if (unmountedRef.current) return;
        if (!event.data || event.data === ': keep-alive' || event.data === 'ping') return;
        try {
          const parsed = JSON.parse(event.data);
          setLastEvent(parsed);
          onMessage?.(parsed);
        } catch (parseErr) {
          console.warn('[useEventStream] JSON parse error on stream payload:', parseErr);
        }
      };

      es.onerror = (err) => {
        if (unmountedRef.current) return;
        es.close();
        eventSourceRef.current = null;
        onError?.(err);

        attemptsRef.current += 1;
        setReconnectCount((c) => c + 1);

        if (attemptsRef.current > 5) {
          setStatus('OFFLINE');
          // Start fallback polling if available
          if (onPollFallback && !pollingIntervalRef.current) {
            onPollFallback();
            pollingIntervalRef.current = setInterval(() => {
              onPollFallback();
            }, fallbackPollingIntervalMs);
          }
        } else {
          setStatus('RECONNECTING');
        }

        // Exponential backoff with jitter: min(30s, 1s * 2^(attempts-1)) + jitter
        const backoffMs = Math.min(30000, 1000 * Math.pow(2, Math.min(attemptsRef.current - 1, 5))) + Math.random() * 500;
        reconnectTimeoutRef.current = setTimeout(() => {
          connect();
        }, backoffMs);
      };
    } catch (err) {
      if (unmountedRef.current) return;
      setStatus('OFFLINE');
      onError?.(err);
      if (onPollFallback && !pollingIntervalRef.current) {
        onPollFallback();
        pollingIntervalRef.current = setInterval(() => {
          onPollFallback();
        }, fallbackPollingIntervalMs);
      }
    }
  }, [enabled, urlOrEndpoint, useStreamToken, onMessage, onError, cleanup, fallbackPollingIntervalMs, onPollFallback]);

  const reconnect = useCallback(() => {
    attemptsRef.current = 0;
    connect();
  }, [connect]);

  useEffect(() => {
    unmountedRef.current = false;
    if (enabled) {
      connect();
    }
    return () => {
      unmountedRef.current = true;
      cleanup();
    };
  }, [enabled, urlOrEndpoint, connect, cleanup]);

  return {
    status,
    lastEvent,
    reconnectCount,
    reconnect,
  };
}
