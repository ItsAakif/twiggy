// @vitest-environment jsdom
/* Contract tests for the debounced search plumbing: the value settles only
   after it stops changing for the delay, each request aborts the previous
   in-flight one, a slower response arriving after a newer one is discarded
   (latest wins), and unmounting aborts whatever is in flight. The harness
   wires the hook the same way BrowseView does. */

import { act, createElement, useEffect } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { raceWithSignal, useDebouncedSearch } from './useDebouncedSearch';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

interface HarnessProps {
  value: string;
  delayMs: number;
  onSearch: (debounced: string, signal: AbortSignal) => Promise<string>;
  onResult: (result: string) => void;
}

function Harness({ value, delayMs, onSearch, onResult }: HarnessProps) {
  const { debounced, beginRequest, isStale } = useDebouncedSearch(value, delayMs);
  useEffect(() => {
    const { requestId, signal } = beginRequest();
    onSearch(debounced, signal)
      .then((result) => {
        if (!isStale(requestId) && !signal.aborted) {
          onResult(result);
        }
      })
      .catch(() => {
        // Aborted or failed requests never reach onResult.
      });
  }, [debounced, beginRequest, isStale, onSearch, onResult]);
  return null;
}

interface Deferred<T> {
  promise: Promise<T>;
  resolve: (value: T) => void;
}

function deferred<T>(): Deferred<T> {
  let resolve: (value: T) => void = () => {};
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

let container: HTMLDivElement;
let root: Root;
let mounted = false;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  mounted = false;
});

afterEach(() => {
  if (mounted) {
    act(() => root.unmount());
    mounted = false;
  }
  container.remove();
  vi.useRealTimers();
});

function render(props: HarnessProps): void {
  act(() => {
    root.render(createElement(Harness, props));
  });
  mounted = true;
}

describe('useDebouncedSearch', () => {
  it('issues exactly one search with the final query after the delay', async () => {
    const onSearch = vi.fn((debounced: string) => Promise.resolve(`result:${debounced}`));
    const onResult = vi.fn();
    const props = { delayMs: 300, onSearch, onResult };
    render({ ...props, value: '' });
    expect(onSearch).toHaveBeenCalledTimes(1);
    expect(onSearch.mock.calls[0][0]).toBe('');
    onSearch.mockClear();
    // Type "dosa" with less than the delay between keystrokes.
    for (const typed of ['d', 'do', 'dos', 'dosa']) {
      render({ ...props, value: typed });
      act(() => {
        vi.advanceTimersByTime(50);
      });
    }
    expect(onSearch).not.toHaveBeenCalled();
    await act(async () => {
      vi.advanceTimersByTime(300);
    });
    expect(onSearch).toHaveBeenCalledTimes(1);
    expect(onSearch.mock.calls[0][0]).toBe('dosa');
    expect(onResult).toHaveBeenCalledWith('result:dosa');
  });

  it('discards a slower response that arrives after a newer one', async () => {
    const slow = deferred<string>();
    const fast = deferred<string>();
    const onSearch = vi
      .fn()
      .mockImplementationOnce(() => slow.promise)
      .mockImplementationOnce(() => fast.promise);
    const onResult = vi.fn();
    const props = { delayMs: 300, onSearch, onResult };
    render({ ...props, value: '' });
    render({ ...props, value: 'dosa' });
    await act(async () => {
      vi.advanceTimersByTime(300);
    });
    expect(onSearch).toHaveBeenCalledTimes(2);
    await act(async () => {
      fast.resolve('fast-result');
      await Promise.resolve();
    });
    expect(onResult).toHaveBeenCalledTimes(1);
    expect(onResult).toHaveBeenLastCalledWith('fast-result');
    await act(async () => {
      slow.resolve('slow-result');
      await Promise.resolve();
    });
    expect(onResult).toHaveBeenCalledTimes(1);
  });

  it('aborts the previous request when a new one begins', async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const signals: AbortSignal[] = [];
    const onSearch = vi.fn((_debounced: string, signal: AbortSignal) => {
      signals.push(signal);
      return signals.length === 1 ? first.promise : second.promise;
    });
    const onResult = vi.fn();
    const props = { delayMs: 300, onSearch, onResult };
    render({ ...props, value: '' });
    render({ ...props, value: 'dosa' });
    await act(async () => {
      vi.advanceTimersByTime(300);
    });
    expect(signals).toHaveLength(2);
    expect(signals[0].aborted).toBe(true);
    expect(signals[1].aborted).toBe(false);
  });

  it('aborts the in-flight request on unmount', async () => {
    const pending = deferred<string>();
    const signals: AbortSignal[] = [];
    const onSearch = vi.fn((_debounced: string, signal: AbortSignal) => {
      signals.push(signal);
      return pending.promise;
    });
    const onResult = vi.fn();
    render({ value: '', delayMs: 300, onSearch, onResult });
    expect(signals).toHaveLength(1);
    expect(signals[0].aborted).toBe(false);
    act(() => root.unmount());
    mounted = false;
    expect(signals[0].aborted).toBe(true);
    await act(async () => {
      pending.resolve('late');
      await Promise.resolve();
    });
    expect(onResult).not.toHaveBeenCalled();
  });
});

describe('raceWithSignal', () => {
  it('resolves with the promise value when it settles first', async () => {
    const controller = new AbortController();
    const raced = raceWithSignal(Promise.resolve('value'), controller.signal);
    await expect(raced).resolves.toBe('value');
  });

  it('rejects with AbortError when the signal aborts first', async () => {
    const pending = deferred<string>();
    const controller = new AbortController();
    const raced = raceWithSignal(pending.promise, controller.signal);
    const assertion = expect(raced).rejects.toMatchObject({ name: 'AbortError' });
    controller.abort();
    await assertion;
  });

  it('rejects immediately when the signal is already aborted', async () => {
    const controller = new AbortController();
    controller.abort();
    const raced = raceWithSignal(Promise.resolve('value'), controller.signal);
    await expect(raced).rejects.toMatchObject({ name: 'AbortError' });
  });
});
