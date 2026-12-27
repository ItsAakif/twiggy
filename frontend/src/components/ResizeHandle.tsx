// Draggable divider that resizes a panel. Pointer drag updates the value
// continuously, arrow keys adjust by one step for keyboard users, and the
// value is clamped to [min, max]. Rendered as an accessible separator with a
// grip line that appears on hover and focus. Widths persist through the
// storedWidth/storeWidth helpers (localStorage, guarded for non-browser
// runtimes). direction flips the drag axis for handles on a panel's left edge.

import {
  useRef,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';

export interface ResizeHandleProps {
  value: number;
  min: number;
  max: number;
  step?: number;
  direction?: 1 | -1;
  onChange: (value: number) => void;
  onCommit?: (value: number) => void;
  label: string;
  className?: string;
  style?: CSSProperties;
}

const clampTo = (value: number, min: number, max: number) =>
  Math.min(max, Math.max(min, value));

export function storedWidth(key: string, fallback: number, min: number, max: number): number {
  try {
    if (typeof localStorage === 'undefined') {
      return fallback;
    }
    const stored = Number(localStorage.getItem(key));
    return Number.isFinite(stored) && stored >= min && stored <= max ? stored : fallback;
  } catch {
    return fallback;
  }
}

export function storeWidth(key: string, value: number): void {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(key, String(value));
    }
  } catch {
    // Storage blocked: the width simply does not persist.
  }
}

export function ResizeHandle({
  value,
  min,
  max,
  step = 16,
  direction = 1,
  onChange,
  onCommit,
  label,
  className = '',
  style,
}: ResizeHandleProps) {
  const drag = useRef<{ startX: number; startValue: number } | null>(null);
  const clamp = (next: number) => clampTo(next, min, max);

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    drag.current = { startX: event.clientX, startValue: value };
    const move = (moveEvent: PointerEvent) => {
      if (!drag.current) {
        return;
      }
      const delta = (moveEvent.clientX - drag.current.startX) * direction;
      onChange(clamp(drag.current.startValue + delta));
    };
    const up = (upEvent: PointerEvent) => {
      if (drag.current) {
        const delta = (upEvent.clientX - drag.current.startX) * direction;
        const final = clamp(drag.current.startValue + delta);
        onChange(final);
        onCommit?.(final);
      }
      drag.current = null;
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  const onKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') {
      return;
    }
    event.preventDefault();
    const sign = event.key === 'ArrowRight' ? 1 : -1;
    const next = clamp(value + sign * direction * step);
    onChange(next);
    onCommit?.(next);
  };

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={value}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onKeyDown={onKeyDown}
      style={style}
      className={[
        'absolute top-0 z-30 h-full w-2 cursor-col-resize touch-none select-none',
        'after:absolute after:left-1/2 after:top-0 after:h-full after:w-0.5',
        'after:-translate-x-1/2 after:bg-transparent after:transition-colors',
        'hover:after:bg-[var(--brand)] focus-visible:after:bg-[var(--brand)]',
        'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
        className,
      ].join(' ')}
    />
  );
}
