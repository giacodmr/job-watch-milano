import { z } from 'zod';
import { sampleJobs } from './demo';
import { createRegistry, type Registry } from './registry';
import { labels, type Status } from './types';

const key = 'job-watch:react:demo:2';
const status = z.enum(Object.keys(labels) as [Status, ...Status[]]);
const text = z.string();
const strings = z.array(text);
const crm = z.object({
  name: text,
  contact: text,
  stage: text,
  note: text,
  date: text,
  outcome: text,
  log: strings,
  activities: z.array(z.object({ id: text, title: text, date: z.iso.date(), time: text })),
});
const job = z.object({
  id: text,
  revision: text,
  version: z.number().int().nonnegative(),
  external: z.boolean(),
  co: text,
  title: text,
  mode: text,
  city: text,
  day: z.number(),
  fit: z.number().nullable(),
  pay: text,
  est: z.boolean(),
  yrs: text,
  why: text,
  risk: text,
  growth: text,
  summary: text,
  skills: text,
  start: status,
  status,
  history: strings,
  crm,
});
export const demoSchema = z.object({
  registry: z.object({
    jobs: z.array(job).nonempty(),
    receipts: z.array(
      z.object({
        operation: text,
        id: text,
        revision: text,
        version: z.number(),
        kind: z.enum(['add', 'decide', 'edit']),
        status,
        channel: z.enum(['chat', 'dashboard']),
      }),
    ),
  }),
  order: z.enum(['fit', 'date']),
  compact: z.boolean(),
  read: z.boolean(),
});
export interface Demo {
  registry: Registry;
  order: 'fit' | 'date';
  compact: boolean;
  read: boolean;
}
export function fresh(): Demo {
  return { registry: createRegistry(sampleJobs()), order: 'fit', compact: false, read: false };
}
export function load() {
  try {
    const raw = localStorage.getItem(key);
    return { data: raw ? demoSchema.parse(JSON.parse(raw)) : fresh(), local: true };
  } catch {
    return { data: fresh(), local: false };
  }
}
// The v2 snapshot is no longer authoritative after the first durable import.
// Only a user-confirmed reset may remove that legacy copy.
export function clearLegacy() {
  try {
    localStorage.removeItem(key);
  } catch {
    /* Storage can be blocked independently of IndexedDB. */
  }
}
export function save(value: Demo) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}
