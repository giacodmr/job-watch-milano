import { createElement as h } from 'react';
import { renderToStaticMarkup as render } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { Companies, CompanyDrawer, MonitorDrawer, coverage } from '../src/dashboard-v2/Companies';
import { Crm, CrmDrawer } from '../src/dashboard-v2/Crm';
import { Offers, JobDrawer } from '../src/dashboard-v2/Offers';
import { AgendaList } from '../src/dashboard-v2/lists';
import { agenda, dailyJobs, jobQueue } from '../src/dashboard-v2/presentation';
import { apply, createRegistry } from '../src/dashboard-v2/registry';
import { sampleJobs } from '../src/dashboard-v2/demo';
import type { Job, Page, Screen } from '../src/dashboard-v2/types';

function unexpected(): never {
  throw new Error('Rendering a view must not dispatch actions');
}

function screen(page: Page, jobs: Job[], filter = ''): Screen {
  return {
    jobs,
    page,
    filter,
    order: 'fit',
    compact: false,
    overlay: null,
    go: unexpected,
    open: unexpected,
    decide: unexpected,
    edit: unexpected,
    add: unexpected,
    toggleDensity: unexpected,
  };
}

describe('Dashboard V2 · viste su fixture locali', () => {
  it('recupera le decisioni aperte di tre giorni in ordine di Fit senza confonderle con la Daily', () => {
    const jobs = sampleJobs().reverse();
    const backlog = jobQueue(jobs, 'open', 'fit', {});
    expect(backlog.map((job) => job.fit)).toEqual([94, 91, 88, 86, 84, 82, 79, 76]);
    expect(new Set(backlog.map((job) => job.day))).toEqual(new Set([17, 18, 19]));
    expect(dailyJobs(jobs)).toHaveLength(4);
    expect(dailyJobs(jobs, 18).map((job) => job.fit)).toEqual([92, 89, 88, 82]);
    const html = render(h(Offers, screen('offers', jobs)));
    expect(html).toContain('8 posizioni');
    expect(html).toContain('Growth Analyst');
    expect(html).not.toContain('Product Strategy Analyst');
  });

  it('combina i filtri di coda mantenendo separati preferiti e intenzioni', () => {
    const jobs = sampleJobs();
    const filters = { city: 'Milano', mode: 'Ibrido', day: '18', fit: '85' };
    expect(jobQueue(jobs, 'open', 'date', filters).map((job) => job.co)).toEqual(['Mastercard', 'Nike']);
    expect(jobQueue(jobs, 'saved', 'fit', { co: 'Qonto' })).toHaveLength(1);
    expect(jobQueue(jobs, 'todo', 'fit', { co: 'Qonto' })).toHaveLength(0);
  });

  it('mostra le aziende monitorate e segnala le fonti parziali anche se esistono posizioni', () => {
    const props = screen('companies', sampleJobs());
    expect(coverage(props.jobs)).toEqual({
      complete: 9,
      total: 10,
      observed: 126,
      evaluated: 32,
      selected: 4,
      partial: ['Visa'],
    });
    const table = render(h(Companies, props));
    expect(table).toContain('10 aziende su 10');
    expect(table).toContain('Visa Careers');
    expect(table).toContain('Mastercard Careers');
    const monitor = render(h(MonitorDrawer, props));
    expect(monitor).toContain('Visa · fonte parziale');
    expect(monitor).toContain('Non disponibile');
    const visa = render(h(CompanyDrawer, { ...props, name: 'Visa' }));
    expect(visa).toContain('Parziale');
    expect(visa).toContain('Business Development Analyst');
    expect(visa).not.toContain('Marketing Insights Analyst');
  });

  it('conserva la Daily dopo uno scarto in chat e svuota la vista per azienda', () => {
    const initial = createRegistry(sampleJobs());
    const visa = initial.jobs.find((job) => job.co === 'Visa' && job.status === 'open')!;
    const offers = (jobs: Job[]) => render(h(Offers, screen('offers', jobs, 'company:Visa')));
    expect(offers(initial.jobs)).toContain('1 posizione');
    expect(offers(initial.jobs)).toContain(visa.title);
    const { registry, result } = apply(initial, {
      operation: 'skip-visa',
      kind: 'decide',
      channel: 'chat',
      status: 'skip',
      id: visa.id,
      revision: visa.revision,
      version: visa.version,
    });
    expect(result).toBe('ok');
    expect(dailyJobs(registry.jobs).map((j) => j.id)).toEqual(dailyJobs(initial.jobs).map((j) => j.id));
    expect(coverage(registry.jobs)).toEqual(coverage(initial.jobs));
    expect(offers(registry.jobs)).toContain('Nessuna posizione');
    expect(offers(registry.jobs)).not.toContain(visa.title);
    expect(render(h(Offers, screen('archive', registry.jobs, 'skip')))).toContain(visa.title);
  });

  it('separa gli annunci chiusi dalle modifiche che richiedono una nuova valutazione', () => {
    const jobs = sampleJobs();
    const changed = jobs.find((job) => job.status === 'changed')!;
    const closed = jobs.find((job) => job.status === 'closed')!;
    const archived = render(h(Offers, screen('archive', jobs, 'closed')));
    expect(archived).toContain(closed.title);
    expect(archived).not.toContain(changed.title);
    const props = screen('offers', jobs, 'changed');
    expect(render(h(Offers, props))).toContain(changed.title);
    for (const job of [closed, changed]) {
      const detail = render(h(JobDrawer, { ...props, job }));
      expect(detail).not.toContain('Ho inviato');
      expect(detail).toContain(job.why);
    }
  });

  it('ordina gli appuntamenti in agenda e distingue i processi attivi da quelli conclusi', () => {
    const initial = createRegistry(sampleJobs());
    const entries = agenda(initial.jobs);
    expect(entries.map((item) => item.event.date)).toEqual(['2026-12-19', '2026-12-21', '2026-12-22']);
    const first = entries[0]!;
    const { job } = first;
    const props = screen('crm', initial.jobs);
    expect(render(h(Crm, props))).toContain(job.title);
    expect(render(h(CrmDrawer, { ...props, job }))).toContain(job.crm.note);
    const next = render(h(AgendaList, { ...props, limit: 1 }));
    expect(next).toContain(first.event.title);
    expect(next).not.toContain(entries[1]!.event.title);
    const { registry, result } = apply(initial, {
      operation: 'close-application',
      channel: 'dashboard',
      kind: 'edit',
      id: job.id,
      revision: job.revision,
      version: job.version,
      status: 'end',
      data: { ...job.crm, stage: 'Conclusa', outcome: 'Ritirata' },
    });
    expect(result).toBe('ok');
    expect(agenda(registry.jobs)).toHaveLength(2);
    expect(render(h(AgendaList, { ...props, jobs: registry.jobs }))).not.toContain(first.event.title);
    expect(render(h(Crm, screen('crm', registry.jobs)))).not.toContain(job.title);
    expect(render(h(Crm, screen('crm', registry.jobs, 'end')))).toContain(job.title);
    expect(render(h(AgendaList, { ...props, jobs: [] }))).toContain('Agenda libera');
  });
});
