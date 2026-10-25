import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ToolTrace, planTraceEntries } from '../src/app/components/ToolTrace';
import { useReveal, useTraceBeat } from '../src/app/lib/useReveal';
import { LangProvider, t } from '../src/app/lib/i18n';
import { ChatScreen } from '../src/app/components/ChatScreen';
import fixture from './fixtures/plan_ok.json';
import type { PlanPayload } from '../src/app/lib/plan';

afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });
const rows = [{ key: 'read' }, { key: 'next_question' }, { key: 'compose' }];
const request = { text: 'Next question' };
function Beat() {
  const reveal = useReveal(request);
  const entries = planTraceEntries(rows);
  const step = useTraceBeat(request, entries.length, reveal.phase === 'beat');
  return <ToolTrace collapsed={reveal.phase !== 'beat'} entries={entries.slice(0, Math.floor(step / 2) + 1).map((entry, index) => ({ ...entry, status: step > index * 2 ? 'done' : 'running' }))} />;
}
it('grows running rows through the beat, checks them, then folds all done', () => {
  vi.useFakeTimers();
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
  render(<Beat />);
  expect(screen.getAllByTestId('tool-trace-entry')).toHaveLength(1);
  expect(screen.getByText('ご要望を読んでいます…')).toBeInTheDocument();
  act(() => vi.advanceTimersByTime(140));
  expect(screen.getByTestId('tool-trace-entry')).toHaveTextContent('✓ご要望を読みました');
  act(() => vi.advanceTimersByTime(140));
  expect(screen.getAllByTestId('tool-trace-entry')).toHaveLength(2);
  expect(screen.getByText('次に伺うことを決めています…')).toBeInTheDocument();
  act(() => vi.advanceTimersByTime(520));
  expect(screen.getByTestId('chat-tool-trace').tagName).toBe('DETAILS');
  expect(screen.getByText('どう組んだか')).toBeInTheDocument();
  expect(screen.getAllByTestId('tool-trace-entry').every(row => row.dataset.status === 'done' && row.textContent?.startsWith('✓'))).toBe(true);
});
it('reduced motion shows the complete folded log immediately', () => {
  vi.stubGlobal('matchMedia', () => ({ matches: true }));
  render(<Beat />);
  expect(screen.getByTestId('chat-tool-trace').tagName).toBe('DETAILS');
  expect(screen.getAllByTestId('tool-trace-entry')).toHaveLength(3);
  expect(screen.getAllByTestId('tool-trace-entry').every(row => row.dataset.status === 'done')).toBe(true);
});
it.each(['ja', 'en'] as const)('restores meta.trace above its assistant message immediately (%s)', async lang => {
  render(<LangProvider initial={lang}><ChatScreen onSend={vi.fn()} loadLatest={async () => ({
    conversation: { id: 12, title: 'Trip', started_at: '', last_at: '' },
    plan: { ...fixture, question: null } as PlanPayload, snapshot_id: 1,
    messages: [{ id: 1, role: 'assistant', content: 'The reply', created_at: '', meta: { kind: 'plan_reply', trace: rows } }],
  })} /></LangProvider>);
  const reply = await screen.findByText('The reply');
  const trace = screen.getByTestId('chat-tool-trace');
  expect(trace.tagName).toBe('DETAILS');
  expect(trace.compareDocumentPosition(reply) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByTestId('chat-thinking')).toBeNull();
  expect(trace).toHaveTextContent(lang === 'ja' ? '次に伺うことを決めました' : 'Decided what to ask next');
});
it.each(['ja', 'en'] as const)('describes chat decisions without claiming to ask someone (%s)', lang => {
  render(<LangProvider initial={lang}><ToolTrace collapsed entries={['need_experience', 'need_date', 'need_time', 'need_question'].map((planStatus, i) => ({ id: String(i), tool: 'plan_day', label: '', status: 'done', planStatus: planStatus as 'need_date' }))} /></LangProvider>);
  const trace = screen.getByTestId('chat-tool-trace');
  expect(trace.textContent).not.toMatch(/聞きました|Asked|Asking/);
  expect(trace).toHaveTextContent(lang === 'ja' ? 'あなたに合いそうな体験を探しました' : 'Looked for experiences that might suit you');
  if (lang === 'en') expect(trace.textContent).not.toMatch(/[ぁ-ヺ一-龯]/);
});
