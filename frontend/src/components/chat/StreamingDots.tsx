// Streaming indicator for the redesign: three dots that pulse while a reply is
// pending. Under prefers-reduced-motion the dots render static; the role and
// label still announce the state, so the meaning never depends on animation.

import { motion } from 'motion/react';
import { useMediaQuery } from '../../utils/useMediaQuery';

export function StreamingDots({ active }: { active: boolean }) {
  const reduced = useMediaQuery('(prefers-reduced-motion: reduce)');
  if (!active) {
    return null;
  }
  return (
    <span
      role="status"
      aria-label="Genie is typing"
      className="inline-flex items-center gap-1 px-1 pt-2"
    >
      {[0, 1, 2].map((dot) => (
        <motion.span
          key={dot}
          className="h-2 w-2 rounded-full bg-[var(--text-muted)]"
          animate={reduced ? undefined : { opacity: [0.3, 1, 0.3] }}
          transition={
            reduced ? undefined : { duration: 1.2, repeat: Infinity, delay: dot * 0.2 }
          }
        />
      ))}
    </span>
  );
}
