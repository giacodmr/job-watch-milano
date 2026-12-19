import { useEffect, useRef, useState } from 'react';
import { Navigation, Top, names } from './Navigation';
import { Home } from './Home';
import { Offers } from './Offers';
import { Crm } from './Crm';
import { Companies } from './Companies';
import { Panels } from './Panels';
import { Drawer } from './ui';
import { externalJob } from './demo';
import { apply, type Command } from './registry';
import { load, save, fresh, type Demo } from './storage';
import { labels, type Page, type Screen, type Overlay, type Job } from './types';

const routes: Record<Page, string> = {
  home: 'home',
  offers: 'opportunita',
  archive: 'archivio',
  crm: 'candidature',
  companies: 'aziende',
};
function current() {
  const [slug, query] = location.hash.slice(1).split('?');
  const page = (Object.keys(routes) as Page[]).find((p) => routes[p] === slug) || 'home';
  return { page, filter: new URLSearchParams(query).get('vista') || '' };
}
function reference(job: Job) {
  return {
    id: job.id,
    revision: job.revision,
    version: job.version,
    operation: crypto.randomUUID(),
    channel: 'dashboard' as const,
  };
}

export default function App() {
  const [{ page, filter }, route] = useState(current);
  const [epoch, remount] = useState(0);
  const [{ data, local }, store] = useState(load);
  const { order, compact, registry, read } = data;
  const { jobs } = registry;
  const [overlay, setOverlay] = useState<Overlay>(null);
  const [pending, confirm] = useState<Job | null>(null);
  const [notice, announce] = useState<{ message: string; undo?: Demo } | null>(null);
  const pageRef = useRef<HTMLDivElement>(null);
  const focusPage = () => {
    window.scrollTo(0, 0);
    pageRef.current?.focus({ preventScroll: true });
  };
  function persist(next: Demo, reset = false) {
    store({ data: next, local: (local || reset) && save(next) });
  }
  const open: Screen['open'] = (next) => {
    setOverlay(next);
    if (next?.kind === 'alerts' && !read) persist({ ...data, read: true });
  };
  const go: Screen['go'] = (page, filter = '') => {
    setOverlay(null);
    confirm(null);
    const hash = '#' + routes[page] + (filter ? '?' + new URLSearchParams({ vista: filter }) : '');
    if (location.hash !== hash) history.pushState(null, '', hash);
    route({ page, filter });
    remount((n) => n + 1);
    focusPage();
  };
  useEffect(() => {
    document.title = names[page] + ' · Job Watch demo';
  }, [page]);
  useEffect(() => {
    const back = () => {
      route(current());
      remount((n) => n + 1);
      setOverlay(null);
      confirm(null);
      focusPage();
    };
    const search = (e: KeyboardEvent) => {
      if (
        (e.metaKey || e.ctrlKey) &&
        e.key.toLowerCase() === 'k' &&
        !document.querySelector('dialog[open]')
      ) {
        e.preventDefault();
        setOverlay({ kind: 'search' });
      }
    };
    window.addEventListener('keydown', search);
    window.addEventListener('popstate', back);
    return () => {
      window.removeEventListener('keydown', search);
      window.removeEventListener('popstate', back);
    };
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => announce(null), 6000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  function run(cmd: Command) {
    const { registry: next, result } = apply(registry, cmd);
    confirm(null);
    if (result !== 'ok') {
      setOverlay(null);
      announce({
        message:
          result === 'duplicate'
            ? 'Operazione già registrata'
            : 'Modifica non applicata. Riapri la posizione e controlla lo stato.',
      });
      return;
    }
    const job = next.jobs.find((j) => j.id === cmd.id)!;
    persist({ ...data, registry: next });
    if (page === 'crm' && (cmd.kind === 'add' || jobs.find((j) => j.id === job.id)?.status !== job.status))
      go('crm', job.status);
    if (cmd.kind === 'decide') {
      setOverlay(null);
      announce({
        message: job.status === 'sent' ? 'Invio registrato nella demo' : job.co + ' · ' + labels[job.status],
        undo: data,
      });
    } else {
      announce(null);
      setOverlay({ kind: 'crm', id: job.id });
    }
  }
  const screen: Screen = {
    jobs,
    page,
    filter,
    overlay,
    go,
    open,
    compact,
    order,
    decide: (j, status) =>
      status === 'sent' ? confirm(j) : run({ ...reference(j), kind: 'decide', status }),
    edit: (j, data, status) => run({ ...reference(j), kind: 'edit', data, status }),
    add: (title, co, city, data, status) => {
      const job = externalJob(title, co, city, data, status);
      run({ ...reference(job), kind: 'add', job });
    },
    toggleDensity: () => persist({ ...data, compact: !compact }),
  };
  const View = page === 'home' ? Home : page === 'crm' ? Crm : page === 'companies' ? Companies : Offers;
  return (
    <>
      <a
        className="skip"
        href="#page"
        onClick={(e) => {
          e.preventDefault();
          focusPage();
        }}
      >
        Vai al contenuto
      </a>
      <Navigation {...screen} />
      <main>
        <div id="page" ref={pageRef} tabIndex={-1}>
          <Top {...screen} read={read} local={local} />
          {!local && (
            <p role="status" className="info">
              Salvataggio locale non disponibile. Le nuove modifiche sono temporanee.
            </p>
          )}
          <View key={epoch} {...screen} />
        </div>
      </main>
      {pending ? (
        <Drawer
          title="Registra candidatura"
          onClose={() => confirm(null)}
          footer={
            <>
              <button className="btn" onClick={() => confirm(null)}>
                Annulla
              </button>
              <button
                className="btn black"
                onClick={() => run({ ...reference(pending), kind: 'decide', status: 'sent' })}
              >
                Conferma invio
              </button>
            </>
          }
        >
          <h2>{pending.title}</h2>
          <p>{pending.co}</p>
          <p className="info">
            Hai già inviato la candidatura? Questa azione registra l’invio nella demo. Nessun dato verrà
            inviato all’azienda.
          </p>
        </Drawer>
      ) : (
        overlay && (
          <Panels
            key={JSON.stringify(overlay)}
            {...screen}
            local={local}
            reset={() => {
              persist(fresh(), true);
              go('home');
              announce({ message: 'Demo ripristinata' });
            }}
            preferences={(order, compact) => {
              persist({ ...data, order, compact });
              open(null);
              announce({ message: 'Preferenze aggiornate' });
            }}
          />
        )
      )}
      <div id="toast" className={notice ? 'show' : ''} role="status" aria-live="polite">
        {notice?.message}
        {notice?.undo && (
          <button
            onClick={() => {
              persist({ ...data, registry: notice.undo!.registry });
              announce({ message: 'Modifica annullata' });
            }}
          >
            Annulla
          </button>
        )}
      </div>
    </>
  );
}
