# Deszăpezire Sector 1

Aplicație web locală: Python + HTML + bază de date SQLite. Singura bibliotecă în plus este `anthropic`, pentru Asistentul AI (`porneste.bat` o instalează singur, o singură dată).

## Pornire
Dublu clic pe `porneste.bat` sau:

```powershell
python app.py --deschide
```

Se deschide http://127.0.0.1:8765 (accesibilă numai de pe acest calculator).

## Ordinea de lucru
1. **Import** → „Alege fișierele Excel…”: poți alege toate fișierele deodată. Programul recunoaște singur ce este fiecare:
   * centralizatorul de utilaje (`7. Centralizatorul utilajelor…`, foaia CENTRALIZATOR, sau formatul vechi cu foaia `sinteza`);
   * lista de șoferi (`Prezenta soferi`: foile TURA PARA/IMPARA ZI/NOAPTE, cu coloana fiecărui șofer);
   * registrul de mișcare (foi `04.12 ZI`, `04.12 NOAPTE` …, sau fișierele pe coloane);
   * fișierul principal vechi (Prezenta, Registru miscare, Tichete cântar, Ore MP).
   Ce nu recunoaște programul citește Asistentul AI, fără să modifici fișierul.
2. Verifică ce a găsit (data, tura, rândurile cu probleme) și apasă **Importă**. Ordinea corectă (utilaje → șoferi → registru) o pune programul.
3. **Personal**: verifică persoanele marcate cu galben (unește dublurile).
4. **Registru mișcare** / **Pontaj**: corectează alertele (sau întreabă Asistentul AI).
5. **Export**.

## Ore de funcționare utilaje
* În **Import** (și în **Pontaj utilaje**) există căsuța „Ore de funcționare utilaje”: alegi utilajul, data în care a lucrat și orele (`8`, `8,5` sau `8:30`), apoi **Salvează orele**. Pentru aceeași zi, o nouă valoare o înlocuiește pe cea veche; `0` șterge ziua.
* **Pontaj utilaje**: tabel pe lună cu orele fiecărui utilaj pe fiecare zi, **total pe utilaj**, total pe zi și total general. Clic pe o celulă pentru corectură.
* La **Export** orele apar în foaia „Ore utilaje”, cu formule de total.

## Reguli
| Verificare | Tip |
|---|---|
| Același număr de înmatriculare de două ori în tură | eroare |
| Același șofer de două ori în tură | eroare |
| Aceeași foaie de parcurs de două ori în tură | eroare |
| Șofer cu X în tura I și III din aceeași zi | eroare |
| Șofer în tura III (noaptea D, 19:00-07:00) și apoi în tura I din ziua D+1 (07:00-19:00) – fără odihnă. Noaptea următoare (D+1, 19:00) este permisă | eroare |
| Persoană demisionată folosită de la data demisiei | eroare |
| Același șofer pe utilajul înlocuit și pe înlocuitor | avertisment |
| Număr care nu există în centralizator | avertisment |
| Șofer care nu era în Personal (posibil nou sau nume scris altfel) | alertă la import și în Tablou, până îl confirmi |
| Lipsă șofer / foaie, foaie refolosită în altă tură | avertisment |

* La introducerea manuală, un rând care ar produce o eroare este refuzat.
* La import, rândurile sunt aduse și erorile semnalate; exportul final rămâne blocat până la corectare.
* Tura III începe la 19:00. Intervalul 00:00-07:00 aparține turei III din ziua precedentă.
* Verificările, pontajul și exportul folosesc perioada sezonului (pagina Export). Datele mai vechi rămân ca istoric.

## Nume
* Virgulele, punctele, `/`, `_` și spațiile duble se elimină; numele este trecut normal.
* Liniuța, diacriticele și literele mari/mici nu deosebesc două persoane.
* La import apare lista „Nume scris diferit”. Aceleași cuvinte în altă ordine sunt semnalate și le confirmi tu.
* La pornire, numele deja salvate sunt aduse la aceeași regulă (cu copie de siguranță); cele devenite identice se unesc.

## Corectare
* **La import**, înainte de salvare: erorile apar sus, iar rândurile fiecărei foi se pot edita sau exclude. Verificarea se reface la fiecare modificare.
* **Schimbare de utilaj:** dacă observațiile spun „Înlocuită de …” / „Înlocuieşte …”, apare alerta „A SCHIMBAT UTILAJUL”. La un șofer dublat există butonul care completează observațiile.
* **Observații:** se editează direct în Registru și în previzualizarea Excel.
* **Export:** previzualizare pe foi, ca în Excel; dublu clic pe un rând pentru a-l modifica.

