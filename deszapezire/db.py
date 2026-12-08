"""Baza de date SQLite si functii comune."""
import datetime as dt
import difflib
import os
import re
import sqlite3
import unicodedata

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DESZAPEZIRE_DB") or os.path.join(BASE, "date", "deszapezire.db")

INTERVALE = {"I": ["07:00-19:00"], "III": ["19:00-07:00", "00:00-07:00"]}

SCHEMA = """
CREATE TABLE IF NOT EXISTS utilaje(
  cheie TEXT PRIMARY KEY, nr TEXT NOT NULL, tip TEXT DEFAULT '', marca TEXT DEFAULT '', cod TEXT DEFAULT '',
  latime_plug TEXT DEFAULT '', latime_lucru TEXT DEFAULT '', solid TEXT DEFAULT '', lichid TEXT DEFAULT '',
  front TEXT DEFAULT '', transport TEXT DEFAULT '', alocare TEXT DEFAULT '', urg0 TEXT DEFAULT '',
  urg1 TEXT DEFAULT '', urg2 TEXT DEFAULT '', coloana TEXT DEFAULT '', ordine INTEGER DEFAULT 0,
  stare TEXT DEFAULT '', observatii TEXT DEFAULT '', sursa TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS angajati(
  id INTEGER PRIMARY KEY, nume TEXT NOT NULL, cheie TEXT NOT NULL UNIQUE, program TEXT DEFAULT '12h',
  functie TEXT DEFAULT 'Sofer', coloana TEXT DEFAULT '', echipa TEXT DEFAULT '',
  demisionat INTEGER NOT NULL DEFAULT 0, data_demisie TEXT DEFAULT '', de_verificat INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS alias(
  cheie TEXT PRIMARY KEY, angajat_id INTEGER NOT NULL REFERENCES angajati(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS registru(
  id INTEGER PRIMARY KEY, data TEXT NOT NULL, tura TEXT NOT NULL, interval TEXT NOT NULL,
  coloana TEXT DEFAULT '', cheie_utilaj TEXT NOT NULL, nr TEXT NOT NULL, tip TEXT DEFAULT '',
  marca TEXT DEFAULT '', cod TEXT DEFAULT '', angajat_id INTEGER REFERENCES angajati(id),
  foaie TEXT DEFAULT '', observatii TEXT DEFAULT '', sursa TEXT DEFAULT 'manual',
  sofer_text TEXT DEFAULT '', import_id INTEGER);
CREATE INDEX IF NOT EXISTS ix_registru ON registru(data, tura);
CREATE TABLE IF NOT EXISTS pontaj_manual(
  angajat_id INTEGER NOT NULL REFERENCES angajati(id) ON DELETE CASCADE,
  data TEXT NOT NULL, tura TEXT NOT NULL, PRIMARY KEY(angajat_id, data, tura));
CREATE TABLE IF NOT EXISTS tichete(
  id INTEGER PRIMARY KEY, data TEXT NOT NULL, interval TEXT NOT NULL, cheie_utilaj TEXT NOT NULL,
  nr TEXT NOT NULL, tip TEXT DEFAULT '', marca TEXT DEFAULT '', cod TEXT DEFAULT '',
  kg REAL NOT NULL DEFAULT 0, mentiune TEXT DEFAULT '', arhivat INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS ore_mp(
  id INTEGER PRIMARY KEY, data TEXT NOT NULL, interval TEXT NOT NULL, cheie_utilaj TEXT NOT NULL,
  nr TEXT NOT NULL, tip TEXT DEFAULT '', marca TEXT DEFAULT '', cod TEXT DEFAULT '',
  minute INTEGER NOT NULL DEFAULT 0, index_pornire TEXT DEFAULT '', index_oprire TEXT DEFAULT '',
  mentiune TEXT DEFAULT '', arhivat INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS importuri(
  id INTEGER PRIMARY KEY, moment TEXT NOT NULL, fisier TEXT NOT NULL, tip TEXT NOT NULL,
  rezumat TEXT DEFAULT '', continut BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS registru_arhiva(
  aid INTEGER PRIMARY KEY, moment TEXT NOT NULL, motiv TEXT NOT NULL, inlocuit_de INTEGER,
  data TEXT, tura TEXT, interval TEXT, coloana TEXT, cheie_utilaj TEXT, nr TEXT, tip TEXT, marca TEXT,
  cod TEXT, angajat_id INTEGER, foaie TEXT, observatii TEXT, sursa TEXT, sofer_text TEXT, import_id INTEGER,
  sofer TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS setari(cheie TEXT PRIMARY KEY, valoare TEXT);
CREATE TABLE IF NOT EXISTS ore_utilaje(
  cheie_utilaj TEXT NOT NULL, nr TEXT NOT NULL, data TEXT NOT NULL, ore REAL NOT NULL,
  observatii TEXT DEFAULT '', moment TEXT DEFAULT '', PRIMARY KEY(cheie_utilaj, data));
CREATE TABLE IF NOT EXISTS ai_mesaje(
  id INTEGER PRIMARY KEY, moment TEXT NOT NULL, rol TEXT NOT NULL, continut TEXT NOT NULL,
  text TEXT DEFAULT '', vizibil INTEGER NOT NULL DEFAULT 1, intrare INTEGER DEFAULT 0, iesire INTEGER DEFAULT 0,
  cache_scris INTEGER DEFAULT 0, cache_citit INTEGER DEFAULT 0, cost REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS formate_invatate(
  id INTEGER PRIMARY KEY, amprenta TEXT UNIQUE NOT NULL, tip TEXT NOT NULL, sablon TEXT NOT NULL,
  fisier TEXT DEFAULT '', moment TEXT DEFAULT '', folosiri INTEGER DEFAULT 0);
INSERT OR IGNORE INTO setari VALUES('sezon_start','2026-11-28');
INSERT OR IGNORE INTO setari VALUES('sezon_sfarsit','2027-03-15');
"""


