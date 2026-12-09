# Calendar concedii · Synology

Aplicație web în Python pentru vizualizarea și planificarea concediilor, pregătită pentru Synology Container Manager. Datele se salvează într-o bază SQLite persistentă.

## Importul inițial

- 60 de angajați, echipele din foaia „Total” și zilele colorate în calendarele lunare din workbook.
- CO este singurul tip care scade din sold. Medicalul, fără plată, Remote și alte absențe se văd separat.
- Soldul inițial folosește totalul CO din foaia „Total”: 1.001,5 zile consumate și 502,5 rămase. Corecțiile Excel rămân aplicate calculului soldului, dar nu apar lângă numele angajaților.

## Acces și concedii

Aplicația nu are pagină de logare și nu folosește conturi sau parole. Oricine ajunge la aplicație poate vedea și modifica toate echipele, angajații, soldurile și concediile.

Nu mai există cereri și aprobări. Un concediu adăugat, cu numele persoanei care îl introduce, intră direct în calendar, în sold și în raportul contabil.

## Instalare pe Synology

Arhiva `Concedii.zip` conține folderul `Concedii` cu un singur fișier `compose.yml` (container `calendar-concedii`, port `8088`).

Extrage arhiva pe Synology. În **Container Manager → Project → Create**, selectează folderul și `compose.yml`. Datele rămân în folderul `data`. La actualizare, înlocuiește fișierele aplicației și păstrează `data`.

## Utilizare

- **Privire de ansamblu** arată angajații, zilele acordate, CO consumat și soldul rămas. Medicalele și Remote apar separat.
- **Calendar** afișează toate tipurile de absență. Weekendurile și sărbătorile legale din România sunt blocate; într-un interval, zilele nelucrătoare sunt omise automat.
- **Concedii** este lista tuturor concediilor, în ordinea în care au fost introduse. Se poate filtra după angajat, tip și proveniență (aplicație sau import Excel) și se poate inversa ordinea. Fiecare rând se poate șterge. Zilele din Excel nu au dată de introducere și apar înaintea celor introduse în aplicație.
- **PDF angajați** descarcă un singur PDF pentru unul, mai mulți sau toți angajații. Fiecare are o pagină cu soldul CO, celelalte absențe, concediile din an și loc de semnătură. Pe fiecare rând din listă, butonul **PDF** descarcă direct fișa acelui angajat.
- **Raport lunar** pornește pe luna curentă și permite selectarea altei luni sau a altui an. Descarcă raportul ca Excel `.xlsx` sau tipărește-l ca PDF.
- Din lista de angajați se pot adăuga, modifica sau elimina angajați și solduri.
- **Importă Excel** (pagina Angajați) citește workbook-ul „Concedii <an>.xlsx”: foaia Total și cele 12 foi lunare. **Verifică** arată ce se schimbă: zile acordate, zile adăugate, modificate sau scoase și ajustări. **Importă** aplică modificările. Zilele venite din Excel pentru acel an sunt înlocuite cu cele din fișier. Zilele introduse sau aprobate în aplicație rămân neatinse. Înainte de import se face automat o copie a bazei în `data/backups/`.
- **Sold an nou** stabilește pentru fiecare angajat cu câte zile CO începe anul următor: *zile reportate* (implicit soldul rămas din anul curent, poate fi negativ) + *zile noi*. Valorile se pot completa pentru toți dintr-o dată și apoi corecta pe fiecare rând. Aceleași două câmpuri apar și la **Modifică** pe un angajat.
- Butonul **Descarcă backup** creează o arhivă cu baza de date și instrucțiuni de restaurare. Oricine are acces la aplicație poate descărca acest backup.

## Date și backup

Baza activă este `data/concedii.sqlite3`. Copiile făcute automat înainte de import sunt în `data/backups/`. Folderul `data` este montat persistent în container; repornirea aplicației nu șterge datele.

La prima pornire după actualizare, conturile de logare vechi sunt șterse. Angajații, echipele, soldurile, concediile și istoricul rămân păstrate.

## Actualizare (import Excel și sold an nou)

1. Descarcă un backup din aplicație.
2. Oprește proiectul în Container Manager.
3. Copiază peste folderul existent conținutul arhivei (`app.py`, `excel_import.py`, `pdf_export.py`, `fonts/`, `Dockerfile`, `requirements.txt`, `templates/`, `static/`, `README.md`). Baza din `data/` nu este în arhivă, deci rămâne neatinsă.
4. În Container Manager, la proiect: **Build** (imaginea trebuie refăcută), apoi pornește-l.
