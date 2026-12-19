"""Conservative structured detail reader for mapped official careers pages."""
from html.parser import HTMLParser
import json
import re
from urllib.parse import unquote, urlsplit, quote

import collector
from enrich_semantic_jds import clean_html

ADAPTERS = frozenset({'collect_amazon','collect_prima_official','collect_successfactors'})


def endpoint(route, job, sid):
    url = job['canonical_url']
    parsed = urlsplit(url)
    host = route.bucket
    path = unquote(parsed.path)
    if (parsed.scheme!='https' or parsed.netloc!=host or parsed.fragment
            or not re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,}',host)
            or re.search(r'[\\%\x00-\x1f?#]',path) or set(path.split('/')) & {'.','..'}):
        raise FileNotFoundError('unverified posting origin')
    if route.adapter=='collect_amazon':
        match = re.fullmatch(r'/[a-z]{2}(?:-[A-Za-z]{2})?/jobs/(\d+)(?:/[^/]*)?/?',path)
        ok = host=='www.amazon.jobs' and match and match[1]==sid
    elif route.adapter=='collect_prima_official':
        match = re.fullmatch(r'/it/carriere/offerte-lavoro/([a-zA-Z0-9_-]+)/?',path)
        ok = host=='www.helloprima.com' and match and match[1]==sid
    else:
        ok = (route.adapter=='collect_successfactors' and path.startswith('/job/')
              and collector.sf_job_source_id(url)==sid)
    if not ok:
        raise FileNotFoundError('unverified posting identity')
    return host, quote(path), sid


class Blocks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.collecting = False
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        if tag=='script':
            self.collecting = (dict(attrs).get('type') or '').lower()=='application/ld+json'

    def handle_data(self, data):
        if self.collecting:
            self.blocks.append(data)

    def handle_endtag(self, tag):
        if tag=='script':
            self.collecting = False


def extract(raw, job, sid):
    parser = Blocks()
    parser.feed(raw.decode('utf-8'))
    parser.close()
    canonical = urlsplit(job['canonical_url'])
    matches = set()
    for block in parser.blocks:
        try:
            data = json.loads(block)
        except ValueError:
            continue
        nodes = data if isinstance(data,list) else [data]
        for root in nodes:
            if not isinstance(root,dict):
                continue
            for item in root.get('@graph') or [root]:
                if not isinstance(item,dict) or item.get('@type')!='JobPosting':
                    continue
                title = clean_html(item.get('title')).casefold()
                if not title or title != clean_html(job['title']).casefold():
                    continue
                url = item.get('url')
                if url:
                    linked = urlsplit(url)
                    if (linked.scheme!='https' or linked.netloc!=canonical.netloc or
                            unquote(linked.path).rstrip('/')!=unquote(canonical.path).rstrip('/')):
                        continue
                else:
                    identifier = item.get('identifier')
                    if isinstance(identifier,dict):
                        identifier = identifier.get('value')
                    if str(identifier or '')!=sid:
                        continue
                body = item.get('description')
                if isinstance(body,str):
                    text = ' '.join(clean_html(body).split())
                    if len(text)>=120:
                        matches.add(text)
    if len(matches)!=1:
        raise ValueError('missing or ambiguous JobPosting')
    return matches.pop()
