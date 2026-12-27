// Sidebar usage meter: the React Bits ContextMeter wired to the deployment's
// own daily call tally. The numbers come from the public /api/health answer
// (llm_calls_today against llm_daily_free_cap, counted server-side in
// llm_daily_calls so a restart keeps them), refreshed on mount and every
// minute. When no honest number is available the meter renders nothing rather
// than inventing one.

import { useEffect, useState } from 'react';
import { systemApi } from '../../api/endpoints';
import type { HealthResponse } from '../../types';
import ContextMeter from '../bits/ContextMeter';

const REFRESH_MS = 60_000;

export function UsageMeter() {
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      systemApi
        .health()
        .then((response) => {
          if (!cancelled) setHealth(response);
        })
        .catch(() => {
          // Offline or degraded: keep the last good answer, render nothing new.
        });
    };
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  const calls = health?.llm_calls_today;
  const cap = health?.llm_daily_free_cap;
  if (!health || typeof calls !== 'number' || typeof cap !== 'number' || cap <= 0) {
    return null;
  }
  const left = Math.max(0, cap - calls);

  return (
    <div className="flex flex-col gap-1">
      <ContextMeter
        title="Daily AI calls"
        limit={cap}
        unit="calls"
        segments={32}
        width={208}
        radius={14}
        duration={300}
        surfaceColor="var(--color-surface-brand-tint)"
        color="var(--color-ink)"
        items={[{ label: 'Used today', tokens: calls, color: '#FC8019' }]}
      />
      <p
        className="text-center text-[10px] leading-tight text-[var(--text-muted)]"
        title={health.llm_model}
      >
        {health.llm_key_plan} tier · {left} of {cap} calls left today
      </p>
    </div>
  );
}
