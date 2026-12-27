// @vitest-environment jsdom
/* MessageList tests: agent messages render the mascot avatar (thinking while
   the message is pending, happy once complete), user messages render an
   initial avatar and sit right-aligned, streaming dots show only while a
   message is pending, and suggestion chips render under the latest agent
   message only, sending the exact picked text through onPickSuggestion. */

import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ChatMessage, ToolTraceEntry } from '../../state/chatReducer';
import { MessageList } from './MessageList';

// DishCards reads the cart store for its Add button; these tests pin the list,
// not the cart, so the store is mocked the same way DishCards.test.tsx mocks it.
vi.mock('../../state/cart', () => ({
  useCart: () => ({ addItem: vi.fn() }),
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  // Reduced motion keeps FadeIn on its static branch so the tests assert
  // structure rather than animation frames.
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

async function render(node: ReactElement): Promise<void> {
  await act(async () => {
    root.render(node);
  });
}

function msg(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return { id: 'm1', role: 'genie', content: 'Hello', pending: false, ...overrides };
}

function renderList(
  messages: ChatMessage[],
  overrides: {
    streaming?: boolean;
    suggestions?: string[];
    onPickSuggestion?: (text: string) => void;
    userName?: string | null;
    trace?: ToolTraceEntry[];
  } = {},
): Promise<void> {
  const {
    streaming = false,
    suggestions = [],
    onPickSuggestion = () => {},
    userName = null,
    trace,
  } = overrides;
  return render(
    <MessageList
      messages={messages}
      streaming={streaming}
      suggestions={suggestions}
      onPickSuggestion={onPickSuggestion}
      userName={userName}
      trace={trace}
    />,
  );
}

describe('MessageList avatars', () => {
  it('renders the mascot avatar on agent messages and the initial on user messages', async () => {
    await renderList(
      [
        msg({ id: 'u1', role: 'user', content: 'hi' }),
        msg({ id: 'g1', role: 'genie', content: 'Hello there' }),
      ],
      { userName: 'Asha' },
    );
    const userRow = container.querySelector('.justify-end');
    const agentRow = container.querySelector('.justify-start');
    expect(userRow?.querySelector('svg')).toBeNull();
    expect(userRow?.querySelector('span.rounded-full')?.textContent).toBe('A');
    expect(agentRow?.querySelector('svg')).not.toBeNull();
    expect(agentRow?.textContent).toContain('Hello there');
  });

  it('falls back to the You initial when there is no profile name', async () => {
    await renderList([msg({ id: 'u1', role: 'user', content: 'hi' })]);
    const userRow = container.querySelector('.justify-end');
    expect(userRow?.querySelector('span.rounded-full')?.textContent).toBe('Y');
  });

  it('switches the mascot expression while a message is pending', async () => {
    await renderList([
      msg({ id: 'g1', content: 'Done', pending: false }),
      msg({ id: 'g2', content: 'Typing', pending: true }),
    ]);
    const avatars = container.querySelectorAll('.justify-start svg');
    expect(avatars.length).toBe(2);
    expect(avatars[0].innerHTML).not.toBe(avatars[1].innerHTML);
  });
});

describe('MessageList streaming dots', () => {
  it('shows the dots only while a message is pending', async () => {
    await renderList([msg({ id: 'g1', pending: true })]);
    expect(container.querySelector('[aria-label="Genie is typing"]')).not.toBeNull();
  });

  it('hides the dots once the message completes', async () => {
    await renderList([msg({ id: 'g1', pending: false })]);
    expect(container.querySelector('[aria-label="Genie is typing"]')).toBeNull();
  });
});

describe('MessageList suggestion chips', () => {
  it('renders chips under the latest agent message only', async () => {
    await renderList(
      [
        msg({ id: 'g1', content: 'First question?' }),
        msg({ id: 'u1', role: 'user', content: 'ok' }),
        msg({ id: 'g2', content: 'Later question?' }),
      ],
      { suggestions: ['Alpha', 'Beta'] },
    );
    const agentRows = container.querySelectorAll('.justify-start');
    expect(agentRows.length).toBe(2);
    expect(agentRows[0].querySelector('[aria-label="Suggested replies"]')).toBeNull();
    expect(agentRows[1].querySelector('[aria-label="Suggested replies"]')).not.toBeNull();
  });

  it('sends the exact picked text through onPickSuggestion', async () => {
    const onPickSuggestion = vi.fn();
    await renderList([msg({ id: 'g1', content: 'Pick one?' })], {
      suggestions: ['Alpha', 'Beta'],
      onPickSuggestion,
    });
    const chip = Array.from(container.querySelectorAll('button')).find(
      (button) => button.textContent === 'Alpha',
    );
    if (!chip) {
      throw new Error('missing chip');
    }
    await act(async () => {
      chip.click();
    });
    expect(onPickSuggestion).toHaveBeenCalledWith('Alpha');
  });
});

describe('MessageList dish suggestion cards', () => {
  const dishes = [
    {
      dish_id: 'D1',
      name: 'Mysore Masala Dosa',
      restaurant_name: 'Test Kitchen',
      price_inr: 343,
      veg_type: 'veg' as const,
      spice_level: 2,
    },
  ];

  it('renders the cards under a genie answer that carries dishes', async () => {
    await renderList([msg({ id: 'g1', content: 'Try these', dishes })]);
    const list = container.querySelector('[aria-label="Suggested dishes"]');
    expect(list).not.toBeNull();
    expect(list?.textContent).toContain('Mysore Masala Dosa');
    expect(list?.textContent).toContain('Test Kitchen · ₹343');
  });

  it('renders no cards for a plain answer or a user message', async () => {
    await renderList([
      msg({ id: 'g1', content: 'Hello' }),
      msg({ id: 'u1', role: 'user', content: 'hi', dishes }),
    ]);
    expect(container.querySelector('[aria-label="Suggested dishes"]')).toBeNull();
  });
});

describe('MessageList tool trace position', () => {
  const trace = [
    {
      toolCallId: 'c1',
      name: 'search_restaurants',
      status: 'ok' as const,
      summary: '10 restaurants, 10 dishes',
      durationMs: 120,
      errorCode: null,
      resultBrief: null,
      args: {},
    },
  ];

  it('renders the trace after the last user message, before the answer it produced', async () => {
    await renderList(
      [
        msg({ id: 'u1', role: 'user', content: 'find dosa' }),
        msg({ id: 'g1', content: 'Try the dosa' }),
      ],
      { trace },
    );
    const html = container.innerHTML;
    const userAt = html.indexOf('find dosa');
    const traceAt = html.indexOf('Tool call trace');
    const answerAt = html.indexOf('Try the dosa');
    expect(traceAt).toBeGreaterThan(userAt);
    expect(answerAt).toBeGreaterThan(traceAt);
  });

  it('renders the trace at the bottom while the answer is still streaming', async () => {
    await renderList(
      [
        msg({ id: 'g0', content: 'Earlier answer' }),
        msg({ id: 'u2', role: 'user', content: 'and now pizza' }),
      ],
      { trace },
    );
    const html = container.innerHTML;
    expect(html.indexOf('Tool call trace')).toBeGreaterThan(html.indexOf('and now pizza'));
  });

  it('renders no trace section without trace entries', async () => {
    await renderList([msg({ id: 'u1', role: 'user', content: 'hi' })], { trace: [] });
    expect(container.querySelector('[aria-label="Tool call trace"]')).toBeNull();
  });
});
