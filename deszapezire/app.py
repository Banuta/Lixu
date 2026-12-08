"""Server web local. Pornire:  python app.py   apoi  http://127.0.0.1:8765"""
import datetime as dt
import json
import os
import re
import secrets
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import ai
import db
import exporter
import fise
import importer
import ore_utilaje
import pontaj
import validare
import xlsx

PORT = int(os.environ.get("DESZAPEZIRE_PORT", "8765"))
STATIC = os.path.join(db.BASE, "static")
IMPORTURI = {}          # token -> (nume fisier, analiza, continut)
LOCK = threading.Lock()


class Refuz(ValueError):
    pass


def _rand_din_date(con, d):
    data = dt.date.fromisoformat(d.get("data", "")).isoformat()
    tura, interval = d.get("tura"), d.get("interval")
    if interval not in db.INTERVALE.get(tura, []):
        raise Refuz("Tura sau intervalul nu sunt corecte.")
    nr = db.nr_afisat(d.get("nr"))
    if not nr:
        raise Refuz("Completati numarul de inmatriculare.")
    u = db.utilaj(con, nr)
    sofer = db.curat(d.get("sofer"))
    vechi = con.execute("SELECT * FROM registru WHERE id=?", (d.get("id"),)).fetchone() if d.get("id") else None
    angajat, sofer_text = None, ""
    if sofer:
        a = db.gaseste_angajat(con, sofer)
        if a:
            angajat = a["id"]
        elif vechi and db.cheie_nume(vechi["sofer_text"]) == db.cheie_nume(sofer):
            sofer_text = vechi["sofer_text"]
        else:
            raise Refuz(f"{sofer} nu exista in Personal. Adaugati persoana intai.")

    def camp(c):
        return u[c] if u else (vechi[c] if vechi else "")

    return {"data": data, "tura": tura, "interval": interval, "coloana": db.curat(d.get("coloana")),
            "cheie_utilaj": db.cheie_nr(nr), "nr": u["nr"] if u else nr, "tip": camp("tip"),
            "marca": camp("marca"), "cod": camp("cod"), "angajat_id": angajat, "sofer_text": sofer_text,
            "foaie": db.curat(d.get("foaie")), "observatii": db.observatie(d.get("observatii"))}


def _insereaza(con, rec):
    con.execute(f"INSERT INTO registru({','.join(rec)}) VALUES({','.join('?' * len(rec))})", list(rec.values()))


# ---------------------------------------------------------------- GET

