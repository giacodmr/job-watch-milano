"""Simulated HTML responses from mapped hosts only."""
from dataclasses import replace
import json
import sqlite3
import unittest
from unittest.mock import patch

import requests
from . import backend as b, budget, collection as c, details, postings
from .test_archive import Memory,reply
from .test_budget import BASE, WORK, Local, setup
from .test_collection import route, DAY

CASES = (
    ('Amazon','Amazon Jobs','www.amazon.jobs','/en/jobs/12345/strategy','12345'),
    ('Prima Assicurazioni','Workable','www.helloprima.com','/it/carriere/offerte-lavoro/strategy','strategy'),
    ('Example','SuccessFactors','jobs.example.invalid','/job/Milan-Analyst/98765/','98765'),
)


def fixture(name,family,host,path,sid):
    mapped=route(name,family,host=host)
    mapped.mapping['ats']['inventory_url']='https://'+host+'/search/'
    mapped=replace(mapped,adapter=c.collector.choose(mapped.mapping).__name__)
    url='https://'+host+path
    job=dict(company=name,canonical_url=url,title='Business Analyst')
    schema={'@type':'JobPosting','title':job['title'],'url':url,
            'description':'<p>'+'strategy and pricing '*10+'</p>'}
    return mapped,job,schema


def render(*schemas):
    return ('<script type="application/ld+json">'+json.dumps({'@graph':list(schemas)})
            +'</script>').encode()


class Structured(unittest.TestCase):
    def test_verified_paths_and_titles(self):
        for case in CASES:
            name,_,host,path,sid=case
            mapped,job,schema=fixture(*case)
            self.assertIn(mapped.adapter,postings.ADAPTERS)
            self.assertEqual(details.endpoint(mapped,name+'::'+sid,job),(host,path,sid))
            for invalid in ('https://other.invalid'+path,'https://'+host+'/../'+path,
                            'https://'+host+'/search/', 'http://'+host+path):
                self.assertRaises(FileNotFoundError,details.endpoint,mapped,name+'::'+sid,
                                  dict(job,canonical_url=invalid))
            self.assertRaises(FileNotFoundError,details.endpoint,mapped,name+'::wrong',job)
            response=reply({})
            response.iter_content.return_value=[render(schema)]
            load=details.details(lambda req:[],{name:mapped})
            with patch.object(requests,'get',return_value=response) as http:
                self.assertIn('pricing',load(name+'::'+sid,job))
                self.assertEqual(http.call_args.args[0],job['canonical_url'])
                self.assertFalse(http.call_args.kwargs['allow_redirects'])

    def test_unrelated_or_conflicting_content(self):
        _,job,schema=fixture(*CASES[0])
        for raw in (render(dict(schema,title='Other')),render(dict(schema,description='short')),
                    render(dict(schema,url='https://other.invalid/job')),
                    render(schema,dict(schema,description='conflict '*40)),
                    render(dict(schema,url=None,identifier={'value':'666'})),
                    b'<html>Access denied</html>'):
            self.assertRaises(ValueError,postings.extract,raw,job,'12345')
        no_url=dict(schema,url=None,identifier={'value':'12345'})
        self.assertIn('pricing',postings.extract(render(no_url),job,'12345'))

    def test_amazon_429_reaches_d1(self):
        db=sqlite3.connect(':memory:',isolation_level=None)
        self.addCleanup(db.close)
        setup(db)
        client=Local(db)
        mapped,_,_=fixture(*CASES[0])
        routes={'Amazon':mapped}
        client(c.start(DAY,routes))
        response=requests.Response()
        response.status_code=429
        response._content=b''
        response._content_consumed=True
        response.headers['Retry-After']='1800'
        with patch.object(budget,'sleep'),patch.object(requests.adapters.HTTPAdapter,'send',
                                                       return_value=response) as http:
            turn=budget.reserve(client,Memory(),BASE,WORK)
            result=turn.collect(DAY,routes)[0]
            self.assertEqual((result['outcome'],result['code']),('retry','HTTP_429'))
            self.assertEqual(http.call_count,1)
            self.assertEqual(turn.used.inventory,3)
            self.assertIsNone(c.take(turn,DAY))

    def test_amazon_visible_sections_require_matching_identity_and_requirements(self):
        _,job,_=fixture(*CASES[0])
        page = ('<h1>Business Analyst</h1>Job ID: 12345 | Example<h2>Description</h2>'
                + 'analyse commercial performance '*6
                + '<script>ignore this</script><h2>Basic Qualifications</h2>Excel'
                + '<h2>Preferred Qualifications</h2>SQL and BI<h2>Job details</h2>Other jobs')
        text = postings.extract(page.encode(),job,'12345')
        self.assertIn('Basic Qualifications Excel Preferred Qualifications SQL and BI',text)
        self.assertNotIn('ignore this',text)
        self.assertNotIn('Other jobs',text)
        for marker in ('Job ID: 12345','Business Analyst','Basic Qualifications','Job details','Excel'):
            self.assertRaises(ValueError,postings.extract,page.replace(marker,'').encode(),job,'12345')

    def test_prima_scoped_body_instead_of_truncated_intro(self):
        _,job,node=fixture(*CASES[1])
        intro = 'Test strategy and development '*6
        node.pop('url')
        node.update(description=intro,hiringOrganization={'name':'Prima'})
        page = ('<link rel="canonical" href="'+job['canonical_url']+'">'
                +'<h1>Business Analyst</h1><h2>Descrizione del lavoro</h2>'
                +intro+'<p>Cosa cerchiamo:</p><li>Analisi di mercato</li>'
                +'<h2>Informazioni</h2><p>Retribuzione</p><p>40.000 €</p><p>annui</p>')
        raw=render(node)+page.encode()
        result=postings.extract(raw,job,'strategy')
        self.assertIn('Analisi di mercato',result)
        self.assertIn('40.000 €',result)
        for marker in ('canonical','Cosa cerchiamo','Informazioni','Business Analyst'):
            self.assertRaises(ValueError,postings.extract,render(node)+page.replace(marker,'').encode(),job,'strategy')
        self.assertRaises(ValueError,postings.extract,render(node,node)+page.encode(),job,'strategy')
