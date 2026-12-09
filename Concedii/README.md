# Calendar concedii · Synology

Aplicație web în Python pentru vizualizarea și planificarea concediilor, pregătită pentru Synology Container Manager. Datele se salvează într-o bază SQLite persistentă.

## Importul inițial

- 60 de angajați, echipele din foaia „Total” și zilele colorate în calendarele lunare din workbook.
- CO este singurul tip care scade din sold. Medicalul, fără plată, Remote și alte absențe se văd separat.
- Soldul inițial folosește totalul CO din foaia „Total”: 1.001,5 zile consumate și 502,5 rămase. Corecțiile Excel rămân aplicate calculului soldului, dar nu apar lângă numele angajaților.

## Acces și cereri

Aplicația nu are pagină de logare și nu folosește conturi sau parole. Oricine ajunge la aplicație poate vedea și modifica toate echipele, angajații, soldurile și concediile. Nu există separare între drepturile managerilor și ale administratorilor.

La introducerea unei cereri se completează manual numele persoanei. Cererea rămâne în așteptare până când cineva o aprobă sau o respinge; numele persoanei care aprobă ori respinge se completează manual. Numele introduse nu sunt verificate de aplicație. Doar concediile aprobate intră în sold și în raportul contabil.

## Instalare pe Synology

Sunt două arhive separate, fiecare cu un singur fișier `compose.yml`:

- `Concedii-Test.zip` — TEST, container `calendar-concedii-test`, port `8089`.
- `Concedii-Lucru.zip` — varianta de lucru, container `calendar-concedii`, port `8088`.

Extrage fiecare arhivă într-un folder separat. În **Container Manager → Project → Create**, selectează folderul și `compose.yml`. Datele fiecărei variante rămân în folderul ei `data`. La actualizare, înlocuiește fișierele aplicației și păstrează `data`.

## Utilizare

- **Privire de ansamblu** arată angajații, zilele acordate, CO consumat și soldul rămas. Medicalele și Remote apar separat.
- **Calendar** afișează toate tipurile de absență. Weekendurile și sărbătorile legale din România sunt blocate; într-un interval, zilele nelucrătoare sunt omise automat.
- Cererile noi se trimit în așteptare. La aprobare, concediul apare în calendar și doar zilele CO se scad din sold. Cererile respinse rămân în istoric.
- **Raport lunar** pornește pe luna curentă și permite selectarea altei luni sau a altui an. Descarcă raportul ca Excel `.xlsx` sau tipărește-l ca PDF.
- Din lista de angajați se pot adăuga, modifica sau elimina angajați și solduri.
- **Importă Excel** (pagina Angajați) citește workbook-ul „Concedii <an>.xlsx”: foaia Total și cele 12 foi lunare. **Verifică** arată ce se schimbă: zile acordate, zile adăugate, modificate sau scoase și ajustări. **Importă** aplică modificările. Zilele venite din Excel pentru acel an sunt înlocuite cu cele din fișier. Zilele introduse sau aprobate în aplicație rămân neatinse. Înainte de import se face automat o copie a bazei în `data/backups/`.
- **Sold an nou** stabilește pentru fiecare angajat cu câte zile CO începe anul următor: *zile reportate* (implicit soldul rămas din anul curent, poate fi negativ) + *zile noi*. Valorile se pot completa pentru toți dintr-o dată și apoi corecta pe fiecare rând. Aceleași două câmpuri apar și la **Modifică** pe un angajat.
- Butonul **Descarcă backup** creează o arhivă cu baza de date și instrucțiuni de restaurare. Oricine are acces la aplicație poate descărca acest backup.

## Date și backup

Baza activă este `data/concedii.sqlite3`. Copiile făcute automat înainte de import sunt în `data/backups/`. Folderul `data` este montat persistent în container; repornirea aplicației nu șterge datele. Păstrează separat bazele TEST și varianta de lucru.

La prima pornire după actualizare, conturile de logare vechi sunt șterse. Angajații, echipele, soldurile, concediile și istoricul rămân păstrate.

## Actualizare (import Excel și sold an nou)

1. Descarcă un backup din aplicație.
2. Oprește proiectul în Container Manager.
3. Copiază peste fișierele vechi: `app.py`, `excel_import.py` (nou), `Dockerfile`, `templates/`, `static/`, `README.md`. Nu atinge `data/` și `compose.yml`.
4. În Container Manager, la proiect: **Build** (imaginea trebuie refăcută), apoi pornește-l.