def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


COLOANE_NOI = {"utilaje": {"stare": "TEXT DEFAULT ''", "observatii": "TEXT DEFAULT ''", "sursa": "TEXT DEFAULT ''"}}


def init():
    con = connect()
    # bazele de date mai vechi: tabelul utilaje primeste coloanele noi
    for tabel, coloane in COLOANE_NOI.items():
        if con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (tabel,)).fetchone():
            exista = {r[1] for r in con.execute(f"PRAGMA table_info({tabel})")}
            for c, tip in coloane.items():
                if c not in exista:
                    con.execute(f"ALTER TABLE {tabel} ADD COLUMN {c} {tip}")
    con.executescript(SCHEMA)
    con.commit()
    con.close()
    normalizeaza_personal()


def uneste(con, sursa, tinta):
    """Muta toate prezentele persoanei 'sursa' la 'tinta'."""
    s = con.execute("SELECT * FROM angajati WHERE id=?", (sursa,)).fetchone()
    con.execute("UPDATE registru SET angajat_id=? WHERE angajat_id=?", (tinta, sursa))
    con.execute("UPDATE registru_arhiva SET angajat_id=? WHERE angajat_id=?", (tinta, sursa))
    con.execute("INSERT OR IGNORE INTO pontaj_manual SELECT ?,data,tura FROM pontaj_manual WHERE angajat_id=?",
                (tinta, sursa))
    con.execute("UPDATE alias SET angajat_id=? WHERE angajat_id=?", (tinta, sursa))
    con.execute("DELETE FROM angajati WHERE id=?", (sursa,))
    con.execute("INSERT OR REPLACE INTO alias VALUES(?,?)", (s["cheie"], tinta))


def normalizeaza_personal():
    """Aplica regula de scriere si numelor deja salvate; cele devenite identice se unesc."""
    con = connect()
    try:
        grupe = {}
        for a in con.execute("SELECT * FROM angajati ORDER BY de_verificat, id"):
            grupe.setdefault(cheie_nume(a["nume"]) or a["cheie"], []).append(a)
        de_facut = [(k, g) for k, g in grupe.items()
                    if len(g) > 1 or g[0]["cheie"] != k or g[0]["nume"] != (nume_normal(g[0]["nume"]) or g[0]["nume"])]
        if not de_facut:
            return []
        backup()
        unite = []
        for _, g in de_facut:
            for dublura in g[1:]:
                uneste(con, dublura["id"], g[0]["id"])
                unite.append((dublura["nume"], g[0]["nume"]))
        for k, g in de_facut:
            con.execute("UPDATE angajati SET nume=?, cheie=? WHERE id=?",
                        (nume_normal(g[0]["nume"]) or g[0]["nume"], k, g[0]["id"]))
        con.commit()
        for veche, noua in unite:
            print(f"Nume unite: '{veche}' -> '{noua}'")
        return unite
    finally:
        con.close()


def backup():
    """Copie de siguranta inainte de import."""
    if not os.path.exists(DB_PATH):
        return
    folder = os.path.join(os.path.dirname(DB_PATH), "backup")
    os.makedirs(folder, exist_ok=True)
    name = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".db"
    src = connect()
    dst = sqlite3.connect(os.path.join(folder, name))
    src.backup(dst)
    dst.close()
    src.close()
    for old in sorted(os.listdir(folder))[:-30]:
        os.remove(os.path.join(folder, old))


