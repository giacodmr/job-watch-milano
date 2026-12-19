import { describe, expect, it } from 'vitest';
import { contract, type Command, type Daily, type Request, type Row } from '../shared/dashboard-v2';
import { client } from '../src/dashboard-v2/decision-client';

const day = '2026-12-19';
const nextDay = '2026-12-20';
const row: Row = {
  id: 'demo::B',
  revision: 'r-b',
  lifecycle: 'original',
  decision: 'open',
  version: 0,
  company: 'Azienda sintetica',
  title: 'Analista',
  location: null,
  assessment: {
    fit: 86,
    reason: null,
    compensationText: null,
    seniority: null,
    screening: null,
    growth: null,
  },
};
// Same title, company and score. Only the reference identifies the position.
const view: Daily = {
  contract,
  kind: 'daily',
  day,
  partial: true,
  items: [{ ...row, id: 'demo::A', revision: 'r-a' }, row],
};
const target = { id: row.id, revision: row.revision };
const save: Command = {
  contract,
  kind: 'decide',
  ...target,
  day,
  operation: 'op:1',
  version: 0,
  action: 'save',
};
const receipt = {
  ...target,
  day,
  operation: save.operation,
  version: 1,
  action: 'save',
  channel: 'chat',
  decision: 'saved',
};
const written = { contract, kind: 'receipt', receipt, replayed: false };
const state = { ...target, lifecycle: 'original', decision: 'saved', version: 1 };
const current = { contract, kind: 'state', day, state };

function scenario(...responses: unknown[]) {
  const calls: Request[] = [];
  const chat = client(async (request) => {
    calls.push(request);
    const response = responses.shift();
    if (response instanceof Error) throw response;
    return response;
  }, 'chat');
  return { chat, calls };
}

