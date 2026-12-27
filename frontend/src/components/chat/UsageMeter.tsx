// Sidebar usage meter: the React Bits ContextMeter wired to real numbers.
// The conversation token totals come from the usage events the backend already
// streams over SSE (accumulated in the chat reducer), shown against the
// gemini-3.5-flash-lite context window. The caption under the meter carries
// the plan labels from the public /api/health endpoint; if the health call
// fails the meter still renders and only the caption is omitted.

import { useEffect, useState } from 'react';
import { systemApi } from '../../api/endpoints';
import { useChat } from '../../state/chat';
import type { HealthResponse } from '../../types';
import ContextMeter from '../bits/ContextMeter';

// gemini-3.5-flash-lite context window: 1,048,576 tokens per the provider
// model specifications (Dec 2026). One constant, one place to correct it.
const CONTEXT_WINDOW_TOKENS = 1048576;

export function UsageMeter() {
  const { state } = useChat();
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    let cancelled = false;
    systemApi
      .health()
      .then((response) => {
        if (!cancelled) setHealth(response);
      })
      .catch(() => {
        // Offline or degraded: the meter keeps working, the caption stays hidden.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="flex flex-col gap-1">
      <ContextMeter
        title="Context window"
        limit={CONTEXT_WINDOW_TOKENS}
        segments={32}
        width={208}
        radius={14}
        duration={300}
        surfaceColor="var(--color-surface-brand-tint)"
        color="var(--color-ink)"
        items={[
          { label: 'Input', tokens: state.usageTotal.input, color: '#FC8019' },
          { label: 'Output', tokens: state.usageTotal.output, color: '#B84E00' },
        ]}
      />
      {health ? (
        <p
          className="text-center text-[10px] leading-tight text-[var(--text-muted)]"
          title={health.llm_model}
        >
          {health.llm_key_plan} tier · {health.llm_daily_free_cap} AI calls/day
        </p>
      ) : null}
    </div>
  );
}
