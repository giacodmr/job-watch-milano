"""Render private Daily snapshots as Markdown without reading or writing state."""
from collections.abc import Mapping
from datetime import date
import re
from urllib.parse import urlsplit


_STATES = {
    'complete': 'Copertura completa',
    'partial': 'Copertura parziale',
    'not_started': 'Raccolta da avviare',
    'processing': 'Elaborazione in corso',
    'evaluate': 'Valutazione in corso',
    'expired_batch': 'Valutazione da riprendere',
    'missing_jd': 'In attesa di descrizioni',
    'backoff': 'In attesa del prossimo tentativo',
    'integrity_error': 'Dati da riconciliare',
}
_UNKNOWN = {'unknown', 'unk', 'n/a', 'nd', 'n.d', 'non noto', 'non disponibile',
            'non indicato', 'non indicata', 'non dichiarato', 'non dichiarata',
            'non specificato', 'non specificata', 'sconosciuto', 'sconosciuta', '-'}
_LABELS = {
    'entry_junior': 'Junior',
    'early_mid': 'Intermedio iniziale',
    'mid': 'Intermedio',
    'senior': 'Senior',
}


def _text(value, *, limit=240):
    if not isinstance(value, str):
        return ''
    value = ' '.join(value.split())
    if value.casefold().rstrip('.') in _UNKNOWN:
        return ''
    if len(value) > limit:
        value = value[:limit].rsplit(' ', 1)[0].rstrip(' ,;:') + '…'
    value = value.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return re.sub(r'([\\`*_{}\[\]~])', r'\\\1', value)


def _score(entry):
    value = entry.get('score')
    return value if type(value) is int and 0 <= value <= 100 else None


def _count(record, key):
    value = record.get(key)
    return value if type(value) is int and value >= 0 else None


def _link(value):
    if not isinstance(value, str) or any(
        c.isspace() or ord(c) < 32 or ord(c) == 127 or c in '\\<>#' for c in value
    ):
        return ''
    try:
        parts = urlsplit(value)
        if (parts.scheme != 'https' or not parts.hostname or parts.username is not None
                or parts.password is not None or parts.port == 0):
            return ''
    except ValueError:
        return ''
    return f'<{value.replace("&", "&amp;")}>'


def _identity(entry):
    title = _text(entry.get('title'), limit=150) or 'Titolo non disponibile'
    metadata = [_text(entry.get('company'), limit=80), _text(entry.get('location'), limit=100)]
    score = _score(entry)
    if score is not None and entry.get('current_state') == 'original':
        metadata.append(f'{score}/100')
    metadata = ' · '.join(filter(None, metadata))
    return f'**{title}**' + (f' · {metadata}' if metadata else '')


def _card(entry, *, concise=False):
    lines = [f'- {_identity(entry)}']
    state = entry.get('current_state')
    if state == 'closed':
        lines.append('  - Annuncio chiuso.')
        return '\n'.join(lines)
    if state == 'changed':
        lines.append('  - Annuncio modificato dopo la valutazione. Rileggi i requisiti.')
    elif state != 'original':
        lines.append('  - Attualità dell’annuncio da verificare.')

    if not concise and state == 'original':
        reason = _text(entry.get('reason'))
        growth = _text(entry.get('growth'))
        if reason:
            lines.append(f'  - **Punti di forza** · {reason}')
        if growth and growth != reason:
            lines.append(f'  - **Prospettive** · {growth}')
        seniority = _text(entry.get('seniority'))
        screening = _text(entry.get('screening'))
        if seniority:
            seniority = _LABELS.get(seniority.casefold(), seniority)
            lines.append(f'  - **Livello e requisiti** · {seniority}')
        lines.append(f'  - **Da verificare** · {screening or "Eventuali ostacoli da chiarire nell’annuncio."}')
        salary = _text(entry.get('salary'), limit=280)
        lines.append(f'  - **Retribuzione** · {salary or "Non indicata nella valutazione."}')

    link = _link(entry.get('canonical_url'))
    lines.append(f'  - [Apri l’annuncio]({link})' if link else '  - Link all’annuncio non disponibile.')
    return '\n'.join(lines)


def _coverage(preview, report):
    state = report.get('state')
    if state == 'integrity_error':
        label = _STATES[state]
    elif preview and preview.get('partial'):
        label = 'Copertura parziale'
    elif state:
        label = _STATES.get(state, 'Copertura da verificare')
    else:
        label = 'Copertura delle fonti non disponibile'
    counts = []
    ok, expected = _count(report, 'sources_ok'), _count(report, 'expected')
    if ok is not None and expected:
        counts.append(f'fonti complete {ok}/{expected}')
    for key, name in (
        ('sources_partial', 'fonti parziali'),
        ('sources_unavailable', 'fonti indisponibili'),
        ('sources_integrity', 'fonti da riconciliare'),
        ('collecting', 'fonti ancora in raccolta'),
        ('unavailable', 'descrizioni rimaste indisponibili'),
    ):
        if count := _count(report, key):
            counts.append(f'{name} {count}')
    return f'**{label}**' + (' · ' + ' · '.join(counts) if counts else '')


