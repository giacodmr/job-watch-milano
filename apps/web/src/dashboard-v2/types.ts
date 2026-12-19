export type Status = 'open' | 'saved' | 'todo' | 'sent' | 'end' | 'skip' | 'auto' | 'closed' | 'changed';
export const labels: Record<Status, string> = {
  open: 'Da decidere',
  saved: 'Salvata',
  todo: 'Da candidare',
  sent: 'Inviata',
  end: 'Conclusa',
  skip: 'Scartata da me',
  auto: 'Scarto AI',
  closed: 'Chiusa',
  changed: 'Da ricontrollare',
};
export interface Activity {
  id: string;
  date: string;
  time: string;
  title: string;
}
export interface CrmData {
  stage: string;
  name: string;
  contact: string;
  note: string;
  date: string;
  outcome: string;
  log: string[];
  activities: Activity[];
}
export interface Job {
  id: string;
  revision: string;
  version: number;
  external: boolean;
  co: string;
  title: string;
  city: string;
  mode: string;
  day: number;
  fit: number | null;
  pay: string;
  est: boolean;
  yrs: string;
  why: string;
  risk: string;
  growth: string;
  summary: string;
  skills: string;
  start: Status;
  status: Status;
  history: string[];
  crm: CrmData;
}
export type Page = 'home' | 'offers' | 'archive' | 'crm' | 'companies';
export type Panel =
  | 'daily'
  | 'agenda'
  | 'monitor'
  | 'settings'
  | 'stats'
  | 'search'
  | 'alerts'
  | 'demo'
  | 'menu';
export type Overlay =
  | { kind: Panel }
  | { kind: 'company'; name: string }
  | { kind: 'job' | 'crm'; id: string }
  | null;
export interface Screen {
  jobs: Job[];
  page: Page;
  overlay: Overlay;
  filter: string; // initial tab (status or 'all'), or 'company:Visa'
  compact: boolean;
  order: 'fit' | 'date';
  go: (page: Page, filter?: string) => void;
  open: (overlay: Overlay) => void;
  decide: (job: Job, status: Status) => void; // parent confirms sent, closes dialog
  edit: (job: Job, data: CrmData, status: 'sent' | 'todo' | 'end') => void;
  add: (title: string, co: string, city: string, data: CrmData, status: 'sent' | 'todo') => void;
  toggleDensity: () => void;
}
