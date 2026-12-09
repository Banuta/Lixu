"""Asistentul AI (Claude): verificare suplimentara a datelor si discutie cu utilizatorul.

AI-ul poate doar sa CITEASCA baza de date (conexiune read-only); corecturile le face utilizatorul in aplicatie.
Conversatia se pastreaza in tabelul ai_mesaje, impreuna cu consumul (tokeni si cost) al fiecarei cereri.
"""
import datetime as dt
import json
import os
import pathlib
import sqlite3
import threading
import time
import traceback

import db
import validare

MODELE = {
    # model: (eticheta, pret USD pe 1M tokeni: intrare, iesire, scriere cache, citire cache[, pret pentru cereri lungi])
    "claude-haiku-5-5": ("Claude Haiku 5.5 (ieftin, recomandat pentru folosirea zilnica)", 0.10, 0.50, 0.125, 0.01,
                         (0.50, 2.50, 0.625, 0.05)),
    "claude-sonnet-5-5": ("Claude Sonnet 5.5 (mediu)", 2.00, 10.00, 2.50, 0.10),
    "claude-opus-5-5": ("Claude Opus 5.5 (cel mai atent, cel mai scump)", 4.00, 20.00, 5.00, 0.20),
}
MODEL_IMPLICIT = "claude-haiku-5-5"
PRAG_CERERE_LUNGA = 100_000   # Haiku: peste atatia tokeni intr-o cerere se aplica al doilea pret
FARA_REZERVA = ("claude-haiku-5-5",)  # modele fara model de rezerva pe server
MAX_PASI = 30                 # apeluri catre AI intr-o singura intrebare
MAX_RANDURI = 400             # randuri intoarse de o interogare
MAX_CARACTERE = 60000         # marimea maxima a unui rezultat trimis AI-ului
TABELE_ASCUNSE = ("setari", "ai_mesaje")

STARE = {"lucreaza": False, "pas": "", "eroare": ""}
_STARE_LOCK = threading.Lock()


# ---------------------------------------------------------------- setari

def _masca(cheie):
    """Începutul și sfârșitul cheii, ca în lista de chei din contul Anthropic (ex. sk-ant-api03-AbCd…wxyz)."""
    return cheie[:17] + "…" + cheie[-4:] if len(cheie) > 30 else "…" + cheie[-4:]


def setari(con):
    cheie = db.setare(con, "ai_cheie")
    model = db.setare(con, "ai_model") or MODEL_IMPLICIT
    return {"model": model if model in MODELE else MODEL_IMPLICIT,
            "are_cheie": bool(cheie or os.environ.get("ANTHROPIC_API_KEY")),
            "cheie_mascata": _masca(cheie) if cheie else ("din ANTHROPIC_API_KEY" if os.environ.get("ANTHROPIC_API_KEY") else ""),
            "modele": [{"id": k, "eticheta": v[0], "pret": list(v[1:5]),
                        "pret_lung": list(v[5]) if len(v) > 5 else None} for k, v in MODELE.items()],
            "sdk_instalat": _sdk() is not None}


def salveaza_setari(con, d):
    if d.get("model") in MODELE:
        con.execute("INSERT OR REPLACE INTO setari VALUES('ai_model',?)", (d["model"],))
    if d.get("sterge_cheia"):
        con.execute("DELETE FROM setari WHERE cheie='ai_cheie'")
    elif db.curat(d.get("cheie")):
        con.execute("INSERT OR REPLACE INTO setari VALUES('ai_cheie',?)", (db.curat(d["cheie"]),))
    return setari(con)


def _sdk():
    try:
        import anthropic
        return anthropic
    except ImportError:
        return None


# ---------------------------------------------------------------- instrumentele AI-ului

