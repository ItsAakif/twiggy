// Public status page at '/status': live probes from the visitor's browser plus
// the deployment facts GET /api/status reports. Every number is measured or
// read from the running service, the tool registry or the runner-written eval
// report, so the page cannot drift into marketing copy. The MCP row is an
// active probe: a call with no token must be refused with 401, which is the
// per-user auth guarantee the brief asks for, demonstrated live.

import { Glass } from 'glisse';
import { useCallback, useEffect, useState } from 'react';
import { API_BASE } from '../api/http';
import { systemApi } from '../api/endpoints';
import { LogoMark, Wordmark } from '../components/brand';
import { Button } from '../components/primitives';
import { useAuth } from '../state/auth';
import type { HealthResponse, StatusResponse } from '../types';
import { navigate, readNavigationState } from '../utils/router';
import sky from '../assets/sky.webp?url';

interface McpProbe {
  refused: boolean;
  httpStatus: number;
  ms: number;
}

interface ProbeState {
  phase: 'loading' | 'ready' | 'error';
  health: HealthResponse | null;
  status: StatusResponse | null;
  apiMs: number | null;
  mcp: McpProbe | null;
}

const INITIAL: ProbeState = {
  phase: 'loading',
  health: null,
  status: null,
  apiMs: null,
  mcp: null,
};

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString('en-GB', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function CheckIcon({ ok }: { ok: boolean }) {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 20 20"
      aria-hidden="true"
      className={ok ? 'text-[var(--color-accent)]' : 'text-[var(--color-nonveg)]'}
    >
      <circle cx="10" cy="10" r="9" fill="none" stroke="currentColor" strokeWidth="1.5" />
      {ok ? (
        <path
          d="M6 10.5 L9 13 L14 7.5"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ) : (
        <path
          d="M7 7 L13 13 M13 7 L7 13"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
}

function Row({
  ok,
  label,
  detail,
}: {
  ok: boolean;
  label: string;
  detail: string;
}) {
  return (
    <div className="flex items-start gap-3 border-b border-black/10 px-5 py-4 last:border-b-0">
      <span className="mt-0.5 shrink-0">
        <CheckIcon ok={ok} />
      </span>
      <div className="min-w-0">
        <p className="text-sm font-semibold text-[var(--text)]">{label}</p>
        <p className="break-words text-xs text-[var(--text-muted)]">{detail}</p>
      </div>
    </div>
  );
}

export function StatusView() {
  const [probe, setProbe] = useState<ProbeState>(INITIAL);
  const { status: authStatus } = useAuth();

  // Back returns to the page that sent the visitor here (carried on the
  // history entry by every link into /status); a direct visit with no origin
  // falls back to the app when signed in, the landing page otherwise.
  const goBack = useCallback(() => {
    const state = readNavigationState();
    const from = typeof state?.from === 'string' && state.from.startsWith('/') ? state.from : null;
    navigate(from ?? (authStatus === 'authenticated' ? '/app' : '/'));
  }, [authStatus]);

  const refresh = useCallback(async () => {
    setProbe(INITIAL);
    const started = performance.now();
    try {
      const [health, status] = await Promise.all([systemApi.health(), systemApi.status()]);
      const apiMs = Math.round(performance.now() - started);
      // Active auth probe: no token, so the endpoint must answer 401. A raw
      // fetch on purpose: the shared client would attach the visitor's token.
      const mcpStarted = performance.now();
      let httpStatus = 0;
      try {
        const response = await fetch(`${API_BASE}/mcp`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: '{}',
        });
        httpStatus = response.status;
      } catch {
        httpStatus = 0;
      }
      const mcp: McpProbe = {
        refused: httpStatus === 401,
        httpStatus,
        ms: Math.round(performance.now() - mcpStarted),
      };
      setProbe({ phase: 'ready', health, status, apiMs, mcp });
    } catch {
      setProbe({ ...INITIAL, phase: 'error' });
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const { phase, health, status, apiMs, mcp } = probe;
  const evals = status?.evals;

  return (
    <div className="relative mx-auto flex min-h-screen w-full max-w-3xl flex-col gap-6 px-4 py-6">
      <img
        src={sky}
        alt=""
        aria-hidden="true"
        className={[
          'pointer-events-none fixed inset-0 -z-10 h-full w-full',
          'object-cover opacity-85 brightness-90',
        ].join(' ')}
      />
      <div
        aria-hidden="true"
        className="bg-grain pointer-events-none fixed inset-0 -z-10 opacity-[0.07]"
      />
      <Glass
        variant="regular"
        role="banner"
        className={[
          'relative flex items-center justify-between rounded-[var(--radius-card)]',
          'px-4 py-3 shadow-[var(--shadow-1)]',
        ].join(' ')}
      >
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="sm" onClick={goBack}>
            ← Back
          </Button>
          <button
            type="button"
            className="flex items-center gap-2"
            onClick={() => navigate('/')}
            aria-label="Back to the landing page"
          >
            <LogoMark size={32} title="Twiggy" />
            <Wordmark withGenie className="text-lg" />
          </button>
        </div>
        <Button variant="secondary" size="sm" onClick={() => void refresh()}>
          Refresh
        </Button>
      </Glass>

      <Glass
        variant="regular"
        className="rounded-[var(--radius-card)] p-6 shadow-[var(--shadow-2)] md:p-8"
      >
        <h1 className="font-display text-3xl font-bold text-[var(--text)]">Status</h1>
        {status ? (
          <p className="mt-2 text-sm text-[var(--text-muted)]">
            Server up since {formatTimestamp(status.server_started_at)}. Free hosting
            sleeps when idle, so the first request after a while can take up to a
            minute.
          </p>
        ) : null}

        {phase === 'loading' ? (
          <p className="mt-6 text-sm text-[var(--text-muted)]">Checking the deployment...</p>
        ) : null}
        {phase === 'error' ? (
          <div className="mt-6 flex flex-col items-start gap-3">
            <p role="alert" className="text-sm text-[var(--color-nonveg)]">
              The API did not answer. The deployment may be asleep or unreachable.
            </p>
            <Button variant="primary" size="sm" onClick={() => void refresh()}>
              Try again
            </Button>
          </div>
        ) : null}

        {phase === 'ready' && health && status ? (
          <div
            className={[
              'mt-6 overflow-hidden rounded-[var(--radius-card)] border',
              'border-black/10 bg-[var(--surface)]',
            ].join(' ')}
          >
            <Row
              ok={health.status === 'ok'}
              label="API"
              detail={
                health.status === 'ok'
                  ? `up · ${apiMs ?? 0} ms from your browser`
                  : `degraded · ${apiMs ?? 0} ms from your browser`
              }
            />
            <Row
              ok={status.database.status === 'up'}
              label="Database"
              detail={`${status.database.engine} · ${status.database.status}`}
            />
            <Row
              ok={mcp?.refused ?? false}
              label="MCP endpoint"
              detail={
                mcp?.refused
                  ? `${status.mcp?.path ?? '/mcp'} answers, and refuses calls`
                    + ` without a token (401) · ${mcp.ms} ms`
                  : mcp && mcp.httpStatus > 0
                    ? `expected a 401 refusal without a token, got HTTP ${mcp.httpStatus}`
                    : 'the endpoint did not answer the no-token probe'
              }
            />
            <Row
              ok={Boolean(status.mcp?.tools.length)}
              label="MCP tools"
              detail={(status.mcp?.tools ?? []).join(', ')}
            />
            <Row
              ok
              label="Genie"
              detail={[
                `LLM: ${status.llm.provider} · ${status.llm.model}`,
                `${status.llm.calls_today ?? 0}/${status.llm.daily_free_cap} requests today`,
              ].join(' · ')}
            />
            {status.catalogue ? (
              <Row
                ok
                label="Catalogue"
                detail={[
                  `${status.catalogue.restaurants} restaurants,`,
                  `${status.catalogue.dishes} dishes`,
                  `in ${status.catalogue.cities.join(', ')}`,
                ].join(' ')}
              />
            ) : null}
            {evals && evals.intents_completed != null && evals.intents_passed != null ? (
              <Row
                ok={(evals.constraint_violations ?? 0) === 0}
                label="Last eval run"
                detail={[
                  `${evals.intents_passed}/${evals.intents_completed} task success`,
                  `${evals.constraint_violations ?? 0} safety violations`,
                  evals.latency_p50_ms != null && evals.latency_p95_ms != null
                    ? `p50 ${evals.latency_p50_ms} ms / p95 ${evals.latency_p95_ms} ms`
                    : null,
                  evals.git_revision ? `commit ${evals.git_revision}` : null,
                  evals.finished_utc ? formatTimestamp(evals.finished_utc) : null,
                ]
                  .filter(Boolean)
                  .join(' · ')}
              />
            ) : null}
          </div>
        ) : null}

        {phase === 'ready' && evals ? (
          <p className="mt-4 text-xs text-[var(--text-muted)]">
            Eval numbers are measured by the runner and read from {evals.source}; the
            method and caveats live next to it in the repo.
          </p>
        ) : null}
      </Glass>
    </div>
  );
}