describe('Client simulato della Daily', () => {
  it('risolve la seconda nella copia vista anche se la risposta originale e la Daily successiva cambiano', async () => {
    const source = structuredClone(view);
    const { chat, calls } = scenario(source, { ...source, day: nextDay });
    const first = await chat.daily(day);
    source.items.reverse();
    const next = await chat.daily(nextDay);
    expect(() => first.items.reverse()).toThrow();
    expect(() => {
      first.items[1]!.version = 1;
    }).toThrow();
    expect(chat.prepare(first, 2, save.operation, 'save')).toEqual(save);
    expect(chat.prepare(next, 2, 'op:2', 'save')).toMatchObject({ day: nextDay, id: 'demo::A' });
    expect(calls).toEqual([
      { contract, kind: 'daily', day },
      { contract, kind: 'daily', day: nextDay },
    ]);
  });

  it('rifiuta date incoerenti, edizioni ambigue, preview prive di riferimenti e ordinali invalidi', async () => {
    const { chat, calls } = scenario(
      { ...view, day: nextDay },
      { ...view, items: [row, row] },
      { day, partial: true, new: [], saved: [], handled: 0 },
    );
    await expect(chat.daily('2026-02-31')).rejects.toThrow();
    for (let i = 0; i < 3; i++) await expect(chat.daily(day)).rejects.toThrow();
    for (const index of [0, -1, 1.5, 3, NaN]) expect(() => chat.prepare(view, index, 'op', 'save')).toThrow();
    expect(calls).toHaveLength(3);
  });

  it('blocca chiusure, revisioni obsolete e transizioni vietate prima della scrittura', () => {
    const { chat, calls } = scenario();
    for (const lifecycle of ['closed', 'changed'] as const) {
      const stale = { ...view, items: [{ ...row, lifecycle, assessment: null }] };
      expect(() => chat.prepare(stale, 1, 'op', 'save')).toThrow();
      expect(() => chat.prepare(stale, 1, 'op', 'record_application', true)).toThrow();
    }
    const saved: Daily = { ...view, items: [{ ...row, decision: 'saved', version: 1 }] };
    expect(() => chat.prepare(saved, 1, 'op', 'save')).toThrow();
    expect(calls).toEqual([]);
  });

  it('richiede la conferma esplicita per registrare un invio e verifica lo stato anche da dashboard', async () => {
    const saved: Daily = { ...view, items: [{ ...row, decision: 'saved', version: 1 }] };
    const action = 'record_application';
    const applied = { version: 2, decision: 'applied' };
    const calls: Request[] = [];
    const dashboard = client(async (request) => {
      calls.push(request);
      return request.kind === 'decide'
        ? { ...written, receipt: { ...receipt, ...applied, action, operation: 'op:2', channel: 'dashboard' } }
        : { ...current, state: { ...state, ...applied } };
    }, 'dashboard');
    expect(() => dashboard.prepare(saved, 1, 'op:2', action)).toThrow();
    expect(() => dashboard.prepare(saved, 1, 'op:2', action, false)).toThrow();
    const command = dashboard.prepare(saved, 1, 'op:2', action, true);
    expect(command).toEqual({ ...save, action, version: 1, operation: 'op:2', confirmed: true });
    expect(await dashboard.submit({ ...command, confirmed: false } as unknown as Command)).toEqual({
      kind: 'rejected',
      code: 'invalid',
    });
    expect(await dashboard.submit(command)).toMatchObject({ kind: 'confirmed', state: applied });
    expect(calls).toEqual([command, { contract, kind: 'state', day, id: row.id }]);
  });

  it('dopo una risposta persa recupera per operazione e verifica lo stato senza riscrivere', async () => {
    const { chat, calls } = scenario(
      new Error('interruzione simulata'),
      { ...written, replayed: true },
      current,
    );
    expect(await chat.submit(save)).toEqual({ kind: 'unknown' });
    expect(await chat.recover(save)).toEqual({ kind: 'confirmed', receipt, state });
    expect(calls).toEqual([
      save,
      { contract, kind: 'receipt', operation: save.operation },
      { contract, kind: 'state', day, id: row.id },
    ]);
  });

  it('distingue rifiuto esplicito, esito ancora ignoto e decisione successiva', async () => {
    const newer = { ...state, lifecycle: 'closed', decision: 'applied', version: 2 };
    const { chat } = scenario(
      { contract, kind: 'error', code: 'version_conflict' },
      { contract, kind: 'error', code: 'not_found' },
      { ...written, replayed: true },
      { ...current, state: newer },
    );
    expect(await chat.submit(save)).toEqual({ kind: 'rejected', code: 'version_conflict' });
    expect(await chat.recover(save)).toEqual({ kind: 'unknown' });
    expect(await chat.recover(save)).toEqual({ kind: 'superseded', receipt, state: newer });
  });

  it('non conferma una ricevuta estranea o contraffatta, nemmeno se formalmente valida', async () => {
    for (const patch of [
      { channel: 'dashboard' },
      { operation: 'altro' },
      { day: nextDay },
      { id: 'demo::A' },
      { revision: 'r-x' },
      { version: 2 },
      { action: 'record_application', decision: 'applied' },
      { extra: 'dato escluso' },
    ]) {
      const { chat, calls } = scenario({ ...written, receipt: { ...receipt, ...patch } }, current);
      expect(await chat.submit(save)).toEqual({ kind: 'unknown' });
      expect(calls).toEqual([save]);
    }
  });

  it('la sola ricevuta non conferma nulla se la rilettura manca, è in ritardo o è incoerente', async () => {
    for (const response of [
      new Error('interruzione simulata'),
      { ...current, day: nextDay },
      { ...current, state: { ...state, decision: 'open', version: 0 } },
      { ...current, state: { ...state, decision: 'applied' } },
      { ...current, state: { ...state, id: 'demo::A' } },
      { ...current, state: { ...state, revision: 'r-x' } },
    ]) {
      const { chat } = scenario(written, response);
      expect(await chat.submit(save)).toEqual({ kind: 'unknown' });
    }
  });
});