def _conexiune_citire():
    """Conexiune care nu poate modifica nimic si nu vede cheia API, setarile sau fisierele brute."""
    con = sqlite3.connect(pathlib.Path(db.DB_PATH).resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    con.row_factory = sqlite3.Row

    def autorizare(actiune, a1, a2, baza, sursa):
        if actiune == sqlite3.SQLITE_READ:
            if a1 in TABELE_ASCUNSE or (a1 == "importuri" and a2 == "continut"):
                return sqlite3.SQLITE_IGNORE
            return sqlite3.SQLITE_OK
        if actiune in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    con.set_authorizer(autorizare)
    inceput = time.monotonic()
    con.set_progress_handler(lambda: 1 if time.monotonic() - inceput > 20 else 0, 10000)
    return con


def _schema():
    con = db.connect()
    try:
        linii = []
        for (nume, sql) in con.execute("SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name"):
            if nume not in TABELE_ASCUNSE and sql:
                linii.append(sql.replace("continut BLOB NOT NULL", "continut BLOB /* indisponibil */") + ";")
        return "\n".join(linii)
    finally:
        con.close()


def _taie(text):
    return text if len(text) <= MAX_CARACTERE else text[:MAX_CARACTERE] + "\n… (rezultat taiat; restrangeti interogarea)"


def unealta_interogare(sql):
    sql = (sql or "").strip().rstrip(";")
    if not sql.lower().startswith(("select", "with")):
        raise ValueError("Sunt permise doar interogari SELECT / WITH.")
    con = _conexiune_citire()
    try:
        cur = con.execute(sql)
        coloane = [c[0] for c in cur.description or []]
        randuri = cur.fetchmany(MAX_RANDURI + 1)
    finally:
        con.close()
    rezultat = {"coloane": coloane, "randuri": [list(r) for r in randuri[:MAX_RANDURI]]}
    if len(randuri) > MAX_RANDURI:
        rezultat["atentie"] = f"Sunt mai mult de {MAX_RANDURI} randuri; am intors primele {MAX_RANDURI}."
    return _taie(json.dumps(rezultat, ensure_ascii=False, default=str))


def unealta_verificari():
    con = db.connect()
    try:
        p = validare.verifica(con)
    finally:
        con.close()
    lista = [{"nivel": x["nivel"], "cod": x["cod"], "mesaj": x["mesaj"], "randuri_registru": x["ids"][:20]} for x in p]
    return _taie(json.dumps({"numar": len(lista), "probleme": lista}, ensure_ascii=False))


UNELTE = [
    {
        "name": "interogheaza_baza",
        "description": (
            "Ruleaza o interogare SQL (SQLite) DOAR DE CITIRE pe baza de date a aplicatiei si intoarce randurile "
            f"in JSON (maxim {MAX_RANDURI}). Sunt permise numai SELECT / WITH. Folositi-o pentru a verifica orice: "
            "registrul de miscare, personalul, centralizatorul de utilaje, pontajul manual, arhiva. "
            "Preferati interogari tintite (WHERE, GROUP BY) in locul descarcarii tabelelor intregi."),
        "input_schema": {
            "type": "object",
            "properties": {"sql": {"type": "string", "description": "Interogarea SELECT."}},
            "required": ["sql"], "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "verificari_program",
        "description": (
            "Intoarce lista problemelor gasite deja de regulile fixe ale programului (erori si avertismente), "
            "pentru sezonul curent. Le primiti ca sa nu le repetati si ca sa cautati ce le scapa."),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    },
]


def _ruleaza_unealta(nume, intrare):
    if nume == "interogheaza_baza":
        if not isinstance(intrare, dict) or not isinstance(intrare.get("sql"), str):
            raise ValueError("Lipseste campul 'sql'.")
        return unealta_interogare(intrare["sql"])
    if nume == "verificari_program":
        return unealta_verificari()
    raise ValueError(f"Unealta necunoscuta: {nume}")


# ---------------------------------------------------------------- instructiunile AI-ului

def _sistem(con):
    sezon = (db.setare(con, "sezon_start"), db.setare(con, "sezon_sfarsit"))
    return f"""Esti asistentul aplicatiei „Deszăpezire Sector 1” (registrul de mișcare al utilajelor de deszăpezire, \
personalul și pontajul șoferilor). Rolul tău: o verificare SUPLIMENTARĂ a datelor, pentru cazurile în care importul \
sau regulile fixe ale programului nu au prins ceva, și discuția cu utilizatorul despre ce nu este corect.

Răspunde mereu în limba română, clar și pe scurt. Utilizatorul nu este programator: nu îi arăta SQL decât dacă îl cere.
Nu poți modifica datele; spune exact ce trebuie corectat și unde (pagina Registru mișcare, Personal, Centralizator, Pontaj).
Nu inventa: verifică în baza de date înainte să afirmi ceva, iar când nu ești sigur spune „de verificat”.

DATELE
- Sezonul curent: {sezon[0]} – {sezon[1]}. Astăzi: {dt.date.today().isoformat()}.
- registru: un rând = un utilaj într-o tură. `data` este data la care ÎNCEPE tura; `tura` 'I' = 07:00-19:00, \
'III' = 19:00-07:00 (până a doua zi; intervalul '00:00-07:00' aparține tot turei III a zilei precedente). \
`angajat_id` -> angajati.id (gol când șoferul nu a fost recunoscut; atunci numele e în `sofer_text`). `cheie_utilaj` -> utilaje.cheie.
- angajati: `coloana` (coloana de utilaje 1-4), `echipa` (ex. „TURA PARA ZI”, „TURA PARA NOAPTE”, „TURA IMPARA ZI”, \
„TURA IMPARA NOAPTE”), `demisionat`/`data_demisie`, `de_verificat`=1 pentru persoanele noi neconfirmate. alias = alte scrieri ale aceluiași nume.
- utilaje: centralizatorul; `stare` (Apt / In curs de reparatie / Defect …), `alocare` (Aşteptare, Rezervă, Transport zăpadă…), \
`coloana`, `urg0..urg2` (programul alocat pe urgențe).
- pontaj_manual: X-uri puse de mână în pontaj. registru_arhiva: rânduri șterse sau înlocuite la reimport. importuri: fișierele importate.

Schema completă:
{_schema()}

REGULILE FIXE ALE PROGRAMULUI (le aplică deja; le vezi cu unealta verificari_program)
- același număr / același șofer / aceeași foaie de parcurs de două ori în tură = eroare;
- șofer în tura I și tura III din aceeași zi = eroare;
- șofer în tura III (noaptea D) și apoi în tura I din ziua D+1 = eroare (fără odihnă). După o noapte poate intra din nou abia la 19:00;
- persoană demisionată folosită = eroare; număr care nu e în centralizator, șofer nou, lipsă șofer/foaie, foaie refolosită = avertisment;
- „Înlocuită de …” / „Înlocuieşte …” în observații = șoferul a schimbat utilajul (nu e dublare).

CE SĂ CAUȚI ÎN PLUS (ce scapă regulilor fixe)
1. Nume de șoferi scrise greșit sau foarte apropiate de cineva din Personal (ex. „ION MARIN” față de „ION MARIN GIGEL”), \
același om sub două nume, persoane noi suspecte.
2. Echipa: ziua pară/impară și zi (tura I) / noapte (tura III) din numele echipei. Semnalează șoferii care lucrează în altă \
tură decât a echipei lor (ca ATENȚIE; la trecerea de la o lună la alta paritatea se poate rupe).
3. Coloana șoferului diferită de coloana rândului / utilajului.
4. Utilaje cu starea „In curs de reparatie” sau „Defect” care apar în tură cu șofer.
5. Foi de parcurs: lipsă, dublate, sau care nu urmează seria coloanei (ex. coloana 2 folosește 2xxxx, coloana 3 folosește 3xxxx), sărituri mari.
6. Ture incomplete sau utilaje care lipsesc dintr-o tură față de turele vecine; rânduri fără șofer.
7. Șoferi cu prea multe ture la rând, același om pe două utilaje fără observația de înlocuire, observații ciudate.
8. Orice altceva care pare greșit.

FORMATUL RĂSPUNSULUI LA O VERIFICARE
Începe cu o propoziție de rezumat (câte probleme ai găsit). Apoi câte o linie pentru fiecare problemă:
„[EROARE] sau [ATENȚIE] dd.mm tura – nr. înmatriculare – șofer: ce e greșit → ce trebuie corectat”.
Grupează problemele de același fel. Nu repeta pe larg ce a găsit deja programul; poți spune doar câte sunt și dacă le confirmi.
La întrebări obișnuite răspunde direct, fără acest format."""


# ---------------------------------------------------------------- conversatia

def _consum(con_or_none, usage, model):
    pret = MODELE.get(model, MODELE[MODEL_IMPLICIT])
    intrare = getattr(usage, "input_tokens", 0) or 0
    iesire = getattr(usage, "output_tokens", 0) or 0
    scris = getattr(usage, "cache_creation_input_tokens", 0) or 0
    citit = getattr(usage, "cache_read_input_tokens", 0) or 0
    tarif = pret[1:5]
    if len(pret) > 5 and intrare + scris + citit > PRAG_CERERE_LUNGA:
        tarif = pret[5]
    cost = (intrare * tarif[0] + iesire * tarif[1] + scris * tarif[2] + citit * tarif[3]) / 1e6
    return intrare, iesire, scris, citit, cost


def _rezerva(model):
    """Parametrii pentru modelul de rezerva de pe server (daca modelul refuza din motive de siguranta,
    alt model continua). Haiku nu are rezerva: parametrul nu se trimite deloc."""
    if model in FARA_REZERVA:
        return {}
    return {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}


def _text(continut):
    if isinstance(continut, str):
        return continut
    return "\n\n".join(b.get("text", "") for b in continut if isinstance(b, dict) and b.get("type") == "text").strip()


def _adauga(con, rol, continut, vizibil=True, usage=None, model=MODEL_IMPLICIT, afisat=None):
    consum = _consum(con, usage, model) if usage is not None else (0, 0, 0, 0, 0.0)
    con.execute("INSERT INTO ai_mesaje(moment,rol,continut,text,vizibil,intrare,iesire,cache_scris,cache_citit,cost) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (db.acum(), rol, json.dumps(continut, ensure_ascii=False), afisat if afisat is not None else _text(continut),
                 1 if vizibil else 0, *consum))
    if consum[4]:
        total = float(db.setare(con, "ai_cost_total") or 0) + consum[4]
        con.execute("INSERT OR REPLACE INTO setari VALUES('ai_cost_total',?)", (f"{total:.6f}",))
    con.commit()


def _repara(con):
    """Daca o intrebare anterioara s-a oprit la jumatate, inchide apelurile de unelte ramase fara raspuns."""
    ultim = con.execute("SELECT rol, continut FROM ai_mesaje ORDER BY id DESC LIMIT 1").fetchone()
    if not ultim or ultim["rol"] != "assistant":
        return
    continut = json.loads(ultim["continut"])
    ids = [b["id"] for b in continut if isinstance(b, dict) and b.get("type") == "tool_use"]
    if ids:
        _adauga(con, "user", [{"type": "tool_result", "tool_use_id": i, "is_error": True,
                               "content": "Intrerupt inainte de executie."} for i in ids], vizibil=False)


def _mesaje(con):
    return [{"role": r["rol"], "content": json.loads(r["continut"])}
            for r in con.execute("SELECT rol, continut FROM ai_mesaje ORDER BY id")]


def conversatie(con):
    mesaje = []
    tura = None
    for r in con.execute("SELECT * FROM ai_mesaje ORDER BY id"):
        if r["rol"] == "user" and r["vizibil"]:
            tura = {"intrare": 0, "iesire": 0, "cache_scris": 0, "cache_citit": 0, "cost": 0.0, "apeluri": 0}
            mesaje.append({"rol": "user", "text": r["text"], "moment": r["moment"]})
            continue
        if r["rol"] == "assistant" and tura is not None:
            for k in ("intrare", "iesire", "cache_scris", "cache_citit", "cost"):
                tura[k] += r[k]
            tura["apeluri"] += 1
        if r["rol"] == "assistant" and r["text"]:
            mesaje.append({"rol": "assistant", "text": r["text"], "moment": r["moment"], "consum": tura})
    if mesaje and mesaje[-1]["rol"] == "assistant":
        mesaje[-1]["consum"] = tura
    total_conv = con.execute("SELECT COALESCE(SUM(cost),0), COUNT(*) FROM ai_mesaje WHERE rol='user' AND vizibil=1").fetchone()
    with _STARE_LOCK:
        stare = dict(STARE)
    return {"mesaje": mesaje, **stare, "setari": setari(con),
            "cost_conversatie": con.execute("SELECT COALESCE(SUM(cost),0) FROM ai_mesaje").fetchone()[0],
            "intrebari": total_conv[1], "cost_total": float(db.setare(con, "ai_cost_total") or 0)}


def conversatie_noua(con):
    with _STARE_LOCK:
        if STARE["lucreaza"]:
            raise ValueError("Asistentul lucreaza inca. Asteptati raspunsul.")
    con.execute("DELETE FROM ai_mesaje")
    return {}


def _gata(con):
    if _sdk() is None:
        raise ValueError("Lipseste biblioteca anthropic. Inchideti aplicatia si rulati: python -m pip install anthropic")
    if not setari(con)["are_cheie"]:
        raise ValueError("Lipseste cheia API Anthropic. Introduceti-o in setarile Asistentului AI.")


def disponibil(con):
    return _sdk() is not None and setari(con)["are_cheie"]


def trimite(con, text, adanc=False, afisat=None):
    text = (text or "").strip()
    if not text:
        raise ValueError("Scrieti un mesaj.")
    _gata(con)
    with _STARE_LOCK:
        if STARE["lucreaza"]:
            raise ValueError("Asistentul lucreaza inca la intrebarea anterioara.")
        STARE.update(lucreaza=True, pas="Trimit intrebarea…", eroare="")
    try:
        _repara(con)
        _adauga(con, "user", text, afisat=afisat)
    except Exception:
        with _STARE_LOCK:
            STARE.update(lucreaza=False, pas="")
        raise
    threading.Thread(target=_bucla, args=("high" if adanc else "medium",), daemon=True).start()
    return {}


def _pas(text):
    with _STARE_LOCK:
        STARE["pas"] = text


def _bucla(efort):
    anthropic = _sdk()
    con = db.connect()
    try:
        cheie = db.setare(con, "ai_cheie")
        model = setari(con)["model"]
        client = anthropic.Anthropic(api_key=cheie) if cheie else anthropic.Anthropic()
        sistem = _sistem(con)
        for pas in range(MAX_PASI):
            _pas("Asistentul analizeaza…" if pas == 0 else f"Asistentul analizeaza (pasul {pas + 1})…")
            r = client.beta.messages.create(
                model=model,
                max_tokens=16000,
                **_rezerva(model),
                output_config={"effort": efort},
                cache_control={"type": "ephemeral"},
                system=sistem,
                tools=UNELTE,
                messages=_mesaje(con),
            )
            continut = [b.to_dict() for b in r.content]
            _adauga(con, "assistant", continut, usage=r.usage, model=model)
            if r.stop_reason == "pause_turn":
                continue
            if r.stop_reason == "refusal":
                _adauga(con, "assistant", [{"type": "text", "text": "Asistentul a refuzat sa raspunda la aceasta cerere."}])
                break
            if r.stop_reason == "max_tokens":
                _adauga(con, "assistant", [{"type": "text", "text": "(Raspunsul a fost taiat: era prea lung. Cereti o parte mai mica.)"}])
                break
            apeluri = [b for b in r.content if b.type == "tool_use"]
            if not apeluri:
                break
            rezultate = []
            for b in apeluri:
                _pas("Citeste baza de date…" if b.name == "interogheaza_baza" else "Citeste verificarile programului…")
                try:
                    rezultate.append({"type": "tool_result", "tool_use_id": b.id, "content": _ruleaza_unealta(b.name, b.input)})
                except Exception as e:
                    rezultate.append({"type": "tool_result", "tool_use_id": b.id, "is_error": True, "content": f"Eroare: {e}"})
            _adauga(con, "user", rezultate, vizibil=False)
        else:
            _adauga(con, "assistant", [{"type": "text", "text": "M-am oprit: verificarea a cerut prea multi pasi. Cereti o verificare mai restransa."}])
        _pas("")
    except Exception as e:
        traceback.print_exc()
        mesaj = str(e)
        if anthropic is not None and isinstance(e, anthropic.AuthenticationError):
            mesaj = "Cheia API nu este valida. Verificati-o in setarile asistentului."
        elif anthropic is not None and isinstance(e, anthropic.RateLimitError):
            mesaj = "Prea multe cereri sau credit epuizat. Incercati mai tarziu."
        elif anthropic is not None and isinstance(e, anthropic.APIConnectionError):
            mesaj = "Nu ma pot conecta la internet / la serviciul AI."
        with _STARE_LOCK:
            STARE["eroare"] = mesaj
        try:
            _repara(con)
        except Exception:
            traceback.print_exc()
    finally:
        con.close()
        with _STARE_LOCK:
            STARE.update(lucreaza=False, pas="")


# ---------------------------------------------------------------- import: AI citeste un Excel nerecunoscut

def _schema_harta():
    camp = {"type": "integer", "description": "Numarul coloanei (c1=1, c2=2 …); 0 daca nu exista."}
    return {
        "type": "object", "additionalProperties": False, "required": ["tip", "explicatie", "foi"],
        "properties": {
            "tip": {"type": "string", "enum": ["registru", "personal", "centralizator", "necunoscut"]},
            "explicatie": {"type": "string"},
            "foi": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["nume_foaie", "foloseste", "rand_antet", "data", "interval", "coloana_implicita",
                             "echipa", "nota", "col"],
                "properties": {
                    "nume_foaie": {"type": "string"},
                    "foloseste": {"type": "boolean"},
                    "rand_antet": {"type": "integer"},
                    "data": {"type": "string"},
                    "interval": {"type": "string", "enum": ["", "07:00-19:00", "19:00-07:00", "00:00-07:00"]},
                    "coloana_implicita": {"type": "string"},
                    "echipa": {"type": "string"},
                    "nota": {"type": "string"},
                    "col": {"type": "object", "additionalProperties": False, "required": list(importer_campuri()),
                            "properties": {k: camp for k in importer_campuri()}},
                }}},
        }}