def api_get(con, cale, q):
    if cale == "tablou":
        p = validare.verifica(con)
        n = lambda sql: con.execute(sql).fetchone()[0]
        return {"probleme": p, "statistici": {
            "Utilaje in centralizator": n("SELECT COUNT(*) FROM utilaje"),
            "Personal activ": n("SELECT COUNT(*) FROM angajati WHERE demisionat=0"),
            "Randuri in registru": n("SELECT COUNT(*) FROM registru"),
            "Erori": sum(x["nivel"] == "eroare" for x in p),
            "Avertismente": sum(x["nivel"] != "eroare" for x in p)}}
    if cale == "rand":
        r = validare.randuri_registru(con, "WHERE r.id=?", (q.get("id"),))
        if not r:
            raise Refuz("Randul nu mai exista.")
        return r[0]
    if cale == "export/previzualizare":
        return exporter.previzualizare(con, q.get("foaie", ""))
    if cale == "ture":
        return [dict(r) for r in con.execute(
            "SELECT data, tura, COUNT(*) AS randuri FROM registru GROUP BY data, tura "
            "ORDER BY data DESC, tura DESC")]
    if cale == "registru":
        data, tura = q.get("data", ""), q.get("tura", "")
        randuri = validare.randuri_registru(con, "WHERE r.data=? AND r.tura=?", (data, tura))
        ids = {r["id"] for r in randuri}
        probleme = [p for p in validare.verifica(con)
                    if (p["data"] == data and p["tura"] in (tura, "")) or ids & set(p["ids"])]
        return {"randuri": randuri, "probleme": probleme}
    if cale == "personal":
        lista = [dict(r) for r in con.execute("SELECT * FROM angajati ORDER BY cheie")]
        chei = {a["cheie"]: a for a in lista if not a["de_verificat"]}
        for a in lista:
            a["sugestii"] = []
            if a["de_verificat"]:
                a["sugestii"] = [{"id": chei[k]["id"], "nume": chei[k]["nume"]}
                                 for k in db.nume_apropiate(a["cheie"], chei)]
        return lista
    if cale == "formate":
        return [dict(r) for r in con.execute("SELECT id,tip,fisier,moment,folosiri FROM formate_invatate ORDER BY id DESC")]
    if cale == "importuri":
        return {"importuri": [dict(r) for r in con.execute(
                    "SELECT id,moment,fisier,tip,rezumat,length(continut) AS marime, "
                    "(SELECT COUNT(*) FROM registru_arhiva a WHERE a.inlocuit_de=i.id) AS inlocuite "
                    "FROM importuri i ORDER BY id DESC")],
                "arhiva": [dict(r) for r in con.execute(
                    "SELECT * FROM registru_arhiva ORDER BY aid DESC LIMIT 1000")]}
    if cale == "utilaje":
        return [dict(r) for r in con.execute("SELECT * FROM utilaje ORDER BY ordine=0, ordine, rowid")]
    if cale == "pontaj":
        return pontaj.calculeaza(con, q["start"], q["sfarsit"])
    if cale == "ore_utilaje":
        return ore_utilaje.calculeaza(con, q["start"], q["sfarsit"])
    if cale == "ore_utilaje/ultimele":
        return ore_utilaje.ultimele(con)
    if cale in fise.TABELE:
        return fise.lista(con, cale, 1 if q.get("arhivat") == "1" else 0)
    if cale == "setari":
        return {r[0]: r[1] for r in con.execute("SELECT * FROM setari WHERE cheie NOT LIKE 'ai_%'")}
    if cale == "ai/conversatie":
        return ai.conversatie(con)
    raise KeyError(cale)


# ---------------------------------------------------------------- POST

