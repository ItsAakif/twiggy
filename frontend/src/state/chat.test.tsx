// @vitest-environment jsdom
/* Provider-level tests for the chat session: the transcript and session_id must
   survive the chat pane unmounting (a view switch), and the client_turn_id dedupe
   key must be reused on a retry of the same text but fresh for a new message. */

import { act, useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api/http';
import { streamChatTurn } from '../api/chatStream';
import { authApi } from '../api/endpoints';
import type { ChatStreamEvent, ProfileResponse } from '../types';
import { AuthProvider } from './auth';
import { CartProvider } from './cart';
import { ChatProvider, useChat } from './chat';

vi.mock('../api/chatStream', () => ({ streamChatTurn: vi.fn() }));

// Only authApi.me is mocked; every other endpoint stays real. The persistence
// tests reload with a stored token, which is the real reload path: the session
// restores through /me instead of starting anonymous.
vi.mock('../api/endpoints', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/endpoints')>();
  return {
    ...actual,
    authApi: { ...actual.authApi, me: vi.fn() },
  };
});

const streamMock = vi.mocked(streamChatTurn);
const meMock = vi.mocked(authApi.me);

const PROFILE: ProfileResponse = {
  email: null,
  source: 'password',
  display_name: 'Asha',
  phone: null,
  diet: 'veg',
  allergens: [],
  default_budget_inr: null,
  address_line: null,
  city: 'Delhi',
  lat: 28.61,
  lng: 77.21,
  city_resolution: 'manual',
};

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const USAGE = {
  input_tokens: 10,
  output_tokens: 5,
  total_tokens: 15,
  cost_usd: 0.0001,
  model: 'test-model',
  provider: 'test-provider',
};

function happyStream(onEvent: (event: ChatStreamEvent) => void): void {
  onEvent({
    event: 'run.start',
    data: { run_id: 'r1', turn_id: 't1', session_id: 's1', resumed: false, ts: '2026-12-22T10:00:00Z' },
  });
  onEvent({ event: 'message.delta', data: { message_id: 'm1', seq: 1, delta: 'Hello from genie' } });
  onEvent({ event: 'message.end', data: { message_id: 'm1', content: 'Hello from genie', finish_reason: 'stop' } });
  onEvent({
    event: 'run.end',
    data: { run_id: 'r1', turn_id: 't1', finish_reason: 'answered', usage: USAGE, tool_call_count: 0, latency_ms: 10 },
  });
}

let sendFn: ((text: string) => Promise<void>) | null = null;
let resetFn: (() => void) | null = null;

function ChatPane() {
  const { state } = useChat();
  return (
    <div>
      <p data-testid="session">{state.sessionId ?? 'none'}</p>
      <p data-testid="streaming">{String(state.streaming)}</p>
      <p data-testid="finish">{state.finishReason ?? 'none'}</p>
      <p data-testid="live">
        {state.orderStatus ? `${state.orderStatus.order_id}:${state.orderStatus.status}` : 'none'}
      </p>
      <p data-testid="suggestions">{state.suggestions.join('|')}</p>
      {state.messages.map((message) => (
        <p key={message.id} data-testid="msg">
          {message.content}
        </p>
      ))}
      {state.streamError ? <p data-testid="err">{state.streamError.message}</p> : null}
    </div>
  );
}

function Harness() {
  const { send, resetChat } = useChat();
  const [showPane, setShowPane] = useState(true);
  sendFn = send;
  resetFn = resetChat;
  return (
    <div>
      <button data-testid="toggle" onClick={() => setShowPane((current) => !current)}>
        toggle
      </button>
      {showPane ? <ChatPane /> : <p data-testid="other">Other view</p>}
    </div>
  );
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  sendFn = null;
  resetFn = null;
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  sessionStorage.clear();
  localStorage.clear();
  vi.clearAllMocks();
});

async function renderApp(): Promise<void> {
  await act(async () => {
    root.render(
      <AuthProvider>
        <CartProvider>
          <ChatProvider>
            <Harness />
          </ChatProvider>
        </CartProvider>
      </AuthProvider>,
    );
  });
}

function click(testId: string): void {
  const element = container.querySelector(`[data-testid="${testId}"]`);
  if (!(element instanceof HTMLElement)) {
    throw new Error(`missing element ${testId}`);
  }
  element.click();
}

function text(testId: string): string {
  const element = container.querySelector(`[data-testid="${testId}"]`);
  return element ? (element.textContent ?? '') : '';
}

