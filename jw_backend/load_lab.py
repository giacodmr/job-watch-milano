"""Reproducible, offline-only load lab for the isolated backend. Run as a module."""
from collections import Counter
from contextlib import contextmanager, closing
from dataclasses import replace
import json
from functools import partial
from math import ceil
import socket
import sqlite3
import time
from unittest.mock import patch

from . import budget, collection, operations, pages, runner, scheduled
from .test_archive import Memory
from .test_budget import BASE, Local, setup
from .test_collection import posting
from .test_runner import Cloud

# Proposed expansion, never used by the scheduler. Ordered by adapter for review.
ADDITIONS = (
    'Prima Assicurazioni',
    'Snam', 'Euronext', 'ING Italia', 'Accenture',
    'Scalable Capital', 'ServiceNow', 'H&M',
    'SumUp', 'Trade Republic', 'AlixPartners',
    'Octopus Energy Italy',
    'SAP', 'Valentino', 'EY / EY-Parthenon', 'Capgemini Invent',
    'Terna', 'Italgas', 'EssilorLuxottica', 'Ferrero',
)


def cohort(size):
    names = scheduled.SCALE + ADDITIONS
    if size == 89:
        names = tuple(k for k, r in collection.registry().items() if r.adapter in budget.METERED)
    if size not in (30, 89) or len(names) != size:
        raise ValueError('unexpected cohort size or registry changed')
    return operations.routes_for(names)


@contextmanager
def disconnected():
    """Process-local tripwire, including DNS. Use in a dedicated offline process."""
    attempts = []

    def deny(*args, **kwargs):
        attempts.append(True)
        raise AssertionError('Network forbidden in load lab')

    with (patch.object(socket, 'getaddrinfo', deny),
          patch.object(socket.socket, 'connect', deny),
          patch.object(socket.socket, 'connect_ex', deny),
          patch.object(socket.socket, 'sendto', deny)):
        yield
    if attempts:
        raise AssertionError('A network attempt was caught by the application')


class Meter(Local, Memory):
    """Count the client boundary including reservations, releases and metadata."""
    def __init__(self, db):
        Local.__init__(self, db)
        Memory.__init__(self)
        self.count = Counter()
        self.calls = 0

    def snapshot(self):
        self.now += 10
        return replace(BASE, observed=self.now)

    def __call__(self, req):
        self.calls += 1
        self.count['query'] += 1
        return super().__call__(req)

    def put(self, key, value):
        self.calls += 1
        self.count['put'] += 1
        return super().put(key, value)

    def get(self, key):
        self.calls += 1
        self.count['get'] += 1
        return super().get(key)

    def delete(self, key):
        self.calls += 1
        self.count['delete'] += 1
        return super().delete(key)


def inventory(turn, url, *, workday_rows, **kwargs):
    turn.spend(inventory=3)
    if 'myworkdayjobs' in url:
        start = kwargs['json']['offset']
        return dict(total=workday_rows, jobPostings=[
            posting(i + 1, location='Paris' if i < workday_rows - 3 else 'Milano')
            for i in range(start, start + 20)])
    if 'ashbyhq' in url:
        return dict(jobs=[Cloud.ashby(i) for i in range(3)])
    if 'smartrecruiters' in url:
        return dict(totalFound=3, content=[
            dict(id=str(i), name='Business Analyst', location=dict(city='Milano'))
            for i in range(3)])
    params = kwargs['params']
    for city, spec in collection.collector.AMAZON_TARGETS.items():
        if params['base_query'] == spec['probe']:
            country = sorted(spec['country_codes'])[0]
            return dict(jobs=[dict(normalized_location=f'{city}, {country}')])
    if not params['normalized_location[]'].startswith('Milan'):
        return dict(hits=0, jobs=[])
    return dict(hits=3, jobs=[dict(Cloud.amazon_row(), id_icims=str(i),
                job_path=f'/en/jobs/{i}/business-analyst') for i in range(101, 104)])