## Date
* Baza de date: `date/deszapezire.db`. Înainte de fiecare import se face o copie în `date/backup` (ultimele 30).
* Fișierele importate se păstrează în baza de date; rândurile înlocuite sau șterse din registru merg în arhivă (**Istoric importuri**).
* Tichetele de cântar și orele MP nu intră în exportul final.

## Asistent AI
Butonul **Asistent AI** (dreapta sus) deschide căsuța de discuție, pe orice pagină.

* **Verificare completă**: AI-ul citește registrul, personalul și centralizatorul și listează ce nu este corect, inclusiv ce scapă regulilor fixe: nume scrise greșit, șoferi în altă tură decât echipa lor (pară/impară, zi/noapte), coloana șoferului diferită de a utilajului, utilaje în reparație sau defecte folosite, foi de parcurs lipsă sau din altă serie, ture incomplete.
* **Întrebări libere**: „Cine a lucrat pe B 39 GXT săptămâna asta?”, „De ce apare eroarea la Gheorghe Ion?”, „Ce șoferi din coloana 4 nu au lucrat deloc?”.
* **La import**: fișierele nerecunoscute sunt citite de AI. După import, AI-ul verifică automat doar aceste fișiere noi: compară Excelul cu ce s-a importat și cu datele existente.
* **Fișierele cunoscute trec gratuit**: cele recunoscute de program sunt verificate doar cu regulile programului, fără AI. Cu bifa „Verifică cu AI și fișierele cunoscute (costă)” le verifică și AI-ul.
* **Formate învățate**: după ce AI-ul a citit un fișier nou și importul a fost făcut, programul ține minte formatul (capul de tabel și coloanele). Un fișier cu același format, de exemplu aceeași foaie pentru altă zi, îl citește apoi programul singur, gratuit. Data, tura și coloana le caută din nou în numele foii, în titlu și în numele fișierului. Dacă nu le găsește, fișierul merge iar la AI. Lista formatelor învățate e în pagina Import, de unde un format greșit se poate șterge.
* AI-ul **doar citește** baza de date (conexiune read-only). Nu vede cheia API, setările și fișierele originale. Corecturile le faci tu în aplicație.

### Configurare
1. Creează o cheie API în contul Anthropic (console.anthropic.com → API Keys) și încarcă credit.
2. În Asistent AI → „Setări și consum”, lipește cheia și apasă Salvează. Cheia rămâne doar în baza de date locală. Poate veni și din variabila de mediu `ANTHROPIC_API_KEY`.
3. Model (se schimbă oricând din „Setări și consum”):
   * **Claude Haiku 5.5** (implicit): cel mai ieftin, de aproximativ 40 de ori mai ieftin decât Opus. Ajunge pentru întrebări, citirea fișierelor și verificările zilnice.
   * **Claude Sonnet 5.5**: varianta de mijloc.
   * **Claude Opus 5.5**: cel mai atent. Merită pentru verificarea finală, de exemplu înainte de raportul lunar. Costă de aproximativ 40 de ori mai mult decât Haiku.

### Consum
Sub fiecare răspuns apare consumul întrebării: numărul de apeluri, tokenii de intrare (și cei luați din cache, de 20 de ori mai ieftini), tokenii de ieșire și costul aproximativ în dolari. În „Setări și consum” apar costul conversației și totalul.

| Model | Intrare | Ieșire | Din cache |
|---|---|---|---|
| Haiku 5.5 (cerere până la 100.000 tokeni) | 0,10 $ | 0,50 $ | 0,01 $ |
| Haiku 5.5 (cerere peste 100.000 tokeni) | 0,50 $ | 2,50 $ | 0,05 $ |
| Sonnet 5.5 | 2 $ | 10 $ | 0,10 $ |
| Opus 5.5 | 4 $ | 20 $ | 0,20 $ |

Prețurile sunt pe 1 milion de tokeni. Cost estimat al unei cereri:

| Cerere | Haiku 5.5 | Opus 5.5 |
|---|---|---|
| Întrebare simplă | 0,001–0,003 $ | 0,03–0,08 $ |
| Citirea unui fișier nerecunoscut | 0,002–0,005 $ | 0,05–0,10 $ |
| Verificare completă a sezonului | 0,01–0,05 $ | 0,30–1,00 $ |
| Verificarea după import a 3–4 fișiere | 0,02–0,06 $ | 0,50–1,50 $ |

### Date trimise
Ce citește AI-ul (nume de șoferi, numere de înmatriculare, foi de parcurs, conținutul fișierelor importate) se trimite la Anthropic pentru procesare. CNP-urile din lista de șoferi nu se salvează în baza de date și nu se trimit niciodată AI-ului: din conținutul Excel trimis, orice număr de 12-13 cifre este înlocuit cu „[CNP ascuns]”. Fișierul original rămâne doar local (Istoric importuri), iar AI-ul nu îl poate citi.