def importer_campuri():
    import importer
    return importer.CAMPURI_HARTA


INSTRUCTIUNI_CITIRE = """Primesti continutul unui fisier Excel adus in aplicatia „Deszăpezire Sector 1”. Programul nu l-a \
recunoscut sau l-a citit gresit. Spune ce contine si unde se afla datele, ca programul sa le poata prelua FARA ca \
fisierul sa fie modificat. Nu rescrie datele: intorci doar harta coloanelor.

Tipuri de fisiere:
- registru: registrul de miscare (un rand = un utilaj intr-o tura): nr. de inmatriculare, sofer, foaie de parcurs, observatii, \
coloana, tip utilaj, marca, ID. Tura I = 07:00-19:00, tura III = 19:00-07:00 (pana a doua zi).
- personal: lista de soferi (nume, coloana, eventual echipa/tura). CNP-urile se ignora.
- centralizator: lista utilajelor (nr. inmatriculare, tip, marca, ID, latimi plug, solid, lichid, transport, alocare, stare/status, urgente U-0/U-1/U-2).

Pentru fiecare foaie (inclusiv cele pe care nu le folosesti, cu foloseste=false):
- rand_antet: randul cu capul de tabel (datele incep dupa el);
- col: numarul coloanei pentru fiecare camp (0 daca lipseste). „data_ora” = coloana in care fiecare rand are data si/sau \
intervalul orar. Pentru personal foloseste „nume” (si „coloana”). „cod” = coloana ID. „obs” = observatii. „stare” = status;
- data (AAAA-LL-ZZ) = data la care INCEPE tura, daca e aceeasi pentru toata foaia (din numele foii, din titlu); altfel "";
- interval: intervalul turei daca e acelasi pentru toata foaia (ex. foaie „NOAPTE” = 19:00-07:00, „ZI” = 07:00-19:00); altfel "";
- coloana_implicita: coloana de utilaje (1-4) daca e aceeasi pentru toata foaia si nu exista coloana pe rand (ex. din numele fisierului „col 3”);
- echipa: pentru personal, numele echipei/turei foii (ex. „TURA PARA ZI”); altfel "";
- nota: ce trebuie sa stie utilizatorul despre foaie (ce ai dedus si din ce), foarte scurt.
explicatie: 1-3 propozitii in romana: ce este fisierul si ce ai dedus (date, ture, coloane), plus orice nesiguranta."""