describe('ChatProvider session persistence', () => {
  it('keeps the transcript and session_id when the chat pane unmounts and remounts', async () => {
    streamMock.mockImplementation(async ({ onEvent }) => {
      happyStream(onEvent);
    });
    await renderApp();

    await act(async () => {
      await sendFn?.('hello');
    });
    expect(container.textContent).toContain('Hello from genie');
    expect(container.textContent).toContain('s1');

    // Simulate a view switch: the pane unmounts, then mounts again.
    await act(async () => {
      click('toggle');
    });
    expect(container.textContent).toContain('Other view');
    expect(container.textContent).not.toContain('Hello from genie');

    await act(async () => {
      click('toggle');
    });
    expect(container.textContent).toContain('Hello from genie');
    expect(container.textContent).toContain('s1');
  });
});

describe('ChatProvider client_turn_id dedupe', () => {
  it('reuses the turn id on a retry of the same text and mints a new one for a new message', async () => {
    streamMock
      .mockRejectedValueOnce(new ApiError('network_error', 'Could not reach Genie.', 0))
      .mockImplementation(async ({ onEvent }) => {
        happyStream(onEvent);
      });
    await renderApp();

    await act(async () => {
      await sendFn?.('hello');
    });
    expect(container.textContent).toContain('Could not reach Genie.');
    const firstId = (streamMock.mock.calls[0][0] as { body: { client_turn_id: string } }).body
      .client_turn_id;

    // Same text after a turn that never completed: a retry, same dedupe key.
    await act(async () => {
      await sendFn?.('hello');
    });
    const secondId = (streamMock.mock.calls[1][0] as { body: { client_turn_id: string } }).body
      .client_turn_id;
    expect(secondId).toBe(firstId);

    // A genuinely new message gets a fresh id.
    await act(async () => {
      await sendFn?.('bye');
    });
    const thirdId = (streamMock.mock.calls[2][0] as { body: { client_turn_id: string } }).body
      .client_turn_id;
    expect(thirdId).not.toBe(firstId);

    // The previous turn completed, so repeating the old text is new, not a retry.
    await act(async () => {
      await sendFn?.('hello');
    });
    const fourthId = (streamMock.mock.calls[3][0] as { body: { client_turn_id: string } }).body
      .client_turn_id;
    expect(fourthId).not.toBe(firstId);
  });
});

describe('ChatProvider overlapping streams (order-watch window)', () => {
  it('keeps the newer turn streaming when the older stream closes last, and still reads its late frames', async () => {
    type OnEvent = (event: ChatStreamEvent) => void;
    const captured: { a?: OnEvent; b?: OnEvent } = {};
    let resolveA: () => void = () => {};
    let resolveB: () => void = () => {};
    const pendingA = new Promise<void>((res) => {
      resolveA = res;
    });
    const pendingB = new Promise<void>((res) => {
      resolveB = res;
    });

    // Turn A places the order, ends its run, then stays open for the watch window.
    streamMock
      .mockImplementationOnce(({ onEvent }) => {
        captured.a = onEvent;
        onEvent({
          event: 'run.start',
          data: { run_id: 'rA', turn_id: 'tA', session_id: 's1', resumed: false, ts: 't' },
        });
        onEvent({
          event: 'order.placed',
          data: {
            order_id: 'o1',
            status: 'PLACED',
            total_inr: 686,
            currency: 'INR',
            eta_minutes: 30,
            estimated_delivery_at: '2026-12-22T10:35:00Z',
            restaurant_name: 'Meghana Foods',
            tracking_url: null,
          },
        });
        onEvent({
          event: 'run.end',
          data: { run_id: 'rA', turn_id: 'tA', finish_reason: 'order_placed', usage: USAGE, tool_call_count: 1, latency_ms: 10 },
        });
        return pendingA;
      })
      // Turn B starts while A's response is still open.
      .mockImplementationOnce(({ onEvent }) => {
        captured.b = onEvent;
        onEvent({
          event: 'run.start',
          data: { run_id: 'rB', turn_id: 'tB', session_id: 's1', resumed: false, ts: 't' },
        });
        return pendingB;
      });

    await renderApp();

    let promiseA: Promise<void> | undefined;
    await act(async () => {
      promiseA = sendFn?.('place my order');
      await Promise.resolve();
    });
    expect(text('streaming')).toBe('false');
    expect(text('finish')).toBe('order_placed');

    let promiseB: Promise<void> | undefined;
    await act(async () => {
      promiseB = sendFn?.('where is my order');
      await Promise.resolve();
    });
    expect(text('streaming')).toBe('true');
    expect(text('finish')).toBe('none');

    // The older stream hits EOF last, while B is genuinely streaming. Its close
    // must not clear B's streaming state or plant an early-close error.
    await act(async () => {
      resolveA();
      await promiseA;
    });
    expect(text('streaming')).toBe('true');
    expect(text('finish')).toBe('none');
    expect(container.textContent).not.toContain('stopped early');

    // The superseded stream is never aborted: its late order.status frame lands.
    await act(async () => {
      captured.a?.({
        event: 'order.status',
        data: { order_id: 'o1', status: 'OUT_FOR_DELIVERY', at: 't', eta_minutes_remaining: 12, is_terminal: false },
      });
    });
    expect(text('live')).toBe('o1:OUT_FOR_DELIVERY');
    expect(text('streaming')).toBe('true');

    // B finishes normally and its own close is honored.
    await act(async () => {
      captured.b?.({
        event: 'run.end',
        data: { run_id: 'rB', turn_id: 'tB', finish_reason: 'answered', usage: USAGE, tool_call_count: 0, latency_ms: 5 },
      });
      resolveB();
      await promiseB;
    });
    expect(text('streaming')).toBe('false');
    expect(text('finish')).toBe('answered');
    expect(container.textContent).not.toContain('stopped early');
  });
});

