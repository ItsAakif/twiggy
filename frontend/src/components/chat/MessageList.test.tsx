// @vitest-environment jsdom
/* MessageList tests: agent messages render the mascot avatar (thinking while
   the message is pending, happy once complete), user messages render an
   initial avatar and sit right-aligned, streaming dots show only while a
   message is pending, and suggestion chips render under the latest agent
   message only, sending the exact picked text through onPickSuggestion. */

import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ChatMessage } from '../../state/chatReducer';
import { MessageList } from './MessageList';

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
  } = {},
): Promise<void> {
  const {
    streaming = false,
    suggestions = [],
    onPickSuggestion = () => {},
    userName = null,
  } = overrides;
  return render(
    <MessageList
      messages={messages}
      streaming={streaming}
      suggestions={suggestions}
      onPickSuggestion={onPickSuggestion}
      userName={userName}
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
