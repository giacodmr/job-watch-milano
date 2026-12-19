import { describe, expect, it } from 'vitest';
import { apply, createRegistry, type Command } from '../src/dashboard-v2/registry';
import type { Job } from '../src/dashboard-v2/types';

function example(): Job {
  return {
    id: 'P17',
    revision: 'R3',
    version: 0,
    external: false,
    co: 'Example',
    title: 'Analyst',
    city: 'Milano',
    mode: '',
    day: 18,
    fit: 80,
    pay: '',
    est: false,
    yrs: '',
    why: '',
    risk: '',
    growth: '',
    summary: '',
    skills: '',
    start: 'open',
    status: 'open',
    history: [],
    crm: { stage: '', name: '', contact: '', note: '', date: '', outcome: '', log: [], activities: [] },
  };
}

const save = {
  operation: 'save-17',
  channel: 'chat',
  id: 'P17',
  revision: 'R3',
  version: 0,
  kind: 'decide',
  status: 'saved',
} as const satisfies Command;

describe('Synthetic dashboard and chat decisions', () => {
  it.each(['dashboard', 'chat'] as const)('saves from %s once across two Daily editions', (channel) => {
    const first = example();
    const before = createRegistry([first, { ...first, day: 19 }]);
    const cmd = { ...save, channel };
    const { registry, result } = apply(before, cmd);
    expect(result).toBe('ok');
    expect(before.jobs).toEqual([example()]);
    expect(registry.jobs).toMatchObject([{ id: 'P17', version: 1, status: 'saved' }]);
    expect(registry.jobs[0]?.history).toHaveLength(1);
    expect(registry.receipts).toHaveLength(1);
    const restored = JSON.parse(JSON.stringify(registry));
    const retry = apply(restored, cmd);
    expect(retry.result).toBe('duplicate');
    expect(retry.registry).toBe(restored);
    const other = channel === 'chat' ? 'dashboard' : 'chat';
    const discard = { ...cmd, channel: other, status: 'skip', operation: 'discard' } as const;
    expect(apply(registry, discard)).toEqual({ registry, result: 'conflict' });
    const latest = apply(registry, { ...discard, version: 1 }).registry;
    expect(latest.jobs[0]).toMatchObject({ version: 2, status: 'skip' });
    expect(apply(latest, cmd)).toEqual({ registry: latest, result: 'duplicate' });
  });

  it('rejects reused operation IDs for different decisions and stale revisions', () => {
    const registry = apply(createRegistry([example()]), save).registry;
    expect(apply(registry, { ...save, status: 'todo' })).toEqual({ registry, result: 'conflict' });
    const changed = createRegistry([
      { ...example(), revision: 'R4', status: 'changed', history: ['Salvata'] },
    ]);
    expect(changed.jobs[0]).toMatchObject({ fit: null, history: ['Salvata'] });
    expect(apply(changed, save)).toEqual({ registry: changed, result: 'conflict' });
  });

  it.each(['auto', 'closed', 'changed', 'sent', 'end'] as const)(
    'protects %s from list actions',
    (status) => {
      const registry = createRegistry([{ ...example(), status }]);
      expect(apply(registry, save)).toEqual({ registry, result: 'invalid' });
    },
  );

  it('retains the activity and notes on submission and prevents an edit bypassing confirmation', () => {
    const intent = apply(createRegistry([example()]), {
      ...save,
      operation: 'intent',
      status: 'todo',
    }).registry;
    const activity = { id: 'a', title: 'Colloquio', date: '2026-12-21', time: '10:00' };
    const data = { ...intent.jobs[0]!.crm, stage: 'Da candidare', note: 'Esempio', activities: [activity] };
    const edit = { ...save, operation: 'note', kind: 'edit', version: 1, status: 'todo', data } as const;
    expect(apply(intent, { ...edit, status: 'sent', data: { ...data, stage: 'Inviata' } }).result).toBe(
      'invalid',
    );
    const planned = apply(intent, edit).registry;
    expect(apply(planned, edit).result).toBe('duplicate');
    expect(apply(planned, { ...edit, data: { ...data, note: 'Altro' } }).result).toBe('conflict');
    const sent = apply(planned, { ...save, operation: 'send', version: 2, status: 'sent' }).registry;
    expect(sent.jobs[0]).toMatchObject({
      status: 'sent',
      version: 3,
      crm: { stage: 'Inviata', date: '2026-12-19', activities: [activity], note: 'Esempio' },
    });
    expect(JSON.stringify(sent.receipts)).not.toContain('Esempio');
    const done = apply(sent, {
      ...edit,
      operation: 'close',
      version: 3,
      status: 'end',
      data: { ...sent.jobs[0]!.crm, stage: 'Conclusa', outcome: 'Ritirata', date: '2026-12-19' },
    }).registry;
    expect(done.jobs[0]?.crm).toMatchObject({ note: 'Esempio', activities: [], outcome: 'Ritirata' });
    activity.title = 'Modificato';
    expect(sent.jobs[0]?.crm.activities[0]?.title).toBe('Colloquio');
  });

  it('adds an external application once and rejects collisions', () => {
    const job: Job = {
      ...example(),
      external: true,
      status: 'todo',
      start: 'todo',
      crm: { ...example().crm, stage: 'Da candidare' },
    };
    const add: Command = {
      kind: 'add',
      operation: 'new',
      channel: 'dashboard',
      job,
      id: job.id,
      revision: job.revision,
      version: 0,
    };
    const registry = apply(createRegistry([]), add).registry;
    expect(registry.jobs).toHaveLength(1);
    expect(apply(registry, add).result).toBe('duplicate');
    expect(apply(registry, { ...add, job: { ...job, title: 'Altro' } }).result).toBe('conflict');
    expect(apply(registry, { ...add, operation: 'new2' }).result).toBe('conflict');
    expect(apply(createRegistry([]), { ...add, id: 'P18' }).result).toBe('invalid');
  });
});
