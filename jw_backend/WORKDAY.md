# Ripresa di una pagina Workday

Percorso di prova rispetto alla PR #67. La prova usa esclusivamente risposte HTTP simulate. Non richiede una nuova migrazione.

## Quando il dettaglio riceve un 429

1. Il primo tentativo registra la pausa del dominio e della fonte. Nel cursore salva la revisione e l’impronta dei metadati del dettaglio bloccato. L’offset, il numero di pagine e la copertura rimangono fermi.
2. Scaduta la pausa, se revisione, fonte, prenotazione e impronta risultano ancora valide, il secondo tentativo prova prima quel dettaglio. Un nuovo 429 evita la richiesta della pagina e rinnova la pausa. In caso di successo rilegge l’inventario e riusa il testo in memoria solo per lo stesso annuncio con i medesimi metadati. I controlli sull’inventario continuano ad applicarsi.
3. Il terzo e ultimo tentativo legge sempre l’inventario prima dei dettagli. Un altro 429 lascia una copertura incompleta. Le offerte già osservate restano registrate.

Una pagina con venti nuove identità può rendere inutilizzabile la prima lettura del dettaglio. In quel caso si effettuano al massimo altre diciannove letture e la descrizione eccedente rimane in attesa di recupero. Il test copre anche il rifiuto di un cursore di ripresa malformato.

## Cosa misura la prova

Con due 429 consecutivi sullo stesso dettaglio e successivo recupero, la prova registra due richieste di inventario invece delle tre previste dalla rilettura sistematica. Ogni richiesta di inventario occupa tre unità del budget preventivo per includere eventuali ritentativi. Il ramo di ripresa richiede anche una scrittura e una lettura del cursore su D1. Se la pagina cambia, può essere necessario scaricare un nuovo dettaglio. La riduzione delle richieste di inventario non dimostra un risparmio netto su tutti i servizi.

Nell’esperimento geografico cinque annunci inventati producono quattro offerte nel perimetro locale. Un indice simulato per la sola città principale ne trova due. Perde una sede secondaria e un annuncio senza città indicizzata. Un motore che cerca la città solo nel titolo non trova nessuna delle quattro. Sono controesempi costruiti per verificare la copertura. Prima di attivare filtri sul portale occorre confrontare gli identificativi restituiti con quelli dell’inventario completo per ciascun portale. Il percorso corrente continua a richiedere la pagina senza filtri geografici remoti.

## Riproduzione

```sh
/usr/bin/python3 -B tools/offline_unittest.py jw_backend.test_workday_resume jw_backend.test_page_commit -q
```
