import { describe, it, expect } from 'vitest';
import { contract, type Request, type Channel } from '../shared/dashboard-v2';
import { session } from '../src/dashboard-v2/demo-session';
import { memoryDatabase } from '../src/dashboard-v2/demo-db';
import { seed, validate, transport, type Snapshot } from '../src/dashboard-v2/demo-service';
import { apply, type Command } from '../src/dashboard-v2/registry';
import { fresh } from '../src/dashboard-v2/storage';
import type { Job, Status } from '../src/dashboard-v2/types';

const database = (start = seed()) => memoryDatabase(() => start, validate);
function job(s: Snapshot, id = 'demo-01') {
  return s.data.registry.jobs.find((j) => j.id === id)!;
}
function decide(j: Job, status: Status, operation: string, channel: Channel = 'dashboard'): Command {
  return { id: j.id, revision: j.revision, version: j.version, kind: 'decide', status, operation, channel };
}
describe('Sessione React e simulatore locale', () => {
  it('importa le scelte precedenti, poi registra l’invio confermato con rilettura e senza note nelle ricevute', async () => {
    const old = fresh();
    old.registry = apply(old.registry, decide(old.registry.jobs[0]!, 'saved', 'old')).registry;
    const db = database(seed(old));
    const calls: string[] = [];
    const app = session(db, 'dashboard', (send) => async (req) => {
      calls.push(req.kind);
      return send(req);
    });
    const before = await app.read();
    expect(before.editions[19]?.[0]?.status).toBe('saved');
    const sent = decide(job(before), 'sent', 'apply');
    expect(await app.execute(before, sent)).toBe('rejected');
    expect(await app.execute(before, sent, true)).toBe('confirmed');
    expect(calls).toEqual(['daily', 'decide', 'state']);
    const after = await app.read();
    expect(job(after).crm.stage).toBe('Inviata');
    expect(after.receipts).toHaveLength(1);
    expect(after.pending).toEqual([]);
    expect(JSON.stringify(after.receipts)).not.toMatch(/note|contact|crm/);
  });
  it('recupera un commit rimasto senza risposta dopo la chiusura, con sole letture del contratto', async () => {
    const db = database();
    const broken = session(db, 'dashboard', (send) => async (req) => {
      const response = await send(req);
      if (req.kind !== 'daily') throw new Error('interruzione');
      return response;
    });
    const s = await broken.read();
    expect(await broken.execute(s, decide(job(s), 'saved', 'lost'))).toBe('unknown');
    const image = JSON.parse(JSON.stringify(await db.read()));
    expect(image.pending).toHaveLength(1);
    broken.close();
    const reopened = database(image);
    const calls: Request['kind'][] = [];
    const web = session(reopened, 'dashboard', (send) => async (req) => {
      calls.push(req.kind);
      return send(req);
    });
    expect(await web.recover()).toEqual(['confirmed']);
    expect(await web.recover()).toEqual([]);
    expect(calls).toEqual(['receipt', 'state']);
    const after = await web.read();
    expect(job(after).status).toBe('saved');
    expect(after.data.registry.receipts).toHaveLength(1);
    expect(after.receipts).toHaveLength(1);
    expect(after.pending).toEqual([]);
  });
  it('preserva la scelta più recente, impedisce conflitti tra canali e non perde un aggiornamento CRM', async () => {
    const db = database();
    const web = session(db),
      chat = session(db, 'chat');
    const s = await web.read();
    expect(await chat.execute(s, decide(job(s), 'saved', 'a', 'chat'))).toBe('confirmed');
    expect(await web.execute(s, decide(job(s), 'sent', 'b'), true)).toBe('rejected');
    const updated = await web.read();
    expect(await web.execute(updated, decide(job(updated), 'sent', 'b'), true)).toBe('confirmed');
    const after = await chat.read();
    expect(after.editions[19]?.[0]?.status).toBe('sent');
    expect(after.receipts.map((r) => r.channel)).toEqual(['chat', 'dashboard']);
    const sent = job(after);
    await web.execute(after, {
      kind: 'edit',
      channel: 'dashboard',
      operation: 'crm',
      id: sent.id,
      revision: sent.revision,
      version: sent.version,
      status: 'sent',
      data: { ...sent.crm, note: 'Solo una prova' },
    });
    await expect(
      web.undo(after, { before: job(updated), generation: s.generation, operation: 'b' }),
    ).rejects.toThrow();
    expect(job(await web.read()).crm.note).toBe('Solo una prova');
  });
  it('distingue Da candidare dal salvataggio e gestisce anche candidature già salvate nella fixture', async () => {
    const db = database(),
      app = session(db);
    let state = await app.read();
    expect(await app.execute(state, decide(job(state), 'todo', 'todo'))).toBe('confirmed');
    state = await app.read();
    expect(state.receipts).toHaveLength(0);
    for (const id of ['demo-01', 'demo-09', 'demo-14']) {
      expect(await app.execute(state, decide(job(state, id), 'sent', id), true)).toBe('confirmed');
      state = await app.read();
      expect(job(state, id).status).toBe('sent');
    }
    expect(state.receipts.every((r) => r.action === 'record_application')).toBe(true);
  });
  it('annulla su una sola riga senza perdere ricevute e blocca una vecchia scheda dopo il reset', async () => {
    const db = database(),
      app = session(db);
    const initial = await app.read();
    const before = job(initial);
    await app.execute(initial, decide(before, 'saved', 'first'));
    const middle = await app.read();
    await app.execute(middle, decide(job(middle, 'demo-02'), 'saved', 'second'));
    await app.undo(await app.read(), { before, generation: initial.generation, operation: 'first' });
    const undo = await app.read();
    expect(job(undo)).toMatchObject({ status: 'open', version: 2 });
    expect(job(undo, 'demo-02').status).toBe('saved');
    expect(await app.execute(initial, decide(before, 'saved', 'stale'))).toBe('rejected');
    expect(await app.execute(undo, decide(job(undo), 'saved', 'again'))).toBe('confirmed');
    const latest = await app.read();
    expect(latest.receipts).toHaveLength(3);
    await app.reset(latest);
    await expect(app.execute(initial, decide(before, 'saved', 'stale'))).rejects.toThrow();
    expect((await app.read()).receipts).toEqual([]);
  });
  it('riconosce ripetizioni, blocca comandi alterati e isola le ricevute per canale', async () => {
    const db = database(),
      s = await db.read();
    const web = transport(db, s.generation, 'dashboard'),
      chat = transport(db, s.generation, 'chat');
    const cmd = {
      contract,
      kind: 'decide',
      day: '2026-12-19',
      id: 'demo-01',
      revision: 'demo-r1',
      version: 0,
      operation: 'same',
      action: 'save',
    } as const;
    expect(await web(cmd)).toMatchObject({ kind: 'receipt', replayed: false });
    expect(await web(cmd)).toMatchObject({ kind: 'receipt', replayed: true });
    expect(await web({ ...cmd, id: 'demo-02' })).toMatchObject({ code: 'operation_conflict' });
    expect(await chat(cmd)).toMatchObject({ code: 'operation_conflict' });
    expect(await chat({ contract, kind: 'receipt', operation: 'same' })).toMatchObject({ code: 'forbidden' });
    expect((await db.read()).receipts).toHaveLength(1);
  });
  it('non accetta una ricevuta senza evento o un comando in attesa incoerente', async () => {
    const db = database();
    const s = await db.read();
    const web = transport(db, s.generation, 'dashboard');
    await web({
      contract,
      kind: 'decide',
      day: '2026-12-19',
      id: 'demo-01',
      revision: 'demo-r1',
      version: 0,
      operation: 'audit',
      action: 'save',
    });
    const invalid = await db.read();
    invalid.pending[0]!.version = 9;
    expect(() => validate(invalid)).toThrow('Comando senza ricevuta');
    const missing = await db.read();
    missing.data.registry.receipts = [];
    expect(() => validate(missing)).toThrow('Ricevuta incoerente');
  });
});
