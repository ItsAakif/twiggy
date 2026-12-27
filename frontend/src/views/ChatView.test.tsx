// @vitest-environment jsdom
/* ChatView tests, end to end through the real ChatProvider with only the SSE
   transport mocked: bubble alignment by role, streaming dots while a reply is
   pending, the tool trace panel, suggestion chips under the latest agent
   message, and chip-click send parity with typing the same string. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { streamChatTurn, type StreamChatOptions } from '../api/chatStream';
import { AuthProvider } from '../state/auth';
import { CartProvider } from '../state/cart';
import { ChatProvider } from '../state/chat';
import type { ChatStreamEvent } from '../types';
import { ChatView } from './ChatView';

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

function runStart(): ChatStreamEvent {
  return {
    event: 'run.start',
    data: { run_id: 'r1', turn_id: 't1', session_id: 's1', resumed: false, ts: 't' },
  };
}

function runEnd(): ChatStreamEvent {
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

function messageEnd(content: string): ChatStreamEvent {
  return {
    event: 'message.end',
    data: { message_id: 'm1', content, finish_reason: 'stop' },
  };
}

function plainStream(onEvent: (event: ChatStreamEvent) => void, reply: string): void {
  onEvent(runStart());
  onEvent({ event: 'message.delta', data: { message_id: 'm1', seq: 1, delta: reply } });
  onEvent(messageEnd(reply));
  onEvent(runEnd());
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  // Reduced motion keeps FadeIn and StreamingDots on their static branches so
  // the tests assert structure rather than animation frames.
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('prefers-reduced-motion'),
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.clearAllMocks();
});

async function renderView(): Promise<void> {
  await act(async () => {
    root.render(
      <AuthProvider>
        <CartProvider>
          <ChatProvider>
            <ChatView onViewOrders={() => {}} />
          </ChatProvider>
        </CartProvider>
      </AuthProvider>,
    );
  });
}

// The typing path: set the input value the way a user would, let React flush
// the change, then submit the form in a separate act so the handler sees the
// current state.
function setInputValue(text: string): void {
  const input = container.querySelector<HTMLInputElement>('#chat-message');
  if (!input) {
    throw new Error('missing chat input');
  }
  const setter = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype,
    'value',
  )?.set;
  setter?.call(input, text);
  input.dispatchEvent(new Event('input', { bubbles: true }));
}

function submitForm(): void {
  const form = container.querySelector('form');
  if (!form) {
    throw new Error('missing chat form');
  }
  form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
}

async function sendTyped(text: string): Promise<void> {
  await act(async () => {
    setInputValue(text);
  });
  await act(async () => {
    submitForm();
  });
}

function buttonWithText(text: string): HTMLButtonElement {
  const button = Array.from(container.querySelectorAll('button')).find(
    (candidate) => candidate.textContent === text,
  );
  if (!button) {
    throw new Error(`missing button ${text}`);
  }
  return button;
}

describe('ChatView message bubbles', () => {
  it('renders user and agent bubbles with distinct alignment', async () => {
    streamMock.mockImplementation(async ({ onEvent }) => {
      plainStream(onEvent, 'Hello from genie');
    });
    await renderView();
    await sendTyped('hello');
    const userRow = container.querySelector('.justify-end');
    const agentRow = container.querySelector('.justify-start');
    expect(userRow?.textContent).toContain('hello');
    expect(agentRow?.textContent).toContain('Hello from genie');
    // No pending message once the run ended, so no streaming dots.
    expect(container.querySelector('[aria-label="Genie is typing"]')).toBeNull();
  });

  it('shows streaming dots while a reply is still pending', async () => {
    streamMock.mockImplementation(({ onEvent }) => {
      onEvent(runStart());
      onEvent({
        event: 'message.delta',
        data: { message_id: 'm1', seq: 1, delta: 'Still writing' },
      });
      return new Promise<void>(() => {});
    });
    await renderView();
    await sendTyped('hello');
    expect(container.querySelector('[aria-label="Genie is typing"]')).not.toBeNull();
  });
});

describe('ChatView tool trace', () => {
  it('lists tool events in the trace panel', async () => {
    streamMock.mockImplementation(async ({ onEvent }) => {
      onEvent(runStart());
      onEvent({
        event: 'tool.start',
        data: {
          tool_call_id: 'tc1',
          name: 'search_restaurants',
          args: { q: 'dosa' },
          started_at: 't',
        },
      });
      onEvent({
        event: 'tool.end',
        data: {
          tool_call_id: 'tc1',
          name: 'search_restaurants',
          status: 'ok',
          duration_ms: 1200,
          summary: 'Searched 24 restaurants',
        },
      });
      onEvent(messageEnd('Here are the options.'));
      onEvent(runEnd());
    });
    await renderView();
    await sendTyped('find dosa');
    const panel = container.querySelector('[aria-label="Tool call trace"]');
    expect(panel?.textContent).toContain('Searched 24 restaurants');
    expect(panel?.textContent).toContain('done');
  });
});

describe('ChatView suggestion chips', () => {
  const QUESTION = 'Would you like to order from Tadka Junction 29 or Dosa House 41?';

  it('renders chips under the latest agent message', async () => {
    streamMock.mockImplementation(async ({ onEvent }) => {
      onEvent(runStart());
      onEvent(messageEnd(QUESTION));
      onEvent(runEnd());
    });
    await renderView();
    await sendTyped('hungry');
    const agentRow = container.querySelector('.justify-start');
    expect(agentRow?.textContent).toContain('Tadka Junction 29');
    expect(agentRow?.textContent).toContain('Dosa House 41');
    expect(agentRow?.querySelector('[aria-label="Suggested replies"]')).not.toBeNull();
  });

  it('sends a chip pick byte-identical to typing the same string', async () => {
    const bodies: { message: string; session_id?: string }[] = [];
    streamMock.mockImplementationOnce(async ({ onEvent }) => {
      onEvent(runStart());
      onEvent(messageEnd(QUESTION));
      onEvent(runEnd());
    });
    const capture = async (options: StreamChatOptions): Promise<void> => {
      bodies.push({
        message: options.body.message,
        session_id: options.body.session_id,
      });
      plainStream(options.onEvent, 'Got it.');
    };
    streamMock.mockImplementationOnce(capture);
    streamMock.mockImplementationOnce(capture);
    await renderView();
    await sendTyped('hungry');

    // Turn 2: pick the chip.
    await act(async () => {
      buttonWithText('Tadka Junction 29').click();
    });
    // The pick cleared the chips; the plain reply carries no new options.
    expect(container.querySelector('[aria-label="Suggested replies"]')).toBeNull();

    // Turn 3: type the exact same string through the input.
    await sendTyped('Tadka Junction 29');
    expect(bodies).toHaveLength(2);
    expect(bodies[0].message).toBe('Tadka Junction 29');
    expect(bodies[1].message).toBe('Tadka Junction 29');
    expect(bodies[0].session_id).toBe(bodies[1].session_id);
  });
});

describe('ChatView avatars', () => {
  it('renders the mascot avatar on agent messages and an initial on user messages', async () => {
    streamMock.mockImplementation(async ({ onEvent }) => {
      plainStream(onEvent, 'Hello from genie');
    });
    await renderView();
    await sendTyped('hello');
    const userRow = container.querySelector('.justify-end');
    const agentRow = container.querySelector('.justify-start');
    expect(agentRow?.querySelector('svg')).not.toBeNull();
    expect(userRow?.querySelector('svg')).toBeNull();
    // No profile in this test, so the user avatar falls back to the You initial.
    expect(userRow?.querySelector('span.rounded-full')?.textContent).toBe('Y');
  });
});

describe('ChatView flagship send-path parity', () => {
  // Remounts the whole provider tree so each path starts from a fresh session,
  // the same initial state a real first visit has.
  async function remountView(): Promise<void> {
    act(() => root.unmount());
    container.remove();
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
    await renderView();
  }

  function buttonContaining(text: string): HTMLButtonElement {
    const button = Array.from(container.querySelectorAll('button')).find(
      (candidate) => candidate.textContent?.includes(text),
    );
    if (!button) {
      throw new Error(`missing button containing ${text}`);
    }
    return button;
  }

  it('sends identical request bodies from a card, a chip, and typing', async () => {
    const bodies: { message: string; session_id?: string }[] = [];
    streamMock.mockImplementation(async (options) => {
      bodies.push({
        message: options.body.message,
        session_id: options.body.session_id,
      });
      plainStream(options.onEvent, 'Got it.');
    });

    // Path 1: click the surprise suggestion card in the greeting hero.
    await renderView();
    await act(async () => {
      buttonContaining('Surprise me').click();
    });
    expect(bodies).toHaveLength(1);

    // Path 2: click the surprise me quick chip, fresh session.
    await remountView();
    await act(async () => {
      buttonWithText('surprise me').click();
    });
    expect(bodies).toHaveLength(2);

    // Path 3: type the exact same string, fresh session.
    await remountView();
    await sendTyped('surprise me');
    expect(bodies).toHaveLength(3);

    for (const body of bodies) {
      expect(body.message).toBe('surprise me');
    }
    expect(bodies[0].session_id).toBe(bodies[1].session_id);
    expect(bodies[1].session_id).toBe(bodies[2].session_id);
  });
});

describe('ChatView new chat', () => {
  it('clears the transcript and starts a fresh session on the next send', async () => {
    const bodies: { message: string; session_id?: string }[] = [];
    streamMock.mockImplementation(async (options) => {
      bodies.push({
        message: options.body.message,
        session_id: options.body.session_id,
      });
      plainStream(options.onEvent, 'Got it.');
    });
    await renderView();
    await sendTyped('hello');
    expect(bodies[0].session_id).toBeUndefined();
    expect(container.textContent).toContain('Got it.');

    await act(async () => {
      buttonWithText('New chat').click();
    });
    // The transcript is cleared and the greeting hero is back.
    expect(container.textContent).toContain('What are you hungry for?');
    expect(container.textContent).not.toContain('Got it.');

    await sendTyped('hello again');
    expect(bodies).toHaveLength(2);
    expect(bodies[1].message).toBe('hello again');
    // A fresh session: no session_id is sent, exactly like the first send.
    expect(bodies[1].session_id).toBeUndefined();
  });
});
