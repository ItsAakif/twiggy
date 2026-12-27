// @vitest-environment jsdom
/* Persistence unit tests: the transcript round-trips through sessionStorage,
   transient fields (streaming, streamError) never persist, a bubble left
   pending by an interrupted stream is finalized on restore, malformed storage
   is discarded instead of crashing the app, and clear empties the key. */

import { beforeEach, describe, expect, it } from 'vitest';
import type { ChatState } from './chatReducer';
import { initialChatState } from './chatReducer';
import { clearPersistedChat, loadPersistedChat, savePersistedChat } from './chatPersistence';

const KEY = 'twiggy.chat';

function stateWith(overrides: Partial<ChatState> = {}): ChatState {
  return {
    ...initialChatState,
    sessionId: 's1',
    messages: [
      { id: 'u1', role: 'user', content: 'hi', pending: false },
      { id: 'g1', role: 'genie', content: 'hello', pending: false },
    ],
    suggestions: ['poha', 'idli'],
    ...overrides,
  };
}

beforeEach(() => {
  sessionStorage.clear();
});

describe('chatPersistence', () => {
  it('round-trips the transcript with its server session id', () => {
    savePersistedChat(stateWith());
    const loaded = loadPersistedChat();
    expect(loaded?.sessionId).toBe('s1');
    expect(loaded?.messages).toHaveLength(2);
    expect(loaded?.messages[1].content).toBe('hello');
    expect(loaded?.suggestions).toEqual(['poha', 'idli']);
  });

  it('never persists streaming or streamError and finalizes pending bubbles', () => {
    savePersistedChat(
      stateWith({
        streaming: true,
        streamError: { code: 'x', message: 'y', retryable: true },
        messages: [{ id: 'g1', role: 'genie', content: 'partial', pending: true }],
      }),
    );
    const raw = JSON.parse(sessionStorage.getItem(KEY) ?? '{}');
    expect(raw.streaming).toBeUndefined();
    expect(raw.streamError).toBeUndefined();

    const loaded = loadPersistedChat();
    expect(loaded?.streaming).toBe(false);
    expect(loaded?.streamError).toBeNull();
    expect(loaded?.messages[0].pending).toBe(false);
  });

  it('returns null when storage is empty, corrupt or a different version', () => {
    expect(loadPersistedChat()).toBeNull();
    sessionStorage.setItem(KEY, 'not json');
    expect(loadPersistedChat()).toBeNull();
    sessionStorage.setItem(
      KEY,
      JSON.stringify({ version: 99, messages: [], trace: [], suggestions: [] }),
    );
    expect(loadPersistedChat()).toBeNull();
    sessionStorage.setItem(KEY, JSON.stringify({ version: 1, messages: 'nope' }));
    expect(loadPersistedChat()).toBeNull();
  });

  it('drops malformed messages instead of rendering them', () => {
    sessionStorage.setItem(
      KEY,
      JSON.stringify({
        version: 1,
        sessionId: 's1',
        messages: [
          { id: 'u1', role: 'user', content: 'hi', pending: false },
          { id: 42, role: 'user', content: 'bad id' },
          { id: 'g1', role: 'alien', content: 'bad role' },
          'junk',
        ],
        trace: [],
        suggestions: [],
      }),
    );
    const loaded = loadPersistedChat();
    expect(loaded?.messages).toHaveLength(1);
    expect(loaded?.messages[0].id).toBe('u1');
  });

  it('clears the key', () => {
    savePersistedChat(stateWith());
    clearPersistedChat();
    expect(sessionStorage.getItem(KEY)).toBeNull();
    expect(loadPersistedChat()).toBeNull();
  });
});
