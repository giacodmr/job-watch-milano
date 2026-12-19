import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { commandSchema, contract, type Request } from '../shared/dashboard-v2';
import { client } from '../src/dashboard-v2/decision-client';
import { service } from './helpers/dashboard-v2-service';

const schema = readFileSync(new URL('./helpers/dashboard-v2-fixture.sql', import.meta.url), 'utf8');
const day = '2026-12-19';
let db: DatabaseSync;

beforeEach(() => {
  db = new DatabaseSync(':memory:');
  db.exec(schema);
  db.exec(`
    INSERT INTO jw_day(day,due) VALUES('2026-12-19',1);
    INSERT INTO jw_item(id,fp,day,revision,info,lane,state,assessment)
      VALUES('demo-01','fp','2026-12-19','r1','{"company":"Demo","title":"Analista"}',
             'daily','keep','{"score":90,"reason":"Strategia"}');
    UPDATE jw_day SET sealed=2,partial=0,selected=1,delivery='ready';
  `);
});
afterEach(() => db.close());

// Only main survives. No running connection, temporary table or JS cache can
// satisfy recovery, and neither the fixture nor the image touches a real file.
function restart() {
  expect(db.isTransaction).toBe(false);
  const bytes = db.serialize();
  db.close();
  db = new DatabaseSync(':memory:');
  db.deserialize(bytes);
  expect(db.prepare('PRAGMA foreign_key_check').all()).toEqual([]);
}

function counts() {
  return db
    .prepare(
      `SELECT
    (SELECT COUNT(*) FROM jw_personal) AS personal,
    (SELECT COUNT(*) FROM jw_decision) AS decisions,
    (SELECT COUNT(*) FROM main.dashboard_receipts) AS receipts`,
    )
    .get();
}

describe('Riavvio del simulatore SQLite', () => {
  it('recupera in sola lettura dopo una risposta persa e impedisce il doppio invio', async () => {
    const web = service(db, 'dashboard');
    const original = client(async (request) => {
      const result = await web(request);
      if (request.kind === 'decide') throw new Error('Risposta persa dopo il commit');
      return result;
    }, 'dashboard');
    const save = original.prepare(await original.daily(day), 1, 'save-01', 'save');
    const pending = JSON.stringify(save);
    expect(await original.submit(save)).toEqual({ kind: 'unknown' });

    restart();
    const restored = commandSchema.parse(JSON.parse(pending));
    const calls: Request['kind'][] = [];
    const read = service(db, 'dashboard', 'read');
    const recovered = client(async (request) => {
      calls.push(request.kind);
      return read(request);
    }, 'dashboard');
    expect(await recovered.recover(restored)).toMatchObject({
      kind: 'confirmed',
      receipt: { channel: 'dashboard', decision: 'saved', version: 1 },
      state: { decision: 'saved', version: 1 },
    });
    expect(calls).toEqual(['receipt', 'state']);
    const replay = service(db, 'dashboard');
    expect(await replay(restored)).toMatchObject({ kind: 'receipt', replayed: true });
    for (const patch of [
      { version: 1 },
      { day: '2026-12-20' },
      { id: 'other' },
      { revision: 'other' },
      { action: 'record_application' as const, confirmed: true as const },
    ]) {
      expect(await replay({ ...restored, ...patch })).toMatchObject({ code: 'operation_conflict' });
    }
    const chat = service(db, 'chat');
    expect(await chat(restored)).toMatchObject({ code: 'operation_conflict' });
    expect(await chat({ contract, kind: 'receipt', operation: restored.operation })).toMatchObject({
      code: 'forbidden',
    });
    expect(counts()).toEqual({ personal: 1, decisions: 1, receipts: 1 });
  });

  it('distingue la ricevuta storica dalla decisione più recente dell’altro canale', async () => {
    const assistant = client(service(db, 'chat'), 'chat');
    const save = assistant.prepare(await assistant.daily(day), 1, 'from-chat', 'save');
    expect(await assistant.submit(save)).toMatchObject({ kind: 'confirmed' });
    restart();
    const dashboard = client(service(db, 'dashboard'), 'dashboard');
    const application = dashboard.prepare(
      await dashboard.daily(day),
      1,
      'from-web',
      'record_application',
      true,
    );
    expect(await dashboard.submit(application)).toMatchObject({ kind: 'confirmed' });
    restart();

    const current = client(service(db, 'dashboard', 'read'), 'dashboard');
    expect(await current.recover(application)).toMatchObject({
      kind: 'confirmed',
      receipt: { decision: 'applied', version: 2 },
    });
    const historical = client(service(db, 'chat'), 'chat');
    const expected = {
      kind: 'superseded',
      receipt: { decision: 'saved', version: 1 },
      state: { decision: 'applied', version: 2 },
    };
    expect(await historical.recover(save)).toMatchObject(expected);
    expect(await historical.submit(save)).toMatchObject(expected);
    expect(counts()).toEqual({ personal: 1, decisions: 2, receipts: 2 });
  });

  it('mantiene il rollback anche dopo la riapertura se la ricevuta non viene creata', async () => {
    const first = client(service(db, 'dashboard'), 'dashboard');
    const command = first.prepare(await first.daily(day), 1, 'no-receipt', 'save');
    db.exec(`CREATE TEMP TRIGGER fail_receipt BEFORE INSERT ON main.dashboard_receipts
             BEGIN SELECT RAISE(IGNORE); END;`);
    expect(await first.submit(command)).toEqual({ kind: 'unknown' });
    restart();
    const second = client(service(db, 'dashboard'), 'dashboard');
    expect(await second.recover(command)).toEqual({ kind: 'unknown' });
    expect((await second.daily(day)).items[0]).toMatchObject({ decision: 'open', version: 0 });
    expect(counts()).toEqual({ personal: 0, decisions: 0, receipts: 0 });
    expect(await second.submit(command)).toMatchObject({ kind: 'confirmed' });
    expect(counts()).toEqual({ personal: 1, decisions: 1, receipts: 1 });
  });
});