def citeste_fisier(con, nume_fisier, sheets):
    """Cere AI-ului harta coloanelor unui fisier Excel. Intoarce (harta, consum)."""
    import importer
    _gata(con)
    anthropic = _sdk()
    cheie = db.setare(con, "ai_cheie")
    model = setari(con)["model"]
    an = db.setare(con, "sezon_start")[:4]
    client = anthropic.Anthropic(api_key=cheie) if cheie else anthropic.Anthropic()
    text = importer.foi_ca_text(sheets, primele=30)
    r = client.beta.messages.create(
        model=model, max_tokens=16000, **_rezerva(model),
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": _schema_harta()}},
        system=INSTRUCTIUNI_CITIRE,
        messages=[{"role": "user", "content": f"Fisierul: {nume_fisier}\nAnul sezonului: {an}\n\n{text}"}],
    )
    consum = _consum(None, r.usage, model)
    if r.stop_reason == "refusal":
        raise ValueError("AI-ul a refuzat sa citeasca fisierul.")
    if r.stop_reason == "max_tokens":
        raise ValueError("Raspunsul AI-ului a fost taiat. Incercati din nou.")
    try:
        harta = json.loads(next(b.text for b in r.content if b.type == "text"))
    except (StopIteration, json.JSONDecodeError):
        raise ValueError("AI-ul nu a intors o harta valida a fisierului. Incercati din nou.")
    _jurnal(con, f"Citește fișierul „{nume_fisier}” pentru import.",
            "Am citit fișierul „" + nume_fisier + "”: " + (harta.get("explicatie") or "") +
            "".join(f"\n• {h['nume_foaie']}: {h['nota']}" for h in harta.get("foi", []) if h.get("foloseste") and h.get("nota")),
            consum)
    return harta


