import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { contract, type Request } from '../shared/dashboard-v2';
import { client } from '../src/dashboard-v2/decision-client';
import { service } from './helpers/dashboard-v2-service';

const sql = readFileSync(new URL('./helpers/dashboard-v2-fixture.sql', import.meta.url), 'utf8');
const day = '2026-12-19';
const next = '2026-12-20';
let db: DatabaseSync;

function edition(date = day, ids = ['B', 'A'], partial = false) {
  db.prepare('INSERT INTO jw_day(day,due) VALUES (?,1)').run(date);
  for (const id of ids) {
    const info = JSON.stringify({
      company: 'Test',
      title: 'Analista',
      location: 'Milano',
      canonical_url: 'https://example.invalid/job',
      document: 'private',
    });
    const analysis = JSON.stringify({
      score: 85,
      reason: 'Strategia',
      salary: 'OTE 50k',
      screening: 'N/D',
      growth: 'Non specificata',
    });
    db.prepare(
      `INSERT INTO jw_item(id,fp,day,revision,info,lane,state,assessment)
 VALUES(?,?,?,?,?,'daily','keep',?)`,
    ).run(id, 'fp-' + id, date, 'rev-' + id, info, analysis);
  }
  // The backend snapshot triggers must construct the frozen selection themselves.
  db.prepare("UPDATE jw_day SET sealed=2,partial=?,selected=?,delivery='ready' WHERE day=?").run(
    Number(partial),
    ids.length,
    date,
  );
}
function connect() {
  const web = service(db, 'dashboard');
  const chat = service(db, 'chat');
  return { web, chat, dashboard: client(web, 'dashboard'), assistant: client(chat, 'chat') };
}
function counts() {
  return db
    .prepare(
      `SELECT (SELECT count(*) FROM jw_personal) AS personal,
 (SELECT count(*) FROM jw_decision) AS decisions,
 (SELECT count(*) FROM dashboard_receipts) AS receipts`,
    )
    .get();
}
beforeEach(() => {
  db = new DatabaseSync(':memory:');
  db.exec(sql);
});
afterEach(() => db.close());

