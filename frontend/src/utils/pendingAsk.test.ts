// @vitest-environment jsdom
/* Pending-ask handoff tests: a landing card stores its exact words, the chat
   view takes them exactly once, and blocked storage degrades silently. */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { setPendingAsk, takePendingAsk } from './pendingAsk';

beforeEach(() => {
  sessionStorage.clear();
});

describe('pending ask handoff', () => {
  it('roundtrips the exact card text and consumes it on take', () => {
    setPendingAsk('A full meal under ₹300');
    expect(takePendingAsk()).toBe('A full meal under ₹300');
    expect(takePendingAsk()).toBeNull();
  });

  it('returns null when nothing is pending', () => {
    expect(takePendingAsk()).toBeNull();
  });

  it('survives blocked storage without throwing', () => {
    const get = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    const remove = vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    expect(() => setPendingAsk('Surprise me')).not.toThrow();
    expect(takePendingAsk()).toBeNull();
    get.mockRestore();
    set.mockRestore();
    remove.mockRestore();
  });
});
