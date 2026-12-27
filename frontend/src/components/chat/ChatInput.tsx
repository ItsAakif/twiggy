// Anchored chat input for the flagship chat view: a rounded field with an
// icon send button, at the bottom of the chat column. Controlled, so the view
// owns the draft and can clear it on send. Enter submits through the form, as
// before; the field keeps the #chat-message id and the Message Genie label
// that the view tests pin. The send button carries an accessible label because
// it is icon-only.

import { Button, Input } from '../primitives';

export interface ChatInputProps {
  value: string;
  onChange: (value: string) => void;
  onSend: (text: string) => void;
  disabled?: boolean;
  placeholder?: string;
}

export function ChatInput({
  value,
  onChange,
  onSend,
  disabled = false,
  placeholder,
}: ChatInputProps) {
  function submit(): void {
    const text = value.trim();
    if (!text || disabled) {
      return;
    }
    onSend(text);
  }

  return (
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
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        disabled={disabled}
        autoComplete="off"
      />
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
  );
}
