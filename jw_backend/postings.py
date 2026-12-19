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


class Sections(HTMLParser):
    """Visible text bounded by the headings of the two reviewed first-party templates."""
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.heading = None
        self.headings = []
        self.words = []
        self.canonicals = []

    def handle_starttag(self,tag,attrs):
        values = dict(attrs)
        if tag in ('style','script','noscript','template'):
            self.skip += 1
        if self.skip:
            return
        if tag=='link' and values.get('rel')=='canonical':
            self.canonicals.append(values.get('href'))
        if tag in ('h1','h2'):
            self.heading = len(self.words)

    def handle_endtag(self,tag):
        if tag in ('style','script','noscript','template'):
            self.skip = max(0,self.skip-1)
        if not self.skip and tag in ('h1','h2') and self.heading is not None:
            self.headings.append((tag,' '.join(self.words[self.heading:]),self.heading,len(self.words)))
            self.heading = None

    def handle_data(self,data):
        if not self.skip and data.strip():
            self.words.append(' '.join(data.split()))

    def section(self, name):
        start, = [(i,j) for tag,title,i,j in self.headings if tag=='h2' and title==name]
        return start

    def full(self, job, sid, nodes):
        title, = [s for tag,s,_,_ in self.headings if tag=='h1']
        if title.casefold()!=' '.join(job['title'].split()).casefold():
            raise ValueError('title mismatch')
        url = urlsplit(job['canonical_url'])
        if url.netloc=='www.amazon.jobs':
            a,basic,pref,end = map(self.section,('Description','Basic Qualifications',
                                                   'Preferred Qualifications','Job details'))
            ids = [m[1] for v in self.words[:a[0]] if (m:=re.match(r'^Job ID:\s*([0-9]+)\b',v))]
            if (ids!=[sid] or not re.fullmatch(r'/[a-z]{2}(?:-[a-zA-Z]{2})?/jobs/'+re.escape(sid)+r'(?:/[^/]*)?/?',url.path)
                    or not a[1]<basic[0]<basic[1]<pref[0]<pref[1]<end[0]):
                raise ValueError('unverified Amazon sections')
            text = self.words[a[1]:end[0]]
        elif url.netloc=='www.helloprima.com':
            node, = nodes
            start,end = self.section('Descrizione del lavoro'),self.section('Informazioni')
            if (self.canonicals!=[job['canonical_url']] or url.path.rstrip('/').split('/')[-1]!=sid
                    or node.get('hiringOrganization',{}).get('name')!='Prima'
                    or node.get('title')!=title or node.get('url') not in (None,job['canonical_url'])
                    or node.get('identifier') is not None or start[1]>=end[0]):
                raise ValueError('unverified Prima identity')
            text = self.words[start[1]:end[0]]
            intro = ' '.join(clean_html(node['description']).split())
            if (not intro or not ' '.join(text).startswith(intro[:80])
                    or not any(v.casefold().startswith(('cosa cerchiamo','what we’re looking for',
                                                       "what we're looking for","requirements","requisiti")) for v in text)):
                raise ValueError('incomplete Prima sections')
            info = self.words[end[1]:end[1]+14]
            if 'Retribuzione' in info:
                i = info.index('Retribuzione')
                text += info[i:i+3]
        else:
            raise ValueError('unknown template')
        result = ' '.join(text)
        if len(result)<120:
            raise ValueError('short posting')
        return result


def extract(raw, job, sid):
    parser = Blocks()
    parser.feed(raw.decode('utf-8'))
    parser.close()
    canonical = urlsplit(job['canonical_url'])
    sections = Sections()
    sections.feed(raw.decode('utf-8'))
    sections.close()
    matches = set()
    nodes = []
    for block in parser.blocks:
        try:
            data = json.loads(block)
        except ValueError:
            continue
        roots = data if isinstance(data,list) else [data]
        for root in roots:
            if not isinstance(root,dict):
                continue
            for item in root.get('@graph') or [root]:
                if not isinstance(item,dict) or item.get('@type')!='JobPosting':
                    continue
                nodes.append(item)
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
    if sections.headings and canonical.netloc in ('www.amazon.jobs','www.helloprima.com'):
        return sections.full(job,sid,nodes)
    if len(matches)!=1:
        raise ValueError('missing or ambiguous JobPosting')
    return matches.pop()
