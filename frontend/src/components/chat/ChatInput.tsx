// Anchored chat input for the flagship chat view: a rounded field with an
// icon send button, at the bottom of the chat column. Controlled, so the view
// owns the draft and can clear it on send. Enter submits through the form, as
// before; the field keeps the #chat-message id and the Message Genie label
// that the view tests pin. The send button carries an accessible label
// because it is icon-only. Voice input uses the Web Speech API through
// useSpeechToText: the mic button renders only where the API exists, live
// dictation flows into the same controlled draft (appended to any text
// already typed), and when recognition ends naturally the spoken query is
// SENT directly - no send click needed. Manually stopping (mic again, typing)
// or an error leaves the text in the box for editing instead, and failures
// surface as an honest alert instead of failing silently.

import { useRef } from 'react';
import { Button, Input } from '../primitives';
import { useSpeechToText } from './useSpeechToText';

export interface ChatInputProps {
  value: string;
  onChange: (value: string) => void;
  onSend: (text: string) => void;
  disabled?: boolean;
  placeholder?: string;
}

function MicIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
      <rect
        x="6.75"
        y="1.5"
        width="4.5"
        height="8"
        rx="2.25"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
      />
      <path
        d="M4 8.5a5 5 0 0 0 10 0"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
      <path
        d="M9 13.5v3"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function ChatInput({
  value,
  onChange,
  onSend,
  disabled = false,
  placeholder,
}: ChatInputProps) {
  const baseRef = useRef('');
  const compose = (text: string): string => {
    const base = baseRef.current.replace(/\s+$/, '');
    const heard = text.replace(/^\s+/, '');
    return base ? `${base} ${heard}` : heard;
  };
  const speech = useSpeechToText(
    (text) => onChange(compose(text)),
    (spoken) => {
      // Recognition ended naturally after a final result: send the spoken
      // query directly and clear the composer.
      const query = compose(spoken).trim();
      if (query && !disabled) {
        onSend(query);
        onChange('');
      }
    },
  );

  function submit(): void {
    const text = value.trim();
    if (!text || disabled) {
      return;
    }
    onSend(text);
  }

  function toggleMic(): void {
    if (!speech.listening) {
      // Capture the draft so interim results replace the heard portion
      // instead of appending to it on every event.
      baseRef.current = value;
    }
    speech.toggle();
  }

  return (
    <div className="flex flex-col gap-1">
      <form
        className="flex items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <label className="sr-only" htmlFor="chat-message">
          Message Genie
        </label>
        <Input
          id="chat-message"
          className="flex-1 rounded-[var(--radius-full)]"
          value={value}
          onChange={(event) => {
            if (speech.listening) {
              speech.stop();
            }
            onChange(event.target.value);
          }}
          placeholder={placeholder}
          disabled={disabled}
          autoComplete="off"
        />
        {speech.supported ? (
          <Button
            type="button"
            variant={speech.listening ? 'primary' : 'secondary'}
            className={[
              'rounded-[var(--radius-full)] px-3',
              speech.listening ? 'animate-pulse' : '',
            ].join(' ')}
            onClick={toggleMic}
            disabled={disabled}
            aria-label={
              speech.listening ? 'Stop voice input' : 'Start voice input'
            }
            aria-pressed={speech.listening}
          >
            <MicIcon />
          </Button>
        ) : null}
        <Button
          type="submit"
          variant="primary"
          className="rounded-[var(--radius-full)] px-4"
          disabled={disabled || value.trim() === ''}
          aria-label="Send message"
        >
          <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
            <path
              d="M2 9 L16 2.5 L11.5 15.5 L8.6 10.4 Z"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinejoin="round"
            />
            <path
              d="M8.6 10.4 L16 2.5"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
            />
          </svg>
        </Button>
      </form>
      {speech.error ? (
        <p role="alert" className="text-xs text-[var(--color-allergen)]">
          {speech.error}
        </p>
      ) : null}
    </div>
  );
}