def _jurnal(con, intrebare, raspuns, consum):
    """Trece in casuta AI ce a facut AI-ul la import (si costul), daca nu lucreaza chiar atunci la alta intrebare."""
    with _STARE_LOCK:
        ocupat = STARE["lucreaza"]
    if consum[4]:
        total = float(db.setare(con, "ai_cost_total") or 0) + consum[4]
        con.execute("INSERT OR REPLACE INTO setari VALUES('ai_cost_total',?)", (f"{total:.6f}",))
    if ocupat:
        con.commit()
        return
    _repara(con)
    con.execute("INSERT INTO ai_mesaje(moment,rol,continut,text,vizibil) VALUES(?,?,?,?,1)",
                (db.acum(), "user", json.dumps(intrebare, ensure_ascii=False), intrebare))
    con.execute("INSERT INTO ai_mesaje(moment,rol,continut,text,vizibil,intrare,iesire,cache_scris,cache_citit,cost) "
                "VALUES(?,?,?,?,1,?,?,?,?,?)",
                (db.acum(), "assistant", json.dumps([{"type": "text", "text": raspuns}], ensure_ascii=False), raspuns, *consum))
    con.commit()


def verifica_importuri(con, elemente):
    """Dupa import: AI-ul compara fiecare fisier cu ce a extras programul si verifica datele fata de baza."""
    import importer
    parti = []
    buget = 140000
    for nume_fisier, sheets, analiza, iid in elemente:
        rezumat = []
        for f in analiza.get("foi", []):
            rezumat.append(f"- foaia {f['nume']}: data {f['data'] or '?'}, tura {f['tura']} ({f['interval']}), {len(f['randuri'])} randuri")
        for p in analiza.get("personal", [])[:400]:
            rezumat.append(f"- {p['nume']} | coloana {p.get('coloana') or analiza.get('coloana', '')} | {p['echipa']}")
        for u in analiza.get("utilaje", [])[:400]:
            rezumat.append(f"- {u['nr']} | {u['tip']} | {u['marca']} | ID {u['cod']} | stare {u.get('stare', '')}")
        continut = importer.foi_ca_text(sheets, maxim=max(buget // len(elemente), 20000))
        parti.append(f"### FISIERUL „{nume_fisier}” – tip recunoscut: {analiza['tip']}; importuri.id = {iid} "
                     f"(randurile lui din registru au import_id = {iid})\nCE A EXTRAS PROGRAMUL:\n" + "\n".join(rezumat) +
                     "\nCONTINUTUL EXCEL:\n" + continut)
    nume = ", ".join(f"„{e[0]}”" for e in elemente)
    text = ("Tocmai s-au importat fisierele de mai jos. Verifica-le:\n"
            "1) Compara continutul Excel cu ce a importat programul (in baza de date): date, ture, coloane, randuri lipsa sau "
            "citite gresit, soferi recunoscuti gresit.\n"
            "2) Verifica datele importate fata de restul bazei (personal, centralizator, turele vecine): nume scrise gresit, "
            "soferi in ture lipite, dubluri, foi de parcurs, utilaje defecte, echipe.\n"
            "Spune clar ce nu este corect si unde se corecteaza.\n\n" + "\n\n".join(parti))
    return trimite(con, text, adanc=True, afisat=f"Verifică importul: {nume}.")
