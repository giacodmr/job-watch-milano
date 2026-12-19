# Formato della Daily privata

La Daily usa Markdown a colonna singola. Ogni scheda mette in apertura ruolo, azienda, sede e punteggio. Il riepilogo di copertura compare sopra le opportunità, così una giornata parziale è riconoscibile anche quando la selezione è vuota.

`render_daily(preview, report)` riceve i risultati di `daily.preview(...)` e, quando disponibile, `operations.report(...)` per la stessa data. Il renderer restituisce una stringa Markdown e usa solo la libreria standard. L’integrazione con un canale di consegna è fuori ambito.

## Lettura e priorità

- **Priorità di lettura** mostra le novità con il punteggio più alto tra le revisioni che corrispondono ancora a quella valutata. Gli ex aequo restano insieme. **Altre opportunità interessanti** conserva le altre novità e l’ordine della preview. La priorità è editoriale e non introduce soglie di ammissione.
- `reason` e `growth` forniscono in breve le ragioni di interesse e le prospettive. `seniority` e `screening` mostrano il livello indicato e gli eventuali ostacoli da verificare. Sono note di valutazione, con due righe distinte per distinguere livello e screening.
- **Retribuzione** riporta `salary` con la sua formulazione, anche quando si tratta di OTE o di un valore non fisso. Un valore assente è indicato come tale. La preview espone una sintesi testuale, senza una RAL strutturata o un indicatore di conferma. La Daily quindi mostra una RAL quando la nota la indica e non converte stime o tetti in una RAL.
- **Annunci da ricontrollare** raccoglie le novità modificate o chiuse, con una nota di attualità. Per revisioni cambiate non si riutilizzano punteggio e valutazione precedenti. Gli annunci chiusi non hanno un link di candidatura. Per gli altri si usa l’URL canonico HTTPS, con alternativa testuale se non si può rappresentare come link sicuro. Il link non viene interrogato.
- **Già salvati** usa schede ridotte. Le azioni già registrate compaiono solo come totale `handled`, anche se una preview storica espone `already_handled`.

## Copertura e stato

`operations.report` fornisce lo stato operativo e, quando disponibili, i conteggi aggregati delle fonti. Una preview senza report può indicare che l’edizione è parziale tramite `partial`. Se le date differiscono, la Daily segnala la discrepanza e omette il riepilogo operativo fuori data.

**Ancora in lavorazione** usa i conteggi `queued`, `missing` e `candidates`. Questi descrivono lavoro operativo e restano separati dai dubbi della valutazione già conclusa. `unavailable` indica invece descrizioni rimaste indisponibili e compare nella copertura. Una preview assente indica che l’edizione non è disponibile. Una preview presente con `new` vuoto indica che non ci sono nuove opportunità da esaminare in quell’edizione.

L’attualità corrisponde a `current_state` nella preview durante la sua lettura. Non è conferma di apertura sul sito al momento in cui il lettore apre il link. La Daily può mostrare i soli valori presenti nei due contratti. Stato e nomi dei lotti storici, nuove aziende, testo integrale degli annunci e prove della valutazione non sono esposti da questa vista. Le note libere possono mantenere la lingua o i termini della valutazione.

## Anteprima offline

Dalla radice del repository:

```bash
/usr/bin/python3 -B -m jw_backend.daily_format
/usr/bin/python3 -B tools/offline_unittest.py jw_backend.test_daily_format -q
```

La prima istruzione stampa un’edizione sintetica con aziende inventate e URL `example.invalid`. La seconda verifica priorità e parità, compensi e note, dati attuali e storici, link, stati parziali, vuoti e in lavorazione e date non allineate. Verifiche svolte sulla base `5f07c61c64e15993e9fb95ca7322ff04b37c0c47` senza servizi esterni.
