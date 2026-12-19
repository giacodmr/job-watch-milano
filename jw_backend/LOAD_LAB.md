# Capacità del backend su 30 e 89 fonti simulate

Laboratorio offline per le modifiche successive a `b412f1d`. La prima decisione da prendere è se il caricamento iniziale entra nelle otto finestre del collaudo. Con 89 aziende e 500 righe per ciascuna fonte Workday il supervisore ne richiede **10** già nello scenario sintetico. La sola verifica delle offerte invariate comporta ancora letture e scritture sul database.

## Selezione proposta per la prova da 30

Alle dieci mappe di `scheduled.SCALE` si aggiungono venti aziende. La selezione copre tutte le otto famiglie trattate dal percorso di prova, con quattro nuove fonti Workday e otto SuccessFactors. In questo percorso Qonto usa Ashby. La simulazione da 89 include l’intero insieme tecnico compatibile con il registro, senza attivare altre fonti o modificare le preferenze.

| Adattatore | Aggiunte |
|---|---|
| Prima | Prima Assicurazioni |
| Workday | Snam, Euronext, ING Italia, Accenture |
| SmartRecruiters | Scalable Capital, ServiceNow, H&M |
| Greenhouse | SumUp, Trade Republic, AlixPartners |
| Lever | Octopus Energy Italy |
| SuccessFactors | SAP, Valentino, EY / EY-Parthenon, Capgemini Invent, Terna, Italgas, EssilorLuxottica, Ferrero |

## Riproduzione

Dalla radice del repository, in un processo dedicato con Python 3.11+, SQLite 3.38+ e le dipendenze del progetto già installate, eseguire i due comandi. Il primo stampa esclusivamente aggregati JSON.

```sh
/usr/bin/python3 -B -m jw_backend.load_lab
/usr/bin/python3 -B tools/offline_unittest.py jw_backend.test_load_lab -q
```

Il programma controlla registro e percorsi, blocca le connessioni e la risoluzione DNS e usa soltanto SQLite e un archivio in memoria. Sostituisce le risposte HTTP, i servizi esterni e il lettore AI nel processo del test. Esegue il supervisore Python, la coda, i controlli sui testi, le ricevute e la chiusura. Nessuna pianificazione o scrittura remota.

## Carico e risultati

Ogni scenario riparte da zero con due giornate simulate. Il primo giorno contiene tre posizioni a Milano per azienda, tutte selezionate con un punteggio fittizio di 80. Workday espone 100 o 500 righe per azienda, in pagine da 20. Solo le ultime tre righe sono a Milano. Il secondo giorno è identico oppure, su 3 o 9 fonti a inventario singolo, appare una posizione e cambia soltanto la descrizione di un’altra. La ripetizione del primo giorno produce gli stessi contatori in entrambi i casi.

| Fonti | Righe per Workday | Giornata | Giudizi simulati | Query D1 | KV GET / PUT / DELETE | Chiamate totali | Finestre simulate |
|---:|---:|---|---:|---:|---:|---:|---:|
| 30 | 100 | Prima | 90 | 806 | 180 / 90 / 0 | 1.076 | 2 |
| 30 | 100 | Invariata | 0 | 468 | 0 / 0 / 0 | 468 | 1 |
| 30 | 100 | Con variazioni | 6 | 481 | 12 / 6 / 3 | 502 | 1 |
| 30 | 500 | Prima | 90 | 1.261 | 180 / 90 / 0 | 1.531 | 3 |
| 30 | 500 | Con variazioni | 6 | 936 | 12 / 6 / 3 | 957 | 2 |
| 89 | 100 | Prima | 267 | 2.353 | 534 / 267 / 0 | 3.154 | 6 |
| 89 | 100 | Invariata | 0 | 1.362 | 0 / 0 / 0 | 1.362 | 3 |
| 89 | 100 | Con variazioni | 18 | 1.364 | 36 / 18 / 9 | 1.427 | 3 |
| 89 | 500 | Prima | 267 | 4.625 | 534 / 267 / 0 | 5.426 | 10 |
| 89 | 500 | Con variazioni | 18 | 3.640 | 36 / 18 / 9 | 3.703 | 7 |

Il campo `min_windows` calcola il maggiore fra il totale delle chiamate diviso 720 e il numero di lotti del lettore diviso 12, arrotondando in alto. È un limite inferiore per la traccia simulata. Il campo `windows` riporta le chiamate effettivamente contate in ogni finestra locale, con la soglia prudenziale di 540 prima di avviare un nuovo passo. Per misurare l’eventuale eccedenza il laboratorio prosegue oltre l’ottava finestra, fino a un massimo di 32.

## Limiti da considerare prima di un test reale

- Le query D1 includono le prenotazioni e le conferme. Il sostituto di `details` restituisce subito il testo e salta le letture D1 dello stato di pausa per dominio. Anche i filtri geografici sono ottimistici. Le altre bacheche sono piccole, le sedi sono inequivocabili e Amazon restituisce solo tre posizioni per Milano e zero per le altre città. I feed generici arrivano già normalizzati.
- Nessun ritardo di rete, HTTP 429, tentativo ripetuto, seconda lettura o scarto. Le chiamate di amministrazione, i controlli JavaScript e il limite delle 500 richieste ogni cinque minuti restano fuori dalla simulazione. Il tempo delle prenotazioni e i metadati di consumo SQL sono artificiali.
- Non si possono ricavare tempi reali, token, quote residue, righe D1 fatturate o garanzie di copertura. Prima di ampliare il perimetro servono i contatori reali delle due giornate e una verifica delle fonti incomplete.