def api_post(con, cale, d):
    if cale == "ore_utilaje/salveaza":
        try:
            return ore_utilaje.salveaza(con, d)
        except ValueError as e:
            raise Refuz(str(e)) from None
    if cale in ("import/confirma", "import/verifica"):
        if d.get("token") not in IMPORTURI:
            raise Refuz("Analiza a expirat. Incarcati din nou fisierul.")
        nume, analiza, continut = IMPORTURI[d["token"]][:3]
        if len(IMPORTURI[d["token"]]) > 3:
            raise Refuz("Fisierul a fost deja importat. Incarcati-l din nou pentru un reimport.")
        if cale == "import/verifica":
            return _simuleaza(con, analiza, nume, d)
        db.backup()
        iid = con.execute("INSERT INTO importuri(moment,fisier,tip,continut) VALUES(?,?,?,?)",
                          (db.acum(), nume, analiza["tip"], continut)).lastrowid
        raport = importer.salveaza(con, analiza, nume, d, iid)
        con.execute("UPDATE importuri SET rezumat=? WHERE id=?", (" ".join(raport["mesaje"]), iid))
        noi = {r[0] for r in con.execute("SELECT id FROM registru WHERE import_id=?", (iid,))}
        raport["probleme"] = [p for p in validare.verifica(con) if noi & set(p["ids"])]
        raport["import_id"] = iid
        if analiza.get("harta") and importer.invata_format(con, xlsx.read_workbook(continut), analiza["harta"], nume):
            raport["mesaje"].append("Am învățat formatul acestui fișier: data viitoare îl citește programul, fără AI și gratuit.")
        if analiza.get("format_id"):
            con.execute("UPDATE formate_invatate SET folosiri=folosiri+1 WHERE id=?", (analiza["format_id"],))
        IMPORTURI[d["token"]] = (nume, analiza, continut, iid)     # pastrat pentru verificarea AI
        return raport
    if cale == "registru/observatii":
        if not con.execute("UPDATE registru SET observatii=? WHERE id=?",
                           (db.observatie(d.get("observatii")), d["id"])).rowcount:
            raise Refuz("Randul nu mai exista.")
        return {}
    if cale == "registru/schimbare":
        a = con.execute("SELECT * FROM registru WHERE id=?", (d["vechi"],)).fetchone()
        b = con.execute("SELECT * FROM registru WHERE id=?", (d["nou"],)).fetchone()
        if not a or not b or a["id"] == b["id"] or (a["data"], a["tura"], a["angajat_id"]) != (b["data"], b["tura"], b["angajat_id"]):
            raise Refuz("Randurile nu sunt ale aceluiasi sofer in aceeasi tura.")
        con.execute("UPDATE registru SET observatii=? WHERE id=?", (f"Înlocuită de {b['nr']}", a["id"]))
        con.execute("UPDATE registru SET observatii=? WHERE id=?", (f"Înlocuieşte {a['nr']}", b["id"]))
        return {}
    if cale == "registru/salveaza":
        rec = _rand_din_date(con, d)
        rid = int(d["id"]) if d.get("id") else None
        motive = validare.conflicte_rand(con, rec, rid)
        if rid:
            # la un rand existent refuzam doar problemele NOI, ca randurile importate cu erori sa poata fi corectate pe rand
            vechi = con.execute("SELECT * FROM registru WHERE id=?", (rid,)).fetchone()
            if not vechi:
                raise Refuz("Randul nu mai exista.")
            if all(vechi[k] == rec[k] for k in ("data", "tura", "cheie_utilaj", "angajat_id", "foaie")):
                motive = []
            else:
                existente = set(validare.conflicte_rand(con, dict(vechi), rid))
                motive = [m for m in motive if m not in existente]
        if motive:
            raise Refuz(" ".join(motive))
        if d.get("id"):
            con.execute(f"UPDATE registru SET {','.join(k + '=?' for k in rec)} WHERE id=?",
                        list(rec.values()) + [int(d["id"])])
        else:
            _insereaza(con, rec)
        return {"avertisment": "" if db.utilaj(con, rec["nr"]) else f"{rec['nr']} NU exista in centralizator."}
    if cale == "registru/sterge":
        db.arhiveaza_registru(con, "id=?", (d["id"],), "sters manual")
        return {}
    if cale == "registru/sterge-tura":
        n = db.arhiveaza_registru(con, "data=? AND tura=?", (d["data"], d["tura"]), "tura stearsa manual")
        return {"sterse": n}
    if cale == "arhiva/restaureaza":
        r = con.execute("SELECT * FROM registru_arhiva WHERE aid=?", (d["aid"],)).fetchone()
        if not r:
            raise Refuz("Randul nu mai exista in arhiva.")
        rec = {c: r[c] for c in db.COLOANE_REGISTRU.split(",")}
        if rec["angajat_id"] and not con.execute("SELECT 1 FROM angajati WHERE id=?", (rec["angajat_id"],)).fetchone():
            a = db.gaseste_angajat(con, r["sofer"])
            rec["angajat_id"], rec["sofer_text"] = (a["id"], "") if a else (None, r["sofer"])
        motive = validare.conflicte_rand(con, rec)
        if motive:
            raise Refuz("Nu pot restaura: " + " ".join(motive))
        _insereaza(con, rec)
        con.execute("DELETE FROM registru_arhiva WHERE aid=?", (r["aid"],))
        return {}
    if cale == "registru/genereaza":
        data = dt.date.fromisoformat(d.get("data", "")).isoformat()
        tura, interval, col = d.get("tura"), d.get("interval"), db.curat(d.get("coloana"))
        if interval not in db.INTERVALE.get(tura, []):
            raise Refuz("Tura sau intervalul nu sunt corecte.")
        # modelul este cea mai recenta tura de dinainte (numai din sezonul curent)
        ultima = con.execute("SELECT data,tura,interval FROM registru WHERE coloana=? AND data BETWEEN ? AND ? "
                             "AND NOT(data=? AND tura=?) ORDER BY data DESC, tura DESC LIMIT 1",
                             (col, db.setare(con, "sezon_start"), data, data, tura)).fetchone()
        if ultima:
            nrs = [r[0] for r in con.execute("SELECT nr FROM registru WHERE coloana=? AND data=? AND tura=? "
                                              "AND interval=? ORDER BY id", (col, *ultima))]
        else:
            nrs = [r[0] for r in con.execute("SELECT nr FROM utilaje WHERE coloana=? ORDER BY ordine", (col,))]
        if not nrs:
            raise Refuz(f"Nu am utilaje pentru coloana {col}. Setati coloana in Centralizator.")
        exista = {r[0] for r in con.execute("SELECT cheie_utilaj FROM registru WHERE data=? AND tura=?", (data, tura))}
        n = 0
        for nr in nrs:
            if db.cheie_nr(nr) not in exista:
                _insereaza(con, _rand_din_date(con, {"data": data, "tura": tura, "interval": interval,
                                                     "coloana": col, "nr": nr, "observatii": "Aşteptare"}))
                exista.add(db.cheie_nr(nr))
                n += 1
        return {"adaugate": n}
    if cale == "registru/numeroteaza":
        start = db.curat(d.get("start"))
        if not re.fullmatch(r"\d{1,12}", start):
            raise Refuz("Primul numar de foaie trebuie sa fie format din cifre.")
        ids = [r[0] for r in con.execute(
            "SELECT id FROM registru WHERE data=? AND tura=? AND coloana=? AND foaie='' ORDER BY id",
            (d["data"], d["tura"], db.curat(d.get("coloana"))))]
        folosite = {r[0] for r in con.execute("SELECT foaie FROM registru")}
        n = int(start)
        for i in ids:
            while str(n) in folosite:
                n += 1
            con.execute("UPDATE registru SET foaie=? WHERE id=?", (str(n), i))
            n += 1
        return {"numerotate": len(ids)}
    if cale == "personal/salveaza":
        scris = db.curat(d.get("nume"))
        nume = db.nume_normal(scris)
        if not db.cheie_nume(nume):
            raise Refuz("Completati numele.")
        a = db.gaseste_angajat(con, nume)
        pid = int(d["id"]) if d.get("id") else None
        if a and a["id"] != pid:
            raise Refuz(f"Exista deja: {a['nume']}.")
        demis = 1 if d.get("demisionat") else 0
        data_dem = ""
        if demis:
            data_dem = dt.date.fromisoformat(d.get("data_demisie") or dt.date.today().isoformat()).isoformat()
        if pid is None:
            pid = db.adauga_angajat(con, nume)
        con.execute("UPDATE angajati SET nume=?,cheie=?,program=?,functie=?,coloana=?,echipa=?,demisionat=?,"
                    "data_demisie=?,de_verificat=0 WHERE id=?",
                    (nume, db.cheie_nume(nume), db.curat(d.get("program")), db.curat(d.get("functie")),
                     db.curat(d.get("coloana")), db.curat(d.get("echipa")), demis, data_dem, pid))
        note = []
        if scris.upper() != nume:
            note.append(f"Nume trecut normal: {nume}.")
        k = db.cheie_nume(nume)
        note += [f"ATENTIE: {r['nume']} are aceleasi cuvinte in alta ordine. Verificati sa nu fie aceeasi persoana."
                 for r in con.execute("SELECT nume,cheie FROM angajati WHERE id<>?", (pid,)) if db.alta_ordine(r["cheie"], k)]
        return {"avertisment": " ".join(note)}
    if cale == "personal/confirma":
        con.execute("UPDATE angajati SET de_verificat=0 WHERE id=?", (d["id"],))
        return {}
    if cale == "personal/uneste":
        sursa, tinta = int(d["sursa"]), int(d["tinta"])
        if sursa == tinta or any(not con.execute("SELECT 1 FROM angajati WHERE id=?", (x,)).fetchone()
                                 for x in (sursa, tinta)):
            raise Refuz("Alegeti doua persoane diferite.")
        db.uneste(con, sursa, tinta)
        return {}
    if cale == "personal/sterge":
        if con.execute("SELECT 1 FROM registru WHERE angajat_id=?", (d["id"],)).fetchone():
            raise Refuz("Persoana apare in registru. Folositi bifa de demisie in loc de stergere.")
        con.execute("DELETE FROM angajati WHERE id=?", (d["id"],))
        return {}
    if cale == "utilaje/salveaza":
        nr = db.nr_afisat(d.get("nr"))
        if not nr:
            raise Refuz("Completati numarul de inmatriculare.")
        campuri = ["tip", "marca", "cod", "latime_plug", "latime_lucru", "solid", "lichid", "front",
                   "transport", "alocare", "urg0", "urg1", "urg2", "coloana", "stare", "observatii"]
        rec = {c: db.curat(d.get(c)) for c in campuri}
        rec.update(cheie=db.cheie_nr(nr), nr=nr)
        veche = d.get("cheie")
        if rec["cheie"] != veche and db.utilaj(con, nr):
            raise Refuz(f"{nr} exista deja in centralizator.")
        if veche:
            con.execute(f"UPDATE utilaje SET {','.join(k + '=?' for k in rec)} WHERE cheie=?",
                        list(rec.values()) + [veche])
        else:
            rec["ordine"] = con.execute("SELECT COALESCE(MAX(ordine),0)+1 FROM utilaje").fetchone()[0]
            con.execute(f"INSERT INTO utilaje({','.join(rec)}) VALUES({','.join('?' * len(rec))})", list(rec.values()))
        return {}
    if cale == "formate/sterge":
        con.execute("DELETE FROM formate_invatate WHERE id=?", (d["id"],))
        return {}
    if cale == "utilaje/sterge":
        con.execute("DELETE FROM utilaje WHERE cheie=?", (d["cheie"],))
        return {}
    if cale == "ai/trimite":
        return ai.trimite(con, d.get("text"), adanc=bool(d.get("adanc")))
    if cale == "ai/nou":
        return ai.conversatie_noua(con)
    if cale == "ai/setari":
        return ai.salveaza_setari(con, d)
    if cale == "ai/verifica-importuri":
        elemente = []
        for x in d.get("importuri", []):
            if x.get("token") in IMPORTURI and len(IMPORTURI[x["token"]]) > 3:
                nume, analiza, continut, iid = IMPORTURI[x["token"]]
                elemente.append((nume, xlsx.read_workbook(continut), analiza, iid))
        if not elemente:
            raise Refuz("Nu am gasit fisierele importate. Incarcati-le din nou.")
        return ai.verifica_importuri(con, elemente)
    if cale == "pontaj/comuta":
        return {"actiune": pontaj.comuta(con, int(d["angajat_id"]), d["data"], d["tura"])}
    m = re.fullmatch(r"(tichete|ore_mp)/(salveaza|arhiveaza|sterge)", cale)
    if m:
        tabel, actiune = m[1], m[2]
        if actiune == "salveaza":
            return fise.salveaza(con, tabel, d)
        if actiune == "arhiveaza":
            con.execute(f"UPDATE {tabel} SET arhivat=? WHERE id=?", (1 if d.get("arhivat") else 0, d["id"]))
        else:
            con.execute(f"DELETE FROM {tabel} WHERE id=?", (d["id"],))
        return {}
    if cale == "setari":
        a = dt.date.fromisoformat(d["sezon_start"])
        b = dt.date.fromisoformat(d["sezon_sfarsit"])
        if not 0 <= (b - a).days <= 400:
            raise Refuz("Perioada sezonului nu este corecta.")
        con.execute("UPDATE setari SET valoare=? WHERE cheie='sezon_start'", (a.isoformat(),))
        con.execute("UPDATE setari SET valoare=? WHERE cheie='sezon_sfarsit'", (b.isoformat(),))
        return {}
    raise KeyError(cale)


