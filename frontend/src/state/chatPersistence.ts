// Chat transcript persistence. The conversation used to live in memory only,
// so any reload (a manual refresh, a dev-server hot reload, a crash) wiped it
// mid-session. Now the transcript rides sessionStorage: it survives every
// reload inside the tab and dies with the tab, and the only in-app way to
// clear it is the New chat button or an explicit logout. The server session_id
// is persisted with it, so a restored conversation continues the same
// server-side session instead of starting a stranger one.
//
// Transient fields never persist: streaming and streamError are normalized on
// restore (a reload mid-stream finalizes the partial bubble instead of leaving
// it pending forever), and every read is validated defensively because storage
// is user-writable.

import type { ChatState } from './chatReducer';

const KEY = 'twiggy.chat';
const VERSION = 1;

type PersistedChat = Omit<ChatState, 'streaming' | 'streamError'> & { version: number };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

export function loadPersistedChat(): ChatState | null {
  let raw: string | null = null;
  try {
    raw = sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
  if (!raw) {
    return null;
  }
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!isRecord(parsed) || parsed.version !== VERSION) {
      return null;
    }
    if (!Array.isArray(parsed.messages) || !Array.isArray(parsed.trace)) {
      return null;
    }
    if (!Array.isArray(parsed.suggestions)) {
      return null;
    }
    const messages = parsed.messages.filter(
      (message): message is Record<string, unknown> =>
        isRecord(message) &&
        typeof message.id === 'string' &&
        (message.role === 'user' || message.role === 'genie') &&
        typeof message.content === 'string',
    );
    // A bubble left pending by an interrupted stream is finalized on restore.
    const restored = {
      ...parsed,
      messages: messages.map((message) => ({ ...message, pending: false })),
      streaming: false,
      streamError: null,
    } as unknown as ChatState;
    return restored;
  } catch {
    return null;
  }
}

export function savePersistedChat(state: ChatState): void {
  const { streaming: _streaming, streamError: _streamError, ...rest } = state;
  const payload: PersistedChat = { ...rest, version: VERSION };
  try {
    sessionStorage.setItem(KEY, JSON.stringify(payload));
  } catch {
    // Storage blocked or full: the conversation stays memory-only for this tab.
  }
}

export function clearPersistedChat(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // Storage blocked: nothing to clear.
  }
}
