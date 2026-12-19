import { afterEach, describe, expect, it, vi } from 'vitest';
import { build } from 'esbuild';
import { apply } from '../src/dashboard-v2/registry';
import { fresh, load, save } from '../src/dashboard-v2/storage';
import { externalJob, emptyCrm } from '../src/dashboard-v2/demo';

describe('Isolamento della dashboard dimostrativa', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });
  it('non carica il codice dimostrativo dall’ingresso operativo', async () => {
    const inputs = async (entry: string) =>
      Object.keys(
        (
          await build({
            entryPoints: [entry],
            bundle: true,
            write: false,
            metafile: true,
            outdir: 'out',
            packages: 'external',
            loader: { '.woff': 'file' },
          })
        ).metafile.inputs,
      );
    const main = await inputs('src/main.tsx');
    expect(main.some((p) => p.includes('dashboard-v2'))).toBe(false);
    const demo = await inputs('src/dashboard-v2/main.tsx');
    expect(demo.length).toBeGreaterThan(10);
    expect(demo.every((p) => p.startsWith('src/dashboard-v2/') || p === 'shared/dashboard-v2.ts')).toBe(true);
  });
  it('conserva stato e ricevute al ricaricamento senza toccare altre chiavi', () => {
    const memory = new Map<string, string>([['existing', 'unchanged']]);
    vi.stubGlobal('localStorage', {
      setItem: (k: string, v: string) => memory.set(k, v),
      getItem: (k: string) => memory.get(k) ?? null,
    });
    const data = fresh();
    const job = externalJob(
      'Analyst',
      'Esempio',
      'Roma',
      { ...emptyCrm(), stage: 'Da candidare', note: 'Nota demo' },
      'todo',
    );
    const cmd = {
      operation: 'example',
      channel: 'dashboard',
      kind: 'add',
      id: job.id,
      revision: job.revision,
      version: 0,
      job,
    } as const;
    const added = apply(data.registry, cmd);
    expect(added.result).toBe('ok');
    const next = { ...data, registry: added.registry, compact: true };
    expect(save(next)).toBe(true);
    const restored = load();
    expect(restored).toEqual({ data: next, local: true });
    expect(apply(restored.data.registry, cmd).result).toBe('duplicate');
    expect(memory.get('existing')).toBe('unchanged');
    expect(memory.size).toBe(2);
  });
  it('rende esplicita la modalità temporanea se i dati sono illeggibili', () => {
    const setItem = vi.fn();
    vi.stubGlobal('localStorage', { getItem: () => JSON.stringify({ registry: { jobs: [] } }), setItem });
    expect(load()).toEqual({ data: fresh(), local: false });
    expect(setItem).not.toHaveBeenCalled();
  });
  it('gestisce lo spazio esaurito senza dichiarare il salvataggio', () => {
    vi.stubGlobal('localStorage', {
      setItem: () => {
        throw new Error('quota');
      },
    });
    expect(save(fresh())).toBe(false);
  });
});
