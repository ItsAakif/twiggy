// SpotlightCard, copied from React Bits (reactbits.dev), classic version at
// commit 1eeb6f1 (the last before the React Bits 2.0 rework). License: MIT +
// Commons Clause, Copyright (c) 2026 David Haz; see LICENSE-note.md here.
//
// Changes from the upstream JSX original:
// - Converted to TSX with typed props.
// - Colors moved into SpotlightCard.css on the app tokens (light surface,
//   hairline border, brand-tint spotlight) instead of the upstream dark theme.
// - The upstream padding: 2rem was removed so consumers own the layout.
// - Mouse tracking is skipped under prefers-reduced-motion, and the CSS drops
//   the glow transition there as well.

import { useRef, type MouseEvent, type ReactNode } from 'react';
import { useMediaQuery } from '../../utils/useMediaQuery';
import './SpotlightCard.css';

export interface SpotlightCardProps {
  children?: ReactNode;
  className?: string;
  spotlightColor?: string;
}

export function SpotlightCard({
  children,
  className = '',
  spotlightColor = 'rgba(252, 128, 25, 0.12)',
}: SpotlightCardProps) {
  const divRef = useRef<HTMLDivElement>(null);
  const reduced = useMediaQuery('(prefers-reduced-motion: reduce)');

  const handleMouseMove = (event: MouseEvent<HTMLDivElement>) => {
    if (reduced) {
      return;
    }
    const node = divRef.current;
    if (!node) {
      return;
    }
    const rect = node.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;
    node.style.setProperty('--mouse-x', `${x}px`);
    node.style.setProperty('--mouse-y', `${y}px`);
    node.style.setProperty('--spotlight-color', spotlightColor);
  };

  return (
    <div
      ref={divRef}
      onMouseMove={handleMouseMove}
      className={`card-spotlight ${className}`.trim()}
    >
      {children}
    </div>
  );
}
