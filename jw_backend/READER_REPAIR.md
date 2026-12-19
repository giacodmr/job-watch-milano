# Lettura compatta e recupero dei riferimenti

Nella modalità scale, ogni richiesta privata `read` contiene `batch`, `items` ed `error`. Restituisci un array JSON con una riga per ciascun elemento ricevuto, nello stesso ordine. Usa i riferimenti di `items` per associare il giudizio alla posizione. La risposta compatta è posizionale e ogni riga contiene dieci valori più un oggetto facoltativo.

| Posizione | Campo | Valore |
| --- | --- | --- |
| 1 | `score` | Intero da 0 a 100 per l'aderenza al profilo. |
| 2 | `reason` | Motivazione sintetica in italiano, entro 500 caratteri. |
| 3 | `evidence` | Numero intero di un estratto presente in `quotes` per quella posizione. Se il trasporto lo rappresenta come stringa, è ammessa solo la forma decimale ASCII canonica, ad esempio `"12"` per l'estratto 12. |
| 4–10 | `cv`, `seniority`, `salary`, `career`, `ambition`, `screening`, `growth` | Sette stringhe italiane nell'ordine indicato, ciascuna da 1 a 280 caratteri. Esplicita le informazioni mancanti. |
| 11, facoltativa | opzioni | Solo `years`, `years_quote`, `salary_ceiling`, `pay_quote`, `ambiguous_pay`, `excluded`. |

Con `error` uguale a `INVALID_REPLY`, rispondi solo per gli elementi di `items` presenti nella richiesta corrente. Se compaiono i riferimenti 2 e 5, restituisci due righe, prima quella per 2 e poi quella per 5. Ogni riga deve includere tutti i campi obbligatori. Usa i numeri degli estratti disponibili in quello stesso elemento. Il supervisore ricompone le risposte nell'ordine originale del lotto.

Le righe già decodificate restano in memoria per i tentativi dello stesso lotto e della stessa lease. Se la risposta esterna ha una forma o una lunghezza che impediscono l'abbinamento posizionale, il supervisore conserva solo le righe già decodificate dai tentativi precedenti. Il server valida l'intero lotto ricomposto contro i documenti archiviati prima della conferma atomica. Un rifiuto del server dopo la ricomposizione interrompe il recupero perché il server non restituisce un riferimento riparabile. Una conferma di esito incerto segue il replay esatto già previsto dal supervisore.

Ogni invio al lettore, inclusa una correzione, conta verso le 12 presentazioni per finestra e i tre tentativi del lotto. La soglia prudenziale di 540 chiamate si applica prima della presa di un lotto e prima di ogni correzione. La prima presentazione di un lotto già ammesso può completarsi se la presa supera tale soglia. Restano fermi i vincoli di tempo, numero di presentazioni e trasporto. Alla scadenza della finestra, le righe parziali restano senza conferma e la normale ripresa opera sul lotto ancora aperto.

## Requisiti ambigui e confini di punteggio

- Giudica le mansioni effettive. Una menzione di CRM può indicare strategia cliente, analisi o mera esecuzione di campagne. Motiva il punteggio a partire dalle responsabilità. Usa `excluded` solo se la funzione risulta chiaramente esclusa.
- Assegna `years` solo a un minimo obbligatorio con prova testuale letterale. «7 years preferred» e una fascia generica «4–6 years» non provano un minimo obbligatorio superiore a cinque. Se il requisito è incerto o la citazione completa manca negli estratti, ometti entrambi i campi e descrivi il dubbio in `seniority`.
- Compila `salary_ceiling` solo per un tetto annuo esplicito della base fissa in EUR. Usa l'intero in euro e una citazione letterale con importo, valuta, base e limite. Se una cifra comprende componenti variabili di composizione incerta, usa `ambiguous_pay: true` e lascia vuota la coppia del tetto. Se il compenso manca del tutto, lascia `ambiguous_pay` a `false`.
- Ogni citazione numerica contiene un solo numero, rispetta il limite di 240 caratteri e conserva i qualificatori che modificano il senso. L'indice `evidence` seleziona un estratto generale. I campi `years_quote` e `pay_quote` contengono le citazioni letterali richieste per le prove numeriche.
- Se il ruolo unisce reportistica ricorrente e raccomandazioni commerciali, distingui le attività richieste oggi dalle prospettive future. Identifica chi formula le proposte e chi prende le decisioni. Quando l’autonomia è incerta, spiega quali responsabilità andrebbero chiarite. Evita di dedurre la pura esecuzione dal titolo.
- Assegna il punteggio per aderenza, anche nei casi al confine. Applica la valutazione in modo indipendente a ogni lotto, comprese le seconde letture. Il backend determina l'esito con le regole illustrate in [EVALUATOR.md](EVALUATOR.md).

## Verifica offline

Base analizzata `5f07c61c64e15993e9fb95ca7322ff04b37c0c47`. Test su fixture sintetiche in memoria, senza servizi o dati reali.

```sh
/usr/bin/python3 -B tools/offline_unittest.py jw_backend.test_reader_repair -q
```

I test coprono indici ASCII e forme ambigue, recupero in due passaggi, risposta senza abbinamento univoco, prova numerica respinta, replay dopo conferma incerta e limite di 12 invii. La verifica offline non misura l'accuratezza su annunci reali.