def _simuleaza(con, analiza, nume, d):
    """Importa de proba, verifica si anuleaza totul."""
    try:
        importer.salveaza(con, analiza, nume, dict(d, istoric=False), -1)
        ids = [r[0] for r in con.execute("SELECT id FROM registru WHERE import_id=-1 ORDER BY id")]
        pozitii = []
        for i, f in enumerate(analiza.get("foi", [])):
            o = d["foi"][i] if i < len(d.get("foi", [])) else {}
            if o.get("ignora"):
                continue
            corecturi = o.get("randuri") or [{}] * len(f["randuri"])
            pozitii += [[i, j] for j, c in enumerate(corecturi) if not c.get("sterge")]
        unde = dict(zip(ids, pozitii))
        probleme = [{"nivel": p["nivel"], "cod": p["cod"], "mesaj": p["mesaj"],
                     "pozitii": [unde[i] for i in p["ids"] if i in unde]}
                    for p in validare.verifica(con) if set(p["ids"]) & set(unde)]
        return {"probleme": probleme}
    finally:
        con.rollback()


def analizeaza_fisier(con, nume, continut, analiza=None):
    an = int(db.setare(con, "sezon_start")[:4])
    try:
        if analiza is None:
            try:
                analiza = importer.analizeaza(continut, nume, an)
            except ValueError as e:
                if "Nu recunosc" not in str(e):
                    raise
                # un format citit deja o data de AI: programul il stie, fara AI si fara cost
                analiza = importer.din_formate_invatate(con, xlsx.read_workbook(continut), nume, an)
                if analiza is None:
                    raise
    except ValueError as e:
        if ai.disponibil(con) and "Nu recunosc" in str(e):
            raise Refuz(str(e) + " [ai]")
        raise
    except Exception:
        traceback.print_exc()
        raise Refuz("Fisierul nu poate fi citit. Verificati ca este un .xlsx valid.")
    token = secrets.token_hex(8)
    while len(IMPORTURI) >= 20:
        del IMPORTURI[next(iter(IMPORTURI))]
    IMPORTURI[token] = (nume, analiza, continut)
    r = {"token": token, "fisier": nume, "tip": analiza["tip"], "ai": analiza.get("ai", ""),
         "ai_disponibil": ai.disponibil(con), "citit_de": analiza.get("sursa", "program"),
         "format_fisier": analiza.get("format_fisier", "")}
    r["nr_personal"] = len(analiza.get("personal", []))
    r["nr_utilaje"] = len(analiza.get("utilaje", []))
    r["nr_tichete"] = len(analiza.get("tichete", []))
    r["nr_ore"] = len(analiza.get("ore_mp", []))
    r["nr_istoric"] = sum(len(f["randuri"]) for f in analiza.get("istoric", []))
    r["coloana"] = analiza.get("coloana", "")
    are_centralizator = con.execute("SELECT COUNT(*) FROM utilaje").fetchone()[0] > 0
    r["fara_centralizator"] = not are_centralizator and analiza["tip"] in ("registru", "principal")
    r["soferi_noi"] = importer.soferi_noi(con, analiza)
    r["scrise_diferit"] = importer.nume_scrise_diferit(con, analiza) if analiza["tip"] != "centralizator" else []
    r["foi"] = []
    for f in analiza.get("foi", []):
        cols = {x["coloana"] for x in f["randuri"]}
        exista = sum(con.execute("SELECT COUNT(*) FROM registru WHERE data=? AND tura=? AND interval=? AND coloana=?",
                                 (f["data"], f["tura"], f["interval"], c)).fetchone()[0] for c in cols)
        lipsa = [x["nr"] for x in f["randuri"] if not db.utilaj(con, x["nr"])] if are_centralizator else []
        r["foi"].append({"nume": f["nume"], "data": f["data"], "tura": f["tura"], "interval": f["interval"],
                         "coloana": f["coloana"], "randuri": len(f["randuri"]), "note": f["note"],
                         "detalii": [{k: x[k] for k in ("nr", "sofer", "foaie", "obs")} for x in f["randuri"]],
                         "existente": exista, "lipsa_centralizator": lipsa})
    return r


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _trimite(self, cod, corp, tip="application/json; charset=utf-8", extra=()):
        if not isinstance(corp, bytes):
            corp = json.dumps(corp, ensure_ascii=False).encode()
        self.send_response(cod)
        self.send_header("Content-Type", tip)
        self.send_header("Content-Length", str(len(corp)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corp)

    def _gazda_ok(self):
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _ruleaza(self, fn):
        with LOCK:
            con = db.connect()
            try:
                rezultat = fn(con)
                con.commit()
                return rezultat
            finally:
                con.close()          # fara commit = anulare

    def _raspunde(self, fn):
        try:
            self._trimite(200, self._ruleaza(fn))
        except KeyError as e:
            self._trimite(400, {"eroare": f"Cerere incompleta sau necunoscuta: {e}"})
        except ValueError as e:
            self._trimite(400, {"eroare": str(e)})
        except Exception as e:
            traceback.print_exc()
            self._trimite(500, {"eroare": f"Eroare interna: {e}"})

    def _citeste_cu_ai(self, nume, corp):
        """AI-ul citeste fisierul; apelul dureaza, deci se face fara a bloca restul aplicatiei."""
        try:
            sheets = xlsx.read_workbook(corp)
        except Exception:
            return self._trimite(400, {"eroare": "Fisierul nu poate fi citit. Verificati ca este un .xlsx valid."})
        con = db.connect()
        try:
            harta = ai.citeste_fisier(con, nume, sheets)
            analiza = importer.din_harta(sheets, harta, int(db.setare(con, "sezon_start")[:4]))
            analiza.update(sursa="ai", harta=harta)
        except ValueError as e:
            return self._trimite(400, {"eroare": str(e)})
        except Exception as e:
            traceback.print_exc()
            return self._trimite(500, {"eroare": f"AI-ul nu a putut citi fisierul: {e}"})
        finally:
            con.close()
        self._raspunde(lambda con: analizeaza_fisier(con, nume, corp, analiza))

    def do_GET(self):
        if not self._gazda_ok():
            return self._trimite(403, {"eroare": "Acces refuzat."})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/api/export":
            def construieste(con):
                erori = [p for p in validare.verifica(con) if p["nivel"] == "eroare"]
                if erori and q.get("ciorna") != "1":
                    raise Refuz(f"Exista {len(erori)} erori. Corectati-le sau exportati ciorna.")
                return exporter.exporta(con)
            try:
                continut = self._ruleaza(construieste)
            except ValueError as e:
                return self._trimite(400, {"eroare": str(e)})
            nume = ("CIORNA " if q.get("ciorna") == "1" else "") + f"Registru miscare {dt.date.today():%d.%m.%Y}.xlsx"
            return self._trimite(200, continut,
                                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 [("Content-Disposition", f'attachment; filename="{nume}"')])
        if u.path == "/api/import/fisier":
            try:
                r = self._ruleaza(lambda con: con.execute(
                    "SELECT fisier, continut FROM importuri WHERE id=?", (q.get("id"),)).fetchone())
            except Exception:
                r = None
            if not r:
                return self._trimite(404, {"eroare": "Nu exista."})
            sigur = re.sub(r"[^A-Za-z0-9 ._-]", "_", r["fisier"])
            return self._trimite(200, r["continut"], "application/octet-stream",
                                 [("Content-Disposition", f'attachment; filename="{sigur}"')])
        if u.path.startswith("/api/"):
            return self._raspunde(lambda con: api_get(con, u.path[5:], q))
        fisiere = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                   "/style.css": ("style.css", "text/css")}
        if u.path in fisiere:
            nume, tip = fisiere[u.path]
            with open(os.path.join(STATIC, nume), "rb") as f:
                return self._trimite(200, f.read(), tip + "; charset=utf-8")
        self._trimite(404, {"eroare": "Nu exista."})

    def do_POST(self):
        # antetul X-App impiedica alte site-uri deschise in browser sa trimita comenzi
        if not self._gazda_ok() or self.headers.get("X-App") != "deszapezire":
            return self._trimite(403, {"eroare": "Acces refuzat."})
        lungime = int(self.headers.get("Content-Length") or 0)
        if not 0 <= lungime <= 20 * 1024 * 1024:
            return self._trimite(413, {"eroare": "Fisierul este prea mare."})
        corp = self.rfile.read(lungime)
        u = urlparse(self.path)
        if u.path == "/api/import/analizeaza":
            q = parse_qs(u.query)
            nume = os.path.basename(q.get("nume", ["fisier.xlsx"])[0])
            if q.get("ai") == ["1"]:
                return self._citeste_cu_ai(nume, corp)
            return self._raspunde(lambda con: analizeaza_fisier(con, nume, corp))
        self._raspunde(lambda con: api_post(con, u.path[5:], json.loads(corp or b"{}")))


def main():
    db.init()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    adresa = f"http://127.0.0.1:{PORT}"
    print(f"Aplicatia ruleaza la {adresa}  (Ctrl+C pentru oprire)")
    if "--deschide" in sys.argv:
        webbrowser.open(adresa)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