describe('ChatProvider suggestion chips', () => {
  function runStartEvent(): ChatStreamEvent {
    return {
      event: 'run.start',
      data: { run_id: 'r1', turn_id: 't1', session_id: 's1', resumed: false, ts: 't' },
    };
  }

  function runEndEvent(): ChatStreamEvent {
    return {
      event: 'run.end',
      data: {
        run_id: 'r1',
        turn_id: 't1',
        finish_reason: 'answered',
        usage: USAGE,
        tool_call_count: 0,
        latency_ms: 10,
      },
    };
  }

  it('never derives suggestions from streaming deltas alone', async () => {
    streamMock.mockImplementation(async ({ onEvent }) => {
      onEvent(runStartEvent());
      onEvent({
        event: 'message.delta',
        data: { message_id: 'm1', seq: 1, delta: 'Kya loge, poha ya idli?' },
      });
      onEvent(runEndEvent());
    });
    await renderApp();
    await act(async () => {
      await sendFn?.('hello');
    });
    expect(text('suggestions')).toBe('');
  });

  it('sets suggestions from the final message text and clears them on the next send', async () => {
    streamMock.mockImplementationOnce(async ({ onEvent }) => {
      onEvent(runStartEvent());
      onEvent({
        event: 'message.end',
        data: { message_id: 'm1', content: 'Kya loge, poha ya idli?', finish_reason: 'stop' },
      });
      onEvent(runEndEvent());
    });
    await renderApp();
    await act(async () => {
      await sendFn?.('hello');
    });
    expect(text('suggestions')).toBe('poha|idli');

    // The next user send clears the chips immediately, before any new frame.
    streamMock.mockImplementationOnce(async () => {});
    await act(async () => {
      await sendFn?.('poha');
    });
    expect(text('suggestions')).toBe('');
  });
});

describe('ChatProvider transcript persistence across reloads', () => {
  // A reload happens with the token still stored, so the session restores
  // through /me and the anonymous reset never fires.
  beforeEach(() => {
    localStorage.setItem('twiggy.token', 'jwt-1');
    meMock.mockResolvedValue(PROFILE);
  });

  async function remountApp(): Promise<void> {
    act(() => root.unmount());
    root = createRoot(container);
    await renderApp();
  }

  it('restores the transcript and session id when the app remounts', async () => {
    streamMock.mockImplementation(async ({ onEvent }) => {
      happyStream(onEvent);
    });
    await renderApp();
    await act(async () => {
      await sendFn?.('hello');
    });
    expect(text('session')).toBe('s1');
    expect(container.querySelectorAll('[data-testid="msg"]')).toHaveLength(2);

    // A reload remounts the whole tree; the transcript must survive it.
    await remountApp();
    expect(text('session')).toBe('s1');
    const messages = Array.from(container.querySelectorAll('[data-testid="msg"]')).map(
      (element) => element.textContent,
    );
    expect(messages).toEqual(['hello', 'Hello from genie']);
  });

  it('clears the persisted transcript only when the user asks for a new chat', async () => {
    streamMock.mockImplementation(async ({ onEvent }) => {
      happyStream(onEvent);
    });
    await renderApp();
    await act(async () => {
      await sendFn?.('hello');
    });
    expect(sessionStorage.getItem('twiggy.chat')).not.toBeNull();

    await act(async () => {
      resetFn?.();
    });
    expect(sessionStorage.getItem('twiggy.chat')).toBeNull();
    expect(container.querySelectorAll('[data-testid="msg"]')).toHaveLength(0);

    await remountApp();
    expect(container.querySelectorAll('[data-testid="msg"]')).toHaveLength(0);
    expect(text('session')).toBe('none');
  });
});