COLOANE_REGISTRU = ("data,tura,interval,coloana,cheie_utilaj,nr,tip,marca,cod,angajat_id,"
                    "foaie,observatii,sursa,sofer_text,import_id")


def acum():
    return dt.datetime.now().isoformat(sep=" ", timespec="seconds")


def arhiveaza_registru(con, unde, params, motiv, inlocuit_de=None):
    """Muta randurile din registru in arhiva; nimic nu se pierde."""
    con.execute(
        f"INSERT INTO registru_arhiva(moment,motiv,inlocuit_de,{COLOANE_REGISTRU},sofer) "
        f"SELECT ?,?,?,{COLOANE_REGISTRU},"
        "COALESCE((SELECT nume FROM angajati a WHERE a.id=registru.angajat_id), sofer_text) "
        f"FROM registru WHERE {unde}", (acum(), motiv, inlocuit_de, *params))
    return con.execute(f"DELETE FROM registru WHERE {unde}", params).rowcount


def curat(s):
    return " ".join(str(s or "").split())


def fara_diacritice(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def nume_normal(s):
    """Numele scris curat: majuscule, fara virgule/puncte/alte semne, fara spatii duble."""
    s = unicodedata.normalize("NFC", str(s or "")).upper()
    s = curat(re.sub(r"[^\w\s()-]|_", " ", s))
    return re.sub(r"\s*-[\s-]*", "-", s).strip("- ")


def cheie_nume(s):
    """Cheia de comparare: nici liniutele, nici diacriticele nu deosebesc doua nume."""
    return " ".join(re.sub(r"[-()]", " ", fara_diacritice(nume_normal(s))).split())


def alta_ordine(a, b):
    return a != b and sorted(a.split()) == sorted(b.split())


def cheie_nr(s):
    return re.sub(r"[\s-]", "", str(s or "").upper())


def nr_afisat(s):
    return curat(s).upper()


def observatie(s):
    s = curat(s)
    return "Aşteptare" if fara_diacritice(s).lower() == "asteptare" else s


def ture_vecine(data, tura):
    """Turele lipite de (data, tura): intre ele soferul nu ar avea odihna.

    Tura I  = data 07:00-19:00; tura III = data 19:00 -> data+1 07:00.
    I(D) se lipeste de III(D-1) (iese la 07:00) si de III(D) (intra la 19:00);
    III(D) se lipeste de I(D) si de I(D+1). III(D) urmata de III(D+1) este permisa (12 h odihna)."""
    d = dt.date.fromisoformat(data)
    if tura == "I":
        return [((d - dt.timedelta(days=1)).isoformat(), "III"), (data, "III")]
    return [(data, "I"), ((d + dt.timedelta(days=1)).isoformat(), "I")]


def data_calendar(data, interval):
    """Data la care incepe efectiv intervalul (00:00-07:00 cade in ziua urmatoare turei)."""
    d = dt.date.fromisoformat(data)
    return d + dt.timedelta(days=1) if interval.startswith("00") else d


def eticheta_tura(data, tura):
    return f"{data[8:10]}.{data[5:7]} {tura}"


def setare(con, cheie):
    r = con.execute("SELECT valoare FROM setari WHERE cheie=?", (cheie,)).fetchone()
    return r[0] if r else ""


def nume_apropiate(cheie, chei, maxim=3):
    """Nume care par a fi aceeasi persoana (prenume in plus sau greseala de scriere)."""
    cuv = set(cheie.split())
    gasite = [k for k in chei if alta_ordine(k, cheie)]
    gasite += [k for k in chei if k != cheie and len(cuv & set(k.split())) >= 2
               and (cuv <= set(k.split()) or set(k.split()) <= cuv)]
    gasite += [k for k in difflib.get_close_matches(cheie, list(chei), maxim, 0.85) if k != cheie]
    return list(dict.fromkeys(gasite))[:maxim]


def gaseste_angajat(con, nume):
    k = cheie_nume(nume)
    if not k:
        return None
    r = con.execute("SELECT * FROM angajati WHERE cheie=?", (k,)).fetchone()
    if r:
        return r
    return con.execute("SELECT a.* FROM alias l JOIN angajati a ON a.id=l.angajat_id WHERE l.cheie=?",
                       (k,)).fetchone()


def adauga_angajat(con, nume, program="12h", functie="Sofer", coloana="", echipa="", de_verificat=0):
    cur = con.execute(
        "INSERT INTO angajati(nume,cheie,program,functie,coloana,echipa,de_verificat) VALUES(?,?,?,?,?,?,?)",
        (nume_normal(nume), cheie_nume(nume), program, functie, coloana, echipa, de_verificat))
    return cur.lastrowid


def utilaj(con, nr):
    return con.execute("SELECT * FROM utilaje WHERE cheie=?", (cheie_nr(nr),)).fetchone()