describe('Contratto Daily su SQLite in memoria', () => {
  it('distingue edizione assente, aperta, vuota parziale, vuota completa e conteggio incoerente', async () => {
    const { web, dashboard } = connect();
    const request = { contract, kind: 'daily', day } as const;
    expect(await web(request)).toMatchObject({ code: 'unavailable' });
    edition(day, [], true);
    expect(await dashboard.daily(day)).toMatchObject({ partial: true, items: [] });
    edition(next, []);
    expect(await dashboard.daily(next)).toMatchObject({ partial: false, items: [] });
    db.exec("INSERT INTO jw_day(day,due) VALUES ('2026-12-21',1)");
    expect(await web({ ...request, day: '2026-12-21' })).toMatchObject({ code: 'unavailable' });
    db.prepare('UPDATE jw_day SET selected=1 WHERE day=?').run(day);
    expect(await web(request)).toMatchObject({ code: 'inconsistent' });
    db.prepare('UPDATE jw_progress SET frozen=0 WHERE day=?').run(next);
    expect(await web({ ...request, day: next })).toMatchObject({ code: 'unavailable' });
  });

  it('lega la seconda riga vista alla sua edizione, con parità di titolo, azienda e punteggio', async () => {
    edition(day, ['B', 'A'], true);
    const { assistant, dashboard, web, chat } = connect();
    const first = await assistant.daily(day);
    expect(first.items.map((r) => r.id)).toEqual(['A', 'B']);
    expect(JSON.stringify(first)).not.toMatch(/canonical_url|example.invalid|private/);
    expect(first.items[1]?.assessment).toMatchObject({
      compensationText: 'OTE 50k',
      screening: null,
      growth: null,
      fit: 85,
    });
    edition(next, ['C']);
    await assistant.daily(next);
    const save = assistant.prepare(first, 2, 'op1', 'save');
    expect(await chat({ ...save, day: next })).toMatchObject({ code: 'not_found' });
    expect(await assistant.submit(save)).toMatchObject({
      kind: 'confirmed',
      state: { id: 'B', decision: 'saved', version: 1 },
    });
    expect(await chat(save)).toMatchObject({ kind: 'receipt', replayed: true });
    expect(await web(save)).toMatchObject({ code: 'operation_conflict' });
    expect(await chat({ ...save, id: 'A', revision: 'rev-A' })).toMatchObject({ code: 'operation_conflict' });
    expect(await web({ contract, kind: 'receipt', operation: 'op1' })).toMatchObject({ code: 'forbidden' });
    const updated = await dashboard.daily(day);
    expect(updated.items.map((r) => r.decision)).toEqual(['open', 'saved']);
    const applied = dashboard.prepare(updated, 2, 'op2', 'record_application', true);
    expect(await dashboard.submit(applied)).toMatchObject({
      kind: 'confirmed',
      state: { decision: 'applied', version: 2 },
    });
    expect((await assistant.daily(day)).items[1]?.decision).toBe('applied');
    expect(await assistant.recover(save)).toMatchObject({
      kind: 'superseded',
      receipt: { decision: 'saved' },
      state: { decision: 'applied' },
    });
    expect(await chat({ ...save, operation: 'op3', version: 2 })).toMatchObject({
      code: 'invalid_transition',
    });
    expect(counts()).toEqual({ personal: 1, decisions: 2, receipts: 2 });
    expect(db.prepare('SELECT DISTINCT delivery FROM jw_day').all()).toEqual([{ delivery: 'ready' }]);
  });

  it('rifiuta canali dichiarati nel corpo, accessi insufficienti, conferme mancanti e versioni sconosciute', async () => {
    edition();
    const { web, dashboard } = connect();
    const view = await dashboard.daily(day);
    const command = dashboard.prepare(view, 1, 'op', 'record_application', true);
    const read = service(db, 'dashboard', 'read');
    expect(await read(command)).toMatchObject({ code: 'forbidden' });
    expect(await service(db, 'dashboard', 'none')({ contract, kind: 'daily', day })).toMatchObject({
      code: 'forbidden',
    });
    for (const patch of [
      { channel: 'chat' },
      { owner: 'other' },
      { confirmed: false },
      { confirmed: undefined },
      { contract: 'jw.dashboard/2' },
      { action: 'discard' },
    ]) {
      expect(await web({ ...command, ...patch } as Request)).toMatchObject({ code: 'invalid' });
    }
    expect(counts()).toEqual({ personal: 0, decisions: 0, receipts: 0 });
    expect(await dashboard.submit(command)).toMatchObject({
      kind: 'confirmed',
      state: { decision: 'applied' },
    });
  });

  it('serializza due decisioni sulla stessa versione senza sovrascrivere la prima', async () => {
    edition();
    const { assistant, dashboard } = connect();
    const a = assistant.prepare(await assistant.daily(day), 1, 'a', 'save');
    const b = dashboard.prepare(await dashboard.daily(day), 1, 'b', 'record_application', true);
    const results = await Promise.all([assistant.submit(a), dashboard.submit(b)]);
    expect(results).toMatchObject([{ kind: 'confirmed' }, { kind: 'rejected', code: 'version_conflict' }]);
    expect(counts()).toEqual({ personal: 1, decisions: 1, receipts: 1 });
  });

  it('recupera una risposta persa senza un secondo comando e conserva la scelta dopo la chiusura', async () => {
    edition();
    const { web, dashboard, assistant } = connect();
    const cmd = dashboard.prepare(await dashboard.daily(day), 1, 'lost', 'save');
    const unreliable = client(async (input) => {
      await web(input);
      throw new Error('simulated disconnect');
    }, 'dashboard');
    expect(await unreliable.submit(cmd)).toEqual({ kind: 'unknown' });
    const pending = assistant.prepare(await assistant.daily(day), 1, 'later', 'record_application', true);
    db.exec(
      "UPDATE jw_item SET fp=NULL,day=NULL,revision=NULL,info=NULL,lane=NULL,state=NULL,assessment=NULL,edition=NULL WHERE id='A'",
    );
    expect(await assistant.submit(pending)).toMatchObject({ kind: 'rejected', code: 'closed' });
    expect((await assistant.daily(day)).items[0]).toMatchObject({
      assessment: null,
      lifecycle: 'closed',
      decision: 'saved',
    });
    const lookup = client(service(db, 'dashboard', 'read'), 'dashboard');
    expect(await lookup.recover(cmd)).toMatchObject({
      kind: 'confirmed',
      state: { decision: 'saved', lifecycle: 'closed' },
    });
    expect(counts()).toEqual({ personal: 1, decisions: 1, receipts: 1 });
  });

  it('blocca revisioni superate anche dopo il salvataggio e conserva la decisione tra edizioni', async () => {
    edition();
    const { assistant, dashboard } = connect();
    await assistant.submit(assistant.prepare(await assistant.daily(day), 1, 'first', 'save'));
    const cmd = dashboard.prepare(await dashboard.daily(day), 1, 'old', 'record_application', true);
    db.prepare("UPDATE jw_item SET revision='new-A',fp='other',edition=NULL,day=? WHERE id='A'").run(next);
    db.prepare('INSERT INTO jw_day(day,due) VALUES (?,1)').run(next);
    db.prepare("UPDATE jw_day SET sealed=3,partial=0,selected=1,delivery='ready' WHERE day=?").run(next);
    expect(await dashboard.submit(cmd)).toEqual({ kind: 'rejected', code: 'revision_conflict' });
    expect((await assistant.daily(day)).items[0]).toMatchObject({ lifecycle: 'changed', assessment: null });
    const fresh = await dashboard.daily(next);
    expect(fresh.items[0]).toMatchObject({ revision: 'new-A', version: 1, decision: 'saved' });
    expect(
      await dashboard.submit(dashboard.prepare(fresh, 1, 'new', 'record_application', true)),
    ).toMatchObject({ kind: 'confirmed', state: { version: 2 } });
    db.exec("INSERT INTO jw_save(event,id,revision,action) VALUES('crm','A','new-A','interview')");
    expect((await assistant.daily(day)).items[0]).toMatchObject({
      decision: 'handled',
      version: 3,
      lifecycle: 'changed',
    });
  });

  it('annulla stato personale ed evento se manca la ricevuta', async () => {
    edition();
    const { assistant } = connect();
    const command = assistant.prepare(await assistant.daily(day), 1, 'rollback', 'save');
    db.exec(
      "CREATE TEMP TRIGGER fail_receipt BEFORE INSERT ON dashboard_receipts BEGIN SELECT RAISE(ABORT,'simulated'); END;",
    );
    expect(await assistant.submit(command)).toEqual({ kind: 'unknown' });
    expect(await assistant.recover(command)).toEqual({ kind: 'unknown' });
    expect(counts()).toEqual({ personal: 0, decisions: 0, receipts: 0 });
    db.exec('DROP TRIGGER fail_receipt');
    expect(await assistant.submit(command)).toMatchObject({ kind: 'confirmed' });
    expect(counts()).toEqual({ personal: 1, decisions: 1, receipts: 1 });
  });
});
