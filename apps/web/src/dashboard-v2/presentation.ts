import type { Job } from './types';

export function dailyJobs(jobs: Job[], day = 19) {
  return jobs
    .filter((j) => !j.external && j.day === day && ['open', 'saved', 'sent', 'todo'].includes(j.start))
    .sort((a, b) => (b.fit ?? -1) - (a.fit ?? -1));
}

export function agenda(jobs: Job[]) {
  return jobs
    .filter((j) => j.status === 'sent' || j.status === 'todo')
    .flatMap((job) => job.crm.activities.map((event) => ({ job, event })))
    .sort((a, b) => (a.event.date + a.event.time).localeCompare(b.event.date + b.event.time));
}

export function jobQueue(
  jobs: Job[],
  status: 'open' | 'saved' | 'todo',
  sort: 'date' | 'fit' | 'low',
  filters: Record<string, string>,
) {
  return jobs
    .filter(
      (j) =>
        j.status === status &&
        (!filters.co || j.co === filters.co) &&
        (!filters.city || j.city === filters.city) &&
        (!filters.mode || j.mode === filters.mode) &&
        (!filters.fit || (j.fit ?? -1) >= Number(filters.fit)) &&
        (!filters.day || j.day >= Number(filters.day)),
    )
    .sort((a, b) => {
      const diff = (b.fit ?? -1) - (a.fit ?? -1);
      if (sort === 'date') return b.day - a.day || diff;
      return (sort === 'low' ? -diff : diff) || b.day - a.day;
    });
}
