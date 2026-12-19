import { Brand, Icon } from './ui';
import type { Page, Screen } from './types';

export const names: Record<Page, string> = {
  home: 'Home',
  offers: 'Opportunità',
  crm: 'Candidature',
  companies: 'Aziende',
  archive: 'Archivio',
};
const main = [
  ['home', 'home'],
  ['offers', 'bag'],
  ['crm', 'apps'],
  ['companies', 'building'],
] as const;
const other = [
  ['daily', 'daily', 'Daily'],
  ['archive', 'archive', 'Archivio'],
  ['monitor', 'activity', 'Monitoraggio'],
  ['settings', 'filter', 'Impostazioni'],
] as const;

export function Navigation({ jobs, page, go, open }: Screen) {
  const pending = jobs.filter((j) => j.status === 'open').length;
  const primary = (mobile: boolean) =>
    main.map(([key, icon]) => {
      const active = page === key || (mobile && key === 'offers' && page === 'archive');
      return (
        <button
          key={key}
          className={(mobile ? '' : 'navbtn ') + (active ? 'on' : '')}
          aria-current={active ? 'page' : undefined}
          title={names[key]}
          aria-label={names[key]}
          onClick={() => go(key)}
        >
          <Icon name={icon} />
          {mobile ? names[key] : <span>{names[key]}</span>}
          {!mobile && key === 'offers' && <span className="count">{pending}</span>}
        </button>
      );
    });
  return (
    <>
      <aside id="rail">
        <div className="brand">
          <Brand />
        </div>
        <button
          className="navbtn search"
          title="Cerca"
          aria-label="Cerca"
          onClick={() => open({ kind: 'search' })}
        >
          <Icon name="search" />
          <span>Cerca…</span>
          <span className="key">⌘ K</span>
        </button>
        <nav aria-label="Sezioni principali">{primary(false)}</nav>
        <nav aria-label="Strumenti">
          <div className="asidecap">Strumenti</div>
          {other.map(([key, icon, title]) => (
            <button
              key={key}
              className={'navbtn ' + (key === page ? 'on' : '')}
              title={title}
              aria-label={title}
              aria-current={key === page ? 'page' : undefined}
              onClick={() => (key === 'archive' ? go(key) : open({ kind: key }))}
            >
              <Icon name={icon} />
              <span>{title}</span>
              {key === 'monitor' && <span className="dot" />}
            </button>
          ))}
        </nav>
        <div className="user">
          <button
            className="flex"
            aria-label="Preferenze personali"
            onClick={() => open({ kind: 'settings' })}
          >
            <span className="avatar">G</span>
            <span className="grow">
              <b>Profilo demo</b>
              <br />
              <small>Spazio personale</small>
            </span>
            <Icon name="dots" />
          </button>
        </div>
      </aside>
      <nav id="bottom" aria-label="Navigazione mobile">
        {primary(true)}
        <button onClick={() => open({ kind: 'menu' })}>
          <Icon name="menu" />
          Altro
        </button>
      </nav>
    </>
  );
}
export function Top({ page, go, open, read, local }: Screen & { read: boolean; local: boolean }) {
  return (
    <div className="between top">
      <div className="flex desktop">
        <button className="crumbhome" onClick={() => go('home')}>
          Spazio personale
        </button>
        <Icon name="right" />
        <span className="crumb">{names[page]}</span>
      </div>
      <div className="brand mobile">
        <Brand />
      </div>
      <div className="flex actions">
        <button
          className="demo"
          aria-label="Opzioni e ripristino demo"
          onClick={() => open({ kind: 'demo' })}
        >
          {local ? 'Dati demo' : 'Demo temporanea'}
        </button>
        <span className="divider" />
        <button
          className="ico"
          data-a="search"
          aria-label="Cerca posizione"
          onClick={() => open({ kind: 'search' })}
        >
          <Icon name="search" />
        </button>
        <button className="ico bell" aria-label="Notifiche" onClick={() => open({ kind: 'alerts' })}>
          <Icon name="bell" />
          {!read && <span className="dot" />}
        </button>
      </div>
    </div>
  );
}
