import { describe, it, expect } from 'vitest';
import { readDailyPreview } from '../src/dashboard-v2/daily-preview';

const original = {
  title: 'Analista',
  company: 'Esempio',
  location: 'Milano',
  current_state: 'original',
  canonical_url: 'https://careers.example.invalid/roles/1',
  score: 85,
  reason: 'Mercati e pricing',
  salary: 'OTE massimo 50k, inclusa quota variabile',
  seniority: 'early_mid',
  screening: 'SQL',
  growth: 'Coordinamento',
};
const edition = { day: '2026-12-19', partial: true, new: [original], saved: [], handled: 0 };

describe('Contratto di lettura Daily, senza credenziali o trasporto', () => {
  it('distingue nessuna edizione da una selezione vuota e parziale', () => {
    expect(readDailyPreview(null)).toEqual({ kind: 'unavailable' });
    expect(readDailyPreview({ ...edition, new: [] })).toMatchObject({
      kind: 'ready',
      partial: true,
      newItems: [],
    });
  });
  it('mantiene compenso testuale, ex aequo e ordine, senza esporre campi privati né inventare identificativi', () => {
    const result = readDailyPreview({
      ...edition,
      new: [
        { ...original, privateNote: 'excluded' },
        { ...original, title: 'Analista B', salary: 'unknown' },
      ],
    });
    if (result.kind !== 'ready') throw Error('Missing edition');
    expect(result.newItems.map((j) => j.title)).toEqual(['Analista', 'Analista B']);
    expect(result.newItems[0]?.assessment?.compensationText).toBe(original.salary);
    expect(result.newItems[1]?.assessment?.compensationText).toBeNull();
    expect(Object.keys(result.newItems[0]!).sort()).toEqual([
      'assessment',
      'company',
      'location',
      'state',
      'title',
    ]);
  });
  it('elimina valutazioni superate anche nelle salvate e nelle posizioni gestite', () => {
    const result = readDailyPreview({
      ...edition,
      saved: [{ ...original, current_state: 'changed' }],
      handled: 1,
      already_handled: [{ ...original, current_state: 'closed' }],
    });
    expect(result).toMatchObject({
      kind: 'ready',
      saved: [{ state: 'changed', assessment: null }],
      handledCount: 1,
      handledItems: [{ state: 'closed', assessment: null }],
    });
  });
  it('supporta il solo conteggio delle posizioni già gestite', () => {
    expect(readDailyPreview({ ...edition, handled: 4 })).toMatchObject({
      kind: 'ready',
      handledCount: 4,
      handledItems: null,
    });
  });
  it('rifiuta un’edizione contraddittoria, uno stato sconosciuto o uno score non valido', () => {
    for (const bad of [
      { handled: 2, already_handled: [] },
      { day: '2026-02-31' },
      { new: [{ ...original, current_state: 'pending' }] },
      { new: [{ ...original, score: 105 }] },
    ]) {
      expect(readDailyPreview({ ...edition, ...bad })).toEqual({ kind: 'invalid' });
    }
  });
});
