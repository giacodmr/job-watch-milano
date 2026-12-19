import { useLayoutEffect, useRef, type ReactNode } from 'react';
const paths = {
  home: 'M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-8H9v8H4a1 1 0 0 1-1-1Z',
  bag: 'M4 7h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V9q0-2 2-2M8 7V5q0-2 2-2h4q2 0 2 2v2M2 12q10 5 20 0M12 13v3',
  apps: 'M6 4h3m6 0h3q2 0 2 2v14q0 2-2 2H6q-2 0-2-2V6q0-2 2-2M9 2h6v4H9zM8 11h8m-8 5h5',
  building: 'M3 21h18M5 21V4q0-2 2-2h8v19m0-14h4v14M9 6h2M9 10h2M9 14h2M9 18h2',
  cal: 'M4 5h16q2 0 2 2v12q0 2-2 2H4q-2 0-2-2V7q0-2 2-2M7 3v4m10-4v4M2 10h20M7 14h1m4 0h1m4 0h1M7 17h1m4 0h1',
  daily: 'M3 4h14v14q0 3 2 3H5q-2 0-2-2ZM17 9h4v10q0 2-2 2M7 8h6m-6 4h6m-6 4h4',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  bookmark: 'M6 3h12q1 0 1 1v17l-7-5-7 5V4q0-1 1-1Z',
  bell: 'M4 18q-1 0 0-2c2-2 2-4 2-7a6 6 0 1 1 12 0c0 3 0 5 2 7q1 2 0 2ZM10 21q2 2 4 0',
  filter: 'M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0m6 10a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  activity: 'M2 12h5l4-9 4 18 3-9h4',
  archive: 'M3 4h18v5H3zM5 9v11h14V9M10 13h4',
  right: 'm9 6 6 6-6 6',
  back: 'm15 6-6 6 6 6',
  down: 'm6 9 6 6 6-6',
  desc: 'M12 4v16m-6-6 6 6 6-6',
  asc: 'M12 20V4m-6 6 6-6 6 6',
  x: 'M5 5l14 14m0-14L5 19',
  plus: 'M4 12h16M12 4v16',
  reset: 'M4 10a8 8 0 1 1 1 7M4 4v6h6',
  menu: 'M3 6h18M3 12h18M3 18h18',
  check: 'm5 13 4 4 10-10',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  dots: 'M5 12h.2M12 12h.2M19 12h.2',
};

export function Icon({ name }: { name: string }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={name === 'dots' ? 3 : 1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name as keyof typeof paths]} />
    </svg>
  );
}
export function Brand() {
  return (
    <>
      <svg aria-hidden="true" viewBox="0 0 32 32">
        {Array.from({ length: 10 }, (_, i) => (
          <path
            key={i}
            fill="currentColor"
            transform={`rotate(${i * 36} 16 16)`}
            d="M13.45 0h5.1l-.9 13.6h-3.3Z"
          />
        ))}
        <circle cx="16" cy="16" r="4" />
      </svg>
      <span translate="no">Job Watch</span>
    </>
  );
}
const marks: Record<string, ReactNode> = {
  Mastercard: (
    <>
      <circle cx="15" cy="20" r="10" fill="#ec001b" />
      <circle cx="25" cy="20" r="10" fill="#ff9e13" />
      <path fill="#ff5b00" d="M20 11.34a10 10 0 0 1 0 17.32 10 10 0 0 1 0-17.32" />
    </>
  ),
  Amazon: (
    <>
      <text x="12" y="25" fontSize="29" fontFamily="Georgia" fontWeight="bold">
        a
      </text>
      <path d="M6 26Q19 37 33 26Q22 32 6 26M28 25q4-2 7 0l-2 5v-4z" fill="#f90" />
    </>
  ),
  Nike: (
    <>
      <path d="M9 13Q1 23 5 27Q8 30 16 26L37 15L15 21Q6 24 9 13" />
    </>
  ),
  Visa: (
    <>
      <rect width="40" height="40" fill="#18339a" />
      <text
        x="20"
        y="25"
        textAnchor="middle"
        fill="white"
        fontSize="14"
        fontFamily="Arial"
        fontWeight="900"
        fontStyle="italic"
      >
        VISA
      </text>
    </>
  ),
  Prima: (
    <>
      <rect width="40" height="40" fill="#6534c4" />
      <text x="20" y="23.5" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="white">
        Prima
      </text>
    </>
  ),
  SAP: (
    <>
      <path fill="#078cd5" d="M2 12H38L22 28H2Z" />
      <text x="3" y="24" fontSize="12" fontWeight="bold" fill="white">
        SAP
      </text>
    </>
  ),
  Adyen: (
    <>
      <rect width="40" height="40" fill="#09a955" />
      <text x="20" y="23" textAnchor="middle" fontSize="10.6" fontWeight="700" fill="white">
        adyen
      </text>
    </>
  ),
  Qonto: (
    <>
      <rect width="40" height="40" fill="#262428" />
      <path stroke="white" strokeWidth="2.8" fill="none" d="M17 29H9V10h21v19h-6l-7-8m3-4 5 6" />
    </>
  ),
  Revolut: (
    <>
      <text x="20" y="30" textAnchor="middle" fontSize="29" fontWeight="700">
        R
      </text>
    </>
  ),
  'Roland Berger': (
    <>
      <rect width="40" height="40" fill="#113b78" />
      <text x="20" y="26" textAnchor="middle" fontWeight="bold" fontSize="16" fill="white">
        RB
      </text>
    </>
  ),
};
export function Logo({ name }: { name: string }) {
  return (
    <span aria-hidden="true" className="logo">
      {Object.hasOwn(marks, name) ? (
        <svg viewBox="0 0 40 40">{marks[name]}</svg>
      ) : (
        <b>{name.slice(0, 2).toUpperCase()}</b>
      )}
    </span>
  );
}

export function Drawer({
  title,
  onClose,
  footer,
  children,
}: {
  title: string;
  onClose: () => void;
  footer?: ReactNode;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const el = ref.current!;
    el.showModal();
    const focus =
      title === 'Cerca' && window.matchMedia('(pointer: fine)').matches
        ? el.querySelector('input')
        : el.querySelector('button');
    focus?.focus({ preventScroll: true });
    return () => el.close();
  }, []);
  useLayoutEffect(() => {
    ref.current?.querySelector('.dbody')?.scrollTo(0, 0);
  }, [title]);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget && e.clientX < e.currentTarget.getBoundingClientRect().left)
          onClose();
      }}
    >
      <header className="between dhead">
        <b>{title}</b>
        <button type="button" className="ico" aria-label="Chiudi" onClick={onClose}>
          <Icon name="x" />
        </button>
      </header>
      <div className="dbody body">{children}</div>
      {footer && <footer className="dfoot">{footer}</footer>}
    </dialog>
  );
}
