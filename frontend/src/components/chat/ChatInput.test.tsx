// @vitest-environment jsdom
/* ChatInput contract tests: the controlled field and send button keep their
   pins, the mic button renders only where the Web Speech API exists, live
   dictation flows into the draft (replacing the heard portion, appending to
   typed text), manual typing stops recognition, errors surface as an honest
   alert, and unmounting aborts the recognition. SpeechRecognition is mocked
   because jsdom does not implement it. */

import { act, useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ChatInput } from './ChatInput';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

interface FakeResultEvent {
  results: {
    length: number;
    [index: number]: { isFinal: boolean; 0: { transcript: string } };
  };
}

class MockRecognition {
  static instances: MockRecognition[] = [];

  lang = '';
  interimResults = false;
  continuous = false;
  onresult: ((event: FakeResultEvent) => void) | null = null;
  onerror: ((event: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;
  starts = 0;
  stops = 0;
  aborts = 0;

  constructor() {
    MockRecognition.instances.push(this);
  }

  start(): void {
    this.starts += 1;
  }

  stop(): void {
    this.stops += 1;
    this.onend?.();
  }

  abort(): void {
    this.aborts += 1;
  }
}

function fakeResult(transcript: string, isFinal = false): FakeResultEvent {
  return { results: { length: 1, 0: { isFinal, 0: { transcript } } } };
}

function lastInstance(): MockRecognition {
  const instance = MockRecognition.instances[MockRecognition.instances.length - 1];
  expect(instance).toBeDefined();
  return instance;
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  MockRecognition.instances = [];
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

function Harness({ onSend = () => {} }: { onSend?: (text: string) => void }) {
  const [value, setValue] = useState('');
  return <ChatInput value={value} onChange={setValue} onSend={onSend} />;
}

function render(jsx: React.ReactElement): void {
  act(() => {
    root.render(jsx);
  });
}

function micButton(): HTMLButtonElement | null {
  return container.querySelector('button[aria-label*="voice input"]');
}

function input(): HTMLInputElement {
  const el = container.querySelector<HTMLInputElement>('#chat-message');
  expect(el).not.toBeNull();
  return el as HTMLInputElement;
}

function type(text: string): void {
  const el = input();
  const setter = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype,
    'value',
  )?.set;
  act(() => {
    setter?.call(el, text);
    el.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

function clickMic(): void {
  const button = micButton();
  expect(button).not.toBeNull();
  act(() => {
    button?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

describe('ChatInput without the Web Speech API', () => {
  it('keeps the field and send pins and hides the mic', () => {
    render(<Harness />);
    expect(input()).not.toBeNull();
    expect(container.textContent).toContain('Message Genie');
    expect(
      container.querySelector('button[aria-label="Send message"]'),
    ).not.toBeNull();
    expect(micButton()).toBeNull();
  });
});

describe('ChatInput with the Web Speech API', () => {
  beforeEach(() => {
    vi.stubGlobal('SpeechRecognition', MockRecognition);
  });

  it('shows the mic and toggles listening state', () => {
    render(<Harness />);
    const mic = micButton();
    expect(mic).not.toBeNull();
    expect(mic?.getAttribute('aria-label')).toBe('Start voice input');
    expect(mic?.getAttribute('aria-pressed')).toBe('false');
    clickMic();
    expect(lastInstance().starts).toBe(1);
    expect(lastInstance().lang).toBe('en-IN');
    expect(micButton()?.getAttribute('aria-label')).toBe('Stop voice input');
    expect(micButton()?.getAttribute('aria-pressed')).toBe('true');
    clickMic();
    expect(lastInstance().stops).toBe(1);
    expect(micButton()?.getAttribute('aria-label')).toBe('Start voice input');
  });

  it('flows live dictation into the draft, replacing the heard portion', () => {
    render(<Harness />);
    clickMic();
    const instance = lastInstance();
    act(() => {
      instance.onresult?.(fakeResult('biryani'));
    });
    expect(input().value).toBe('biryani');
    act(() => {
      instance.onresult?.(fakeResult('biryani please'));
    });
    expect(input().value).toBe('biryani please');
  });

  it('appends dictation to text that was already typed', () => {
    render(<Harness />);
    type('dosas');
    clickMic();
    act(() => {
      lastInstance().onresult?.(fakeResult('and filter coffee'));
    });
    expect(input().value).toBe('dosas and filter coffee');
  });

  it('stops recognition when the user types manually', () => {
    render(<Harness />);
    clickMic();
    type('typed instead');
    expect(lastInstance().stops).toBe(1);
    expect(input().value).toBe('typed instead');
  });

  it('surfaces microphone errors as an honest alert', () => {
    render(<Harness />);
    clickMic();
    act(() => {
      lastInstance().onerror?.({ error: 'not-allowed' });
    });
    const alert = container.querySelector('[role="alert"]');
    expect(alert).not.toBeNull();
    expect(alert?.textContent).toContain('Microphone access was denied');
    expect(micButton()?.getAttribute('aria-label')).toBe('Start voice input');
  });

  it('sends the spoken query directly when recognition ends naturally', () => {
    const onSend = vi.fn();
    render(<Harness onSend={onSend} />);
    clickMic();
    const instance = lastInstance();
    act(() => {
      instance.onresult?.(fakeResult('biryani', true));
    });
    act(() => {
      instance.onend?.();
    });
    expect(onSend).toHaveBeenCalledWith('biryani');
    expect(input().value).toBe('');
  });

  it('sends typed text combined with the spoken query', () => {
    const onSend = vi.fn();
    render(<Harness onSend={onSend} />);
    type('dosas');
    clickMic();
    const instance = lastInstance();
    act(() => {
      instance.onresult?.(fakeResult('and filter coffee', true));
    });
    act(() => {
      instance.onend?.();
    });
    expect(onSend).toHaveBeenCalledWith('dosas and filter coffee');
  });

  it('does not auto-send when the user stops the mic manually', () => {
    const onSend = vi.fn();
    render(<Harness onSend={onSend} />);
    clickMic();
    const instance = lastInstance();
    act(() => {
      instance.onresult?.(fakeResult('biryani', true));
    });
    clickMic();
    expect(onSend).not.toHaveBeenCalled();
    expect(input().value).toBe('biryani');
  });

  it('does not auto-send after a recognition error', () => {
    const onSend = vi.fn();
    render(<Harness onSend={onSend} />);
    clickMic();
    const instance = lastInstance();
    act(() => {
      instance.onresult?.(fakeResult('biryani', true));
      instance.onerror?.({ error: 'network' });
      instance.onend?.();
    });
    expect(onSend).not.toHaveBeenCalled();
  });

  it('aborts recognition when the input unmounts', () => {
    render(<Harness />);
    clickMic();
    const instance = lastInstance();
    act(() => root.unmount());
    expect(instance.aborts).toBe(1);
    root = createRoot(container);
  });
});
