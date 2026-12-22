// @vitest-environment jsdom
/* Provider-level tests for the chat session: the transcript and session_id must
   survive the chat pane unmounting (a view switch), and the client_turn_id dedupe
   key must be reused on a retry of the same text but fresh for a new message. */

import { act, useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api/http';
import { streamChatTurn } from '../api/chatStream';
import type { ChatStreamEvent } from '../types';
import { AuthProvider } from './auth';
import { CartProvider } from './cart';
import { ChatProvider, useChat } from './chat';

vi.mock('../api/chatStream', () => ({ streamChatTurn: vi.fn() }));

const streamMock = vi.mocked(streamChatTurn);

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

function ChatPane() {
  const { state } = useChat();
  return (
    <div>
      <p data-testid="session">{state.sessionId ?? 'none'}</p>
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
  const { send } = useChat();
  const [showPane, setShowPane] = useState(true);
  sendFn = send;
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
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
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
