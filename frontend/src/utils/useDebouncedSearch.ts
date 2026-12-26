// Debounced search plumbing for browse-style screens. The hook owns three
// concerns so views cannot get them wrong independently: the value settles
// only after it stops changing for delayMs, every request aborts the previous
// in-flight one through a fresh AbortController, and a monotonically increasing
// request id lets late responses be discarded (latest wins). Unmounting aborts
// whatever is in flight.

import { useCallback, useEffect, useRef, useState } from 'react';

export interface SearchRequest {
  requestId: number;
  signal: AbortSignal;
}

export interface DebouncedSearchState {
  debounced: string;
  beginRequest: () => SearchRequest;
  isStale: (requestId: number) => boolean;
}

export function useDebouncedSearch(
  value: string,
  delayMs: number,
): DebouncedSearchState {
  const [debounced, setDebounced] = useState(value);
  const requestIdRef = useRef(0);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);

  const beginRequest = useCallback((): SearchRequest => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    requestIdRef.current += 1;
    return { requestId: requestIdRef.current, signal: controller.signal };
  }, []);

  const isStale = useCallback(
    (requestId: number): boolean => requestIdRef.current !== requestId,
    [],
  );

  useEffect(() => {
    return () => controllerRef.current?.abort();
  }, []);

  return { debounced, beginRequest, isStale };
}

// The catalog endpoints keep their signatures (no signal parameter), so the
// abort reaches the caller as a promise race: the underlying request may finish
// in the background, but the raced promise rejects the moment the signal
// aborts, and the latest-wins guard discards the late result anyway.
export function raceWithSignal<T>(promise: Promise<T>, signal: AbortSignal): Promise<T> {
  if (signal.aborted) {
    return Promise.reject(new DOMException('The request was aborted.', 'AbortError'));
  }
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => {
      reject(new DOMException('The request was aborted.', 'AbortError'));
    };
    signal.addEventListener('abort', onAbort, { once: true });
    promise.then(
      (result) => {
        signal.removeEventListener('abort', onAbort);
        resolve(result);
      },
      (cause: unknown) => {
        signal.removeEventListener('abort', onAbort);
        reject(cause);
      },
    );
  });
}