def _queue(report):
    counts = []
    for key, name in (
        ('queued', 'Da valutare o rileggere'),
        ('missing', 'In attesa della descrizione'),
        ('candidates', 'Già valutati, in attesa dell’edizione'),
    ):
        if count := _count(report, key):
            counts.append(f'{name} · {count}')
    if not counts:
        return ''
    return '## Ancora in lavorazione\n\n' + '\n'.join(f'- {line}' for line in counts)


def render_daily(preview: Mapping | None, report: Mapping | None = None) -> str:
    """Format one edition; combine coverage only when the two snapshots share a date."""
    preview = preview or None
    report = report or {}
    day = (preview or report).get('day')
    try:
        edition = date.fromisoformat(day).strftime('%d/%m/%Y')
    except (TypeError, ValueError):
        edition = ''
    mismatched = preview is not None and bool(report) and day != report.get('day')
    if mismatched:
        report = {}
    sections = ['# Job Watch' + (f' · {edition}' if edition else ''), _coverage(preview, report)]
    if mismatched:
        sections.append('Il riepilogo operativo riguarda un’altra data.')
    if preview is None:
        sections.append('L’edizione non è disponibile.' if report.get('sealed')
                        else 'L’edizione non è ancora pronta.')
    else:
        new = preview.get('new', [])
        active = [entry for entry in new if entry.get('current_state') == 'original']
        stale = [entry for entry in new if entry.get('current_state') != 'original']
        scores = [_score(entry) for entry in active]
        highest = max((score for score in scores if score is not None), default=None)
        priority = [entry for entry in active if highest is not None and _score(entry) == highest]
        others = [entry for entry in active if highest is None or _score(entry) != highest]
        for heading, entries, concise in (
            ('Priorità di lettura', priority, False),
            ('Altre opportunità interessanti', others, False),
            ('Annunci da ricontrollare', stale, True),
            ('Già salvati', preview.get('saved', []), True),
        ):
            if entries:
                sections.append(f'## {heading}\n\n' + '\n\n'.join(
                    _card(entry, concise=concise) for entry in entries
                ))
        if not new:
            sections.append('Nessuna nuova opportunità da esaminare in questa edizione.')
        if handled := _count(preview, 'handled'):
            label = 'Annuncio già gestito' if handled == 1 else 'Annunci già gestiti'
            sections.append(f'**{label}** · {handled}')
    if queue := _queue(report):
        sections.append(queue)
    return '\n\n'.join(sections) + '\n'


def example():
    """A synthetic sample suitable for offline previews."""
    day = '2026-04-14'
    priority = dict(
        title='Commercial Strategy Analyst', company='Asteria Retail', location='Milano · Ibrido',
        score=91, current_state='original', canonical_url='https://careers.example.invalid/asteria/101',
        reason='Pricing e pianificazione commerciale con responsabilità sulle analisi di marginalità.',
        growth='Possibilità di seguire il piano commerciale di una categoria.',
        seniority='3 anni di esperienza in analisi commerciale.',
        screening='Verifica quanto pesa l’esperienza diretta nel retail.',
        salary='RAL fissa dichiarata tra 42.000 e 48.000 €.',
    )
    other = dict(
        title='Marketplace Planning Specialist', company='Vela Market', location='Roma · Ibrido',
        score=78, current_state='original', canonical_url='https://careers.example.invalid/vela/204',
        reason='Analisi dell’assortimento e dei risultati dei venditori.',
        seniority='Esperienza di 2–4 anni in pianificazione.',
        screening='Chiarisci il livello di SQL richiesto e i giorni in sede.',
        salary='unknown',
    )
    modified = dict(
        title='Business Performance Analyst', company='Riva Mobility', location='Milano',
        score=81, current_state='changed', canonical_url='https://careers.example.invalid/riva/309',
    )
    saved = dict(
        title='Revenue Planning Analyst', company='Faro Foods', location='Milano',
        score=84, current_state='original', canonical_url='https://careers.example.invalid/faro/118',
    )
    preview = dict(day=day, partial=True, new=[priority, modified, other], saved=[saved], handled=1)
    report = dict(day=day, sealed=1, complete=False, state='partial', expected=18, sources_ok=16,
                  sources_partial=1, sources_unavailable=1, unavailable=2,
                  queued=0, missing=0, candidates=0)
    return render_daily(preview, report).replace('\n\n', '\n\n*Esempio sintetico*\n\n', 1)


if __name__ == '__main__':
    print(example(), end='')