def scenario(size, changed=True, workday_rows=100):
    """Use SQLite, in-memory KV and the actual scale supervisor, with no live I/O."""
    if workday_rows not in (100, 500):
        raise ValueError("unsupported Workday scenario")
    with disconnected(), closing(sqlite3.connect(':memory:', isolation_level=None)) as db:
        setup(db)
        routes = cohort(size)
        # One addition and one text-only change per selected single-feed source.
        candidates = [k for k, r in routes.items() if r.adapter in
                      {'collect_greenhouse', 'collect_successfactors', 'collect_lever'}]
        altered = set()
        meter = Meter(db)
        limits = dict.fromkeys(('next', 'answer', 'preview', 'maintain'), scheduled.LIMIT)
        limits['tick'] = scheduled.SCALE_TICK
        host = runner.Runner(meter, meter, meter.snapshot, limits)

        def feed(turn, mapping):
            turn.spend(inventory=3)
            name = mapping['company']
            jobs = [collection.collector.compact_job(name, i, title='Business Analyst',
                    location='Milan', canonical=f'https://example.invalid/{i}')
                    for i in range(1, 4 + (name in altered))]
            return dict(jobs=jobs, coverage='VERIFIED', inventory_count=len(jobs)), True

        def details(run, routes, before):
            def load(key, job):
                before()
                text = 'Synthetic consulting strategy ' * 12
                if job['company'] in altered and key.endswith('::1'):
                    text += 'Changed responsibilities.'
                return text
            return load

        def evaluate(op, data):
            if op != 'read':
                raise AssertionError('Unexpected reader operation')
            meter.count['batches'] += 1
            return [[80, 'fit', 1, 'cv', 'junior', 'unknown', 'career',
                     'challenge', 'ok', 'growth'] for _ in data['items']]

        with (patch.object(budget, 'sleep', lambda delay: None),
              patch.object(budget.Turn, 'fetch', feed),
              patch.object(pages, "_request", partial(inventory, workday_rows=workday_rows)),
              patch.object(pages.details, 'details', details),
              patch.object(scheduled, 'exchange', evaluate),
              patch.object(scheduled, 'SCALE', tuple(routes))):
            days = []
            for index, day in enumerate(('2025-01-15', '2025-01-16')):
                meter.now = BASE.observed + index * 86400
                if index and changed:
                    altered.update(candidates[:ceil(size/10)])
                days.append(measure(host, meter, day))
        if db.execute('PRAGMA foreign_key_check').fetchall():
            raise AssertionError('Inconsistent simulation')
        return dict(sources=size, workday_rows=workday_rows, adapters=dict(Counter(r.adapter for r in routes.values())),
                    changed_sources=len(altered), days=days)


def measure(host, meter, day):
    meter.count.clear()
    windows = []
    for _ in range(32):  # offline only, continue past eight to expose a capacity gap
        meter.calls = 0
        result = scheduled.scale(host, day, meter, int(time.time()))
        windows.append(meter.calls)
        if result['state'] == 'complete' and not result.get('more_cleanup'):
            break
        if result['state'] not in ('processing', 'evaluate', 'complete'):
            raise RuntimeError((result['state'], result.get('reason')))
    else:
        raise RuntimeError('simulation did not converge')
    if result['inconsistent'] or result['queued'] or result['missing']:
        raise AssertionError('Unexpected backlog')
    count = meter.count
    if sum(windows) != sum(count[k] for k in ('query','put','get','delete')):
        raise AssertionError('Unreconciled operations')
    return dict(day=day, **{k: result[k] for k in (
                'sources_ok','observed','fresh','modified','unchanged','evaluations','receipts')},
                **{k: count[k] for k in ('query','put','get','delete','batches')},
                calls=sum(windows), windows=windows,
                min_windows=max(ceil(sum(windows)/720), ceil(count['batches']/12)))


if __name__ == '__main__':
    print(json.dumps([scenario(n, changed, rows) for n in (30, 89)
                      for changed, rows in ((False, 100), (True, 100), (True, 500))], indent=2))
