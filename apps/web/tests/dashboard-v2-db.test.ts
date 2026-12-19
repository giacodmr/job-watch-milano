import { describe, expect, it, vi } from 'vitest';
import { memoryDatabase, openDatabase } from '../src/dashboard-v2/demo-db';

type Sample = { decision: { version: number } };
const sample = (): Sample => ({ decision: { version: 0 } });
function validate(value: unknown): Sample {
  const version = (value as Sample)?.decision?.version;
  if (!Number.isSafeInteger(version) || version < 0) throw new Error('Versione non valida');
  return value as Sample;
}

describe('Archivio dimostrativo', () => {
  it('isola i riferimenti del valore iniziale, delle letture e delle risposte', async () => {
    const source = sample();
    const db = memoryDatabase(() => source, validate);
    source.decision.version = 2;
    (await db.read()).decision.version = 3;
    expect(await db.read()).toEqual(sample());
    const next = { decision: { version: 1 } };
    const response = await db.update(() => ({ next, result: next }));
    response.decision.version = 4;
    expect((await db.read()).decision.version).toBe(1);
    db.close();
    await expect(db.read()).rejects.toThrow();
    await expect(db.update((current) => ({ next: current, result: true }))).rejects.toThrow();
  });

  it('rifiuta uno stato non valido e conserva la versione precedente in caso di errore', async () => {
    const invalid = { decision: { version: -1 } };
    expect(() => memoryDatabase(() => invalid, validate)).toThrow('Versione non valida');
    const db = memoryDatabase(sample, validate);
    await expect(db.update(() => ({ next: invalid, result: true }))).rejects.toThrow('Versione non valida');
    await expect(
      db.update((current) => {
        current.decision.version++;
        throw new Error('Interruzione');
      }),
    ).rejects.toThrow('Interruzione');
    expect(await db.read()).toEqual(sample());
  });

  it('serializza due richieste sulla stessa versione e mantiene la seconda in sola lettura', async () => {
    const db = memoryDatabase(sample, validate);
    const save = () =>
      db.update((current) => {
        if (current.decision.version !== 0) return { next: current, result: 'conflitto' };
        return { next: { decision: { version: 1 } }, result: 'confermata' };
      });
    expect(await Promise.all([save(), save()])).toEqual(['confermata', 'conflitto']);
    expect((await db.read()).decision.version).toBe(1);
  });

  it('se IndexedDB è disattivato non inizializza una seconda copia implicitamente', async () => {
    const seed = vi.fn(sample);
    vi.stubGlobal('indexedDB', undefined);
    try {
      await expect(openDatabase(seed, validate)).rejects.toThrow();
      expect(seed).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
