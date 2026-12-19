import unittest

from .daily_format import example, render_daily


DAY = '2026-04-14'


def item(title, score, **fields):
    entry = dict(company='Asteria', location='Milano', title=title, score=score,
                 canonical_url='https://careers.example.invalid/roles/1', current_state='original')
    return dict(entry, **fields)


def preview(*entries, **fields):
    edition = dict(day=DAY, new=list(entries), saved=[], partial=False, handled=0)
    return dict(edition, **fields)


class DailyFormatTests(unittest.TestCase):
    def test_editorial_priority_preserves_selection_and_ties(self):
        rendered = render_daily(preview(item('Prima', 92), item('Seconda', 92), item('Terza', 70)))
        priority, others = rendered.split('## Altre opportunità interessanti')
        self.assertIn('## Priorità di lettura', priority)
        self.assertLess(priority.index('Prima'), priority.index('Seconda'))
        self.assertIn('Terza', others)
        self.assertEqual(rendered.count('Apri l’annuncio'), 3)
        self.assertNotIn('## Priorità', render_daily(preview(item('Da leggere', None))))

    def test_notes_do_not_promote_salary_inferences(self):
        rendered = render_daily(preview(
            item('Pianificazione', 88, reason='Analisi dei margini', screening='Verifica i turni',
                 seniority='3 anni', growth='Responsabilità di categoria', salary='OTE di 60.000 €'),
            item('Strategia', 81, salary='unknown'),
        ))
        self.assertIn('**Punti di forza** · Analisi dei margini', rendered)
        self.assertIn('**Da verificare** · Verifica i turni', rendered)
        self.assertIn('**Livello e requisiti** · 3 anni', rendered)
        self.assertIn('**Prospettive** · Responsabilità di categoria', rendered)
        self.assertIn('**Retribuzione** · OTE di 60.000 €', rendered)
        self.assertIn('Non indicata nella valutazione', rendered)
        self.assertNotIn('RAL', rendered)
        self.assertNotIn('Ancora in lavorazione', rendered)

    def test_freshness_and_decisions(self):
        rendered = render_daily(preview(
            item('Chiusa', 98, current_state='closed', canonical_url='https://closed.example.invalid/'),
            item('Modificata', 97, current_state='changed', reason='Motivazione superata'),
            saved=[item('Salvata', 100)], handled=2, already_handled=[item('Storico', 100)],
        ))
        self.assertNotIn('## Priorità', rendered)
        self.assertIn('Annuncio chiuso', rendered)
        self.assertIn('Annuncio modificato dopo la valutazione', rendered)
        self.assertNotIn('Motivazione superata', rendered)
        self.assertNotIn('closed.example.invalid', rendered)
        self.assertIn('## Già salvati', rendered)
        self.assertIn('**Annunci già gestiti** · 2', rendered)
        self.assertNotIn('Storico', rendered)

    def test_link_preserves_https_and_escapes_md(self):
        url = 'https://careers.example.invalid/a(b)?c=d&lang=it&text=a%20b'
        rendered = render_daily(preview(item('[Ruolo] <script>\n## Titolo', 90, canonical_url=url)))
        self.assertIn(r'\[Ruolo\] &lt;script&gt; ## Titolo', rendered)
        self.assertIn('[Apri l’annuncio](<https://careers.example.invalid/a(b)?c=d&amp;lang=it&amp;text=a%20b>)',
                      rendered)
        for unsafe in ('javascript:alert(1)', 'http://careers.example.invalid', 'https://',
                       'https://@careers.example.invalid', 'https://careers.example.invalid#x',
                       'https://careers.example.invalid/a\nb', 'https://careers.example.invalid/>',
                       'https://careers.example.invalid:99999'):
            with self.subTest(url=unsafe):
                rendered = render_daily(preview(item('Ruolo', 90, canonical_url=unsafe)))
                self.assertIn('Link all’annuncio non disponibile', rendered)
                self.assertNotIn(unsafe, rendered)

    def test_closed_partial_empty_and_open_queue(self):
        partial = render_daily(preview(partial=True), dict(
            day=DAY, state='partial', expected=7, sources_ok=5, sources_partial=1,
            sources_unavailable=1, unavailable=3, queued=0, missing=0,
        ))
        self.assertIn('Nessuna nuova opportunità', partial)
        self.assertIn('Copertura parziale', partial)
        self.assertIn('fonti complete 5/7', partial)
        self.assertIn('descrizioni rimaste indisponibili 3', partial)
        self.assertNotIn('Ancora in lavorazione', partial)
        pending = render_daily(None, dict(day=DAY, state='evaluate', queued=3, missing=2, candidates=1))
        self.assertIn('L’edizione non è ancora pronta', pending)
        self.assertIn('## Ancora in lavorazione', pending)
        self.assertIn('Da valutare o rileggere · 3', pending)
        self.assertIn('In attesa della descrizione · 2', pending)
        self.assertIn('Già valutati, in attesa dell’edizione · 1', pending)
        self.assertNotIn('Nessuna nuova opportunità', pending)

    def test_selected_doubts_and_operational_queue_are_independent(self):
        rendered = render_daily(preview(
            item('Attuale', 89, screening='Richiesta di trasferta da verificare'),
            item('Modificata', 91, current_state='changed'),
        ), dict(day=DAY, state='evaluate', queued=3, missing=1))
        selected, queue = rendered.split('## Ancora in lavorazione')
        self.assertIn('Richiesta di trasferta da verificare', selected)
        self.assertIn('Annuncio modificato dopo la valutazione', selected)
        self.assertNotIn('Modificata', queue)
        self.assertNotIn('trasferta', queue)
        self.assertIn('Da valutare o rileggere · 3', queue)
        self.assertIn('In attesa della descrizione · 1', queue)

    def test_coverage_from_a_different_day_is_not_combined(self):
        rendered = render_daily(preview(), dict(day='2026-04-15', state='complete', queued=30))
        self.assertIn('14/04/2026', rendered)
        self.assertIn('riepilogo operativo riguarda un’altra data', rendered)
        self.assertNotIn('Copertura completa', rendered)
        self.assertNotIn('30', rendered)
        self.assertIn('Copertura completa', render_daily(preview(), dict(day=DAY, state='complete')))

    def test_example_is_explicitly_synthetic(self):
        rendered = example()
        self.assertIn('Esempio sintetico', rendered)
        self.assertIn('RAL fissa dichiarata tra 42.000 e 48.000 €', rendered)
        self.assertTrue(all('example.invalid' in line for line in rendered.splitlines()
                            if '[Apri l’annuncio]' in line))


if __name__ == '__main__':
    unittest.main()
