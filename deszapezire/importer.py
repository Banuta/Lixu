"""Recunoasterea si importul fisierelor Excel."""
import datetime as dt
import json
import re

import db
import xlsx


def _text(row, col):
    return db.curat(row.get(col, "")) if col else ""


def _brut(row, col):
    """Textul exact din celula (cu spatiile duble), pentru numele soferilor."""
    return row.get(col, "") if col else ""


def _numar(s):
    """'20044.0' -> '20044'."""
    s = db.curat(s)
    return s[:-2] if re.fullmatch(r"\d+\.0", s) else s


def _norm(s):
    return db.fara_diacritice(db.curat(s)).lower()


def _data(zi, luna, an):
    try:
        return dt.date(int(an), int(luna), int(zi))
    except ValueError:
        return None


def date_din_text(text, an_implicit):
    """Datele dintr-un nume de foaie: '30.11.01.12.2026', '01-02.12.2026', '02.12.2026 sch 3'."""
    m = re.search(r"(?<!\d)(\d{1,2})\s*-\s*(\d{1,2})[./](\d{1,2})[./](\d{4})", text)
    if m:
        a, b = _data(m[1], m[3], m[4]), _data(m[2], m[3], m[4])
        return [d for d in (a, b) if d]
    gasite = re.findall(r"(?<!\d)(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?", text)
    ani = [g[2] for g in gasite if g[2]]
    an = ani[-1] if ani else an_implicit
    return [d for d in (_data(z, l, a or an) for z, l, a in gasite) if d]


def interval_normalizat(s):
    m = re.search(r"(\d{1,2}):?(\d{2})?\s*-\s*(\d{1,2}):?(\d{2})?", s or "")
    if not m:
        return ""
    return f"{int(m[1]):02d}:{m[2] or '00'}-{int(m[3]):02d}:{m[4] or '00'}"


def tura_din_interval(interval):
    return "I" if interval.startswith("07") else "III"


def _antet(rows):
    """Cauta randul de antet al unui registru (are numar de inmatriculare si sofer)."""
    for r in sorted(rows)[:30]:
        cols = {c: _norm(v) for c, v in rows[r].items()}
        nr = next((c for c, v in cols.items() if "inmatriculare" in v), None)
        sofer = next((c for c, v in cols.items() if "sofer" in v), None)
        if nr and sofer:
            def gaseste(f):
                return next((c for c, v in cols.items() if f(v)), None)
            return r, {
                "nr": nr, "sofer": sofer,
                "tip": gaseste(lambda v: v.startswith("tip")),
                "marca": gaseste(lambda v: v.startswith("marca")),
                "cod": gaseste(lambda v: v == "id"),
                "coloana": gaseste(lambda v: v == "coloana"),
                "foaie": gaseste(lambda v: "foaie" in v),
                "obs": gaseste(lambda v: v.startswith("observ")),
                "ora": gaseste(lambda v: v in ("ora", "data")),
            }
    return None


def _foaie_registru(sheet, coloana_fisier, an):
    antet = _antet(sheet["rows"])
    if not antet:
        return None
    start, c = antet
    randuri = []
    for r in sorted(sheet["rows"]):
        row = sheet["rows"][r]
        if r <= start or not _text(row, c["nr"]):
            continue
        randuri.append({
            "nr": db.nr_afisat(_text(row, c["nr"])), "tip": _text(row, c["tip"]),
            "marca": _text(row, c["marca"]), "cod": _numar(_text(row, c["cod"])),
            "coloana": _numar(_text(row, c["coloana"])), "sofer": _brut(row, c["sofer"]),
            "foaie": _numar(_text(row, c["foaie"])), "obs": db.observatie(_text(row, c["obs"])),
            "ora": _text(row, c["ora"]),
        })
    note = []
    datele = date_din_text(sheet["name"], an)
    antet_text = " ".join(v for r in sorted(sheet["rows"]) if r < start for v in sheet["rows"][r].values())
    if not datele:
        datele = date_din_text(antet_text, an)
    ore = {interval_normalizat(x["ora"]) for x in randuri} - {""}
    interval = ore.pop() if len(ore) == 1 else ""
    if len(ore) > 0 and not interval:
        note.append("Foaia are mai multe intervale orare; verificati tura.")
    schimb = re.search(r"sch\w*\.?\s*(\d)", sheet["name"], re.I) or re.search(r"schimbul\s*(\d)", antet_text, re.I)
    if not interval and schimb:
        interval = "07:00-19:00" if schimb[1] == "1" else "19:00-07:00"
    if not interval and re.search(r"\bnoapte\b", sheet["name"], re.I):
        interval = "19:00-07:00"
    if not interval and re.search(r"\bzi\b", sheet["name"], re.I):
        interval = "07:00-19:00"
    if not interval:
        interval = "07:00-19:00"
        note.append("Nu am gasit intervalul orar; am pus 07:00-19:00.")
    data = datele[0] if datele else None
    if data and interval.startswith("00") and len(datele) < 2:
        data -= dt.timedelta(days=1)
    m = re.search(r"data\s*:\s*([\d./-]+)", antet_text, re.I)
    if m and data:
        din_antet = date_din_text(m[1], an)
        if din_antet and din_antet[0] != data:
            note.append(f"In antet scrie data {din_antet[0]:%d.%m.%Y}, in numele foii {data:%d.%m.%Y}. "
                        "Am folosit numele foii.")
    if not data:
        note.append("Nu am gasit data; completati-o.")
    coloane = {x["coloana"] for x in randuri} - {""}
    coloana = coloane.pop() if len(coloane) == 1 else coloana_fisier
    for x in randuri:
        x["coloana"] = x["coloana"] or coloana
    return {"nume": sheet["name"], "data": data.isoformat() if data else "",
            "tura": tura_din_interval(interval), "interval": interval,
            "coloana": coloana, "randuri": randuri, "note": note}


def _centralizator(sheets):
    for s in sheets:
        if s["name"].lower() != "sinteza":
            continue
        rows = s["rows"]
        if not any("sinteza pe utilaje" in _norm(v) for r in rows if r < 8 for v in rows[r].values()):
            continue
        lista = []
        for r in sorted(rows):
            row = rows[r]
            nr = _text(row, 5)
            if r < 10 or not nr or not re.search(r"\d", nr) or not _text(row, 2):
                continue
            v = [_numar(_text(row, i)) for i in range(1, 16)]
            lista.append(dict(zip(
                ["ordine", "tip", "marca", "cod", "nr", "latime_plug", "latime_lucru", "solid", "lichid",
                 "front", "transport", "alocare", "urg0", "urg1", "urg2"], v)))
        coloane = {}
        for alt in sheets:
            a = _antet(alt["rows"])
            if alt["name"].lower() == "sinteza" or alt["hidden"] or not a or not a[1]["coloana"]:
                continue
            for r in sorted(alt["rows"]):
                if r > a[0]:
                    nr, col = _text(alt["rows"][r], a[1]["nr"]), _numar(_text(alt["rows"][r], a[1]["coloana"]))
                    if nr and col:
                        coloane[db.cheie_nr(nr)] = col
        for u in lista:
            u["coloana"] = coloane.get(db.cheie_nr(u["nr"]), "")
            u["solid"] = _rotunjit(u["solid"])
        return lista
    return None


def _centralizator_nou(sheets):
    """Formatul '7. Centralizatorul utilajelor': antet pe 3 randuri, coloane STATUS si ALOCARE U-0/U-1/U-2."""
    for s in sheets:
        rows = s["rows"]
        sus = sorted(r for r in rows if r <= 15)
        antet = next((r for r in sus if any("inmatriculare" in _norm(v) for v in rows[r].values())), None)
        if not antet:
            continue
        coloane = {}
        observatii = []
        for r in range(antet, antet + 3):
            for c, v in sorted(rows.get(r, {}).items()):
                t = _norm(v)
                for camp, f in (("nr", lambda t: "inmatriculare" in t), ("tip", lambda t: t.startswith("tip")),
                                ("marca", lambda t: t.startswith("marca")), ("cod", lambda t: t == "id"),
                                ("latime_plug", lambda t: "latime efectiva" in t), ("latime_lucru", lambda t: "latime de lucru" in t),
                                ("solid", lambda t: t.startswith("solid")), ("lichid", lambda t: t.startswith("lichid")),
                                ("front", lambda t: t.startswith("front")), ("transport", lambda t: t.startswith("transport")),
                                ("stare", lambda t: t.startswith("status")), ("urg0", lambda t: t in ("u-0", "urgenta 0")),
                                ("urg1", lambda t: t in ("u-1", "urgenta 1")), ("urg2", lambda t: t in ("u-2", "urgenta 2"))):
                    if f(t):
                        coloane.setdefault(camp, c)
                if t.startswith("observ"):
                    observatii.append(c)
        if "stare" not in coloane or "nr" not in coloane:
            continue
        observatii.sort()
        if observatii:
            coloane["alocare"] = observatii[0]
        if len(observatii) > 1:
            coloane["observatii"] = observatii[-1]
        lista = []
        for r in sorted(rows):
            row = rows[r]
            nr = _text(row, coloane["nr"])
            if r <= antet + 2 or not nr or not re.search(r"\d", nr) or not _text(row, coloane.get("tip")):
                continue
            u = {camp: _numar(_text(row, c)) for camp, c in coloane.items()}
            u["ordine"] = _numar(_text(row, 1)) if re.fullmatch(r"\d+(\.0)?", _text(row, 1)) else str(len(lista) + 1)
            u["solid"] = _rotunjit(u.get("solid", ""))
            for k in ("urg0", "urg1", "urg2", "cod", "latime_plug", "latime_lucru", "lichid", "transport", "front"):
                if u.get(k) == "-":
                    u[k] = ""
            u["coloana"] = ""
            lista.append(u)
        if lista:
            return lista
    return None


def _rotunjit(s):
    try:
        return f"{round(float(s), 3):g}"
    except ValueError:
        return s


def _istoric(sheets, an):
    """Registre vechi in formatul foii 'nov': data si intervalul sunt pe fiecare rand."""
    ture = {}
    for s in sheets:
        antet = None if s["hidden"] or s["name"].lower() == "sinteza" else _antet(s["rows"])
        if not antet or not antet[1]["coloana"] or not antet[1]["ora"]:
            continue
        start, c = antet
        for r in sorted(s["rows"]):
            row = s["rows"][r]
            text = _text(row, c["ora"])
            if r <= start or not _text(row, c["nr"]) or not text:
                continue
            d = date_din_text(text.split(" ")[0], an)
            interval = interval_normalizat(text.split(" ", 1)[-1])
            tura = tura_din_interval(interval)
            if not d or interval not in db.INTERVALE[tura]:
                continue
            data = d[0] - dt.timedelta(days=1) if interval.startswith("00") else d[0]
            ture.setdefault((data.isoformat(), tura, interval), []).append({
                "nr": db.nr_afisat(_text(row, c["nr"])), "tip": _text(row, c["tip"]),
                "marca": _text(row, c["marca"]), "cod": _numar(_text(row, c["cod"])),
                "coloana": _numar(_text(row, c["coloana"])), "sofer": _text(row, c["sofer"]),
                "foaie": _numar(_text(row, c["foaie"])), "obs": db.observatie(_text(row, c["obs"]))})
    return [{"nume": db.eticheta_tura(k[0], k[1]) + f" {k[0][:4]}", "data": k[0], "tura": k[1],
             "interval": k[2], "coloana": "", "randuri": v, "note": []} for k, v in sorted(ture.items())]


def _registru_curent(sheets, an):
    """Fisierul principal: Prezenta + Registru miscare + TICHETE CANTAR + Ore MP."""
    by = {s["name"].lower(): s for s in sheets}
    if "prezenta" not in by:
        return None
    personal = []
    rows = by["prezenta"]["rows"]
    for r in sorted(rows):
        nume = _brut(rows[r], 1)
        if r > 1 and db.cheie_nume(nume):
            personal.append({"nume": nume, "program": _text(rows[r], 2), "functie": _text(rows[r], 3),
                             "coloana": _numar(_text(rows[r], 4))})
    ture = {}
    if "registru miscare" in by:
        rows = by["registru miscare"]["rows"]
        a = _antet(rows)
        if a:
            start, c = a
            col_tura = next((k for k, v in rows[start].items() if _norm(v) == "tura"), None)
            for r in sorted(rows):
                row = rows[r]
                if r <= start or not _text(row, c["nr"]):
                    continue
                m = re.match(r"(\d{1,2})\.(\d{1,2})\s+(I{1,3})$", _text(row, col_tura))
                text_data = _text(row, c["ora"])
                if m:
                    luna = int(m[2])
                    data = _data(m[1], luna, an if luna >= 7 else int(an) + 1)
                    tura = "I" if m[3] == "I" else "III"
                    interval = "07:00-19:00" if tura == "I" else "19:00-07:00"
                else:
                    d = date_din_text(text_data.split(" ")[0], an)
                    interval = interval_normalizat(text_data[10:]) or "07:00-19:00"
                    tura = tura_din_interval(interval)
                    data = d[0] if d else None
                    if data and interval.startswith("00"):
                        data -= dt.timedelta(days=1)
                if not data:
                    continue
                key = (data.isoformat(), tura, interval)
                ture.setdefault(key, []).append({
                    "nr": db.nr_afisat(_text(row, c["nr"])), "tip": _text(row, c["tip"]),
                    "marca": _text(row, c["marca"]), "cod": _numar(_text(row, c["cod"])),
                    "coloana": _numar(_text(row, c["coloana"])), "sofer": _brut(row, c["sofer"]),
                    "foaie": _numar(_text(row, c["foaie"])), "obs": db.observatie(_text(row, c["obs"]))})
    fise = {"tichete": [], "ore_mp": []}
    for foaie, cheie in (("tichete cantar", "tichete"), ("ore mp", "ore_mp")):
        if foaie not in by:
            continue
        rows = by[foaie]["rows"]
        for r in sorted(rows):
            row = rows[r]
            data_txt, nr = _text(row, 1), _text(row, 5)
            d = date_din_text(data_txt.split(" ")[0], an) if data_txt else []
            if not d or not nr:
                continue
            baza = {"data": d[0].isoformat(), "interval": interval_normalizat(data_txt[10:]) or "07:00-19:00",
                    "nr": db.nr_afisat(nr), "tip": _text(row, 2), "marca": _text(row, 3),
                    "cod": _numar(_text(row, 4))}
            if baza["interval"].startswith("00"):
                baza["data"] = (d[0] - dt.timedelta(days=1)).isoformat()
            try:
                val = float(_text(row, 6) or 0)
            except ValueError:
                continue
            if cheie == "tichete":
                baza["kg"] = val
            else:
                baza["minute"] = round(val * 24 * 60)
                baza["index_pornire"] = _numar(_text(row, 7))
                baza["index_oprire"] = _numar(_text(row, 8))
            fise[cheie].append(baza)
    registru = [{"nume": db.eticheta_tura(k[0], k[1]), "data": k[0], "tura": k[1], "interval": k[2],
                 "coloana": "", "randuri": v, "note": []} for k, v in sorted(ture.items())]
    return {"personal": personal, "foi": registru, **fise}


def analizeaza(data, nume_fisier, an):
    sheets = xlsx.read_workbook(data)
    curent = _registru_curent(sheets, an)
    if curent:
        return {"tip": "principal", **curent}
    centr = _centralizator(sheets)
    if centr:
        return {"tip": "centralizator", "utilaje": centr, "istoric": _istoric(sheets, an)}
    centr = _centralizator_nou(sheets)
    if centr:
        return {"tip": "centralizator", "utilaje": centr, "istoric": []}
    m = re.search(r"col\w*?\W*(\d)", nume_fisier, re.I) or re.match(r"\s*(\d)\D", nume_fisier)
    coloana = m[1] if m else ""
    vizibile = [s for s in sheets if not s["hidden"]]
    if vizibile and all(s["name"].upper().startswith("TURA") for s in vizibile):
        lista = []
        for s in vizibile:
            rows = s["rows"]
            col_nume, col_col, start = 1, None, 0
            for r in sorted(rows)[:5]:
                cols = {c: _norm(v) for c, v in rows[r].items()}
                if any(v.startswith("nume") for v in cols.values()):
                    col_nume = next(c for c, v in cols.items() if v.startswith("nume"))
                    col_col = next((c for c, v in cols.items() if v.startswith("coloana")), None)
                    start = r
                    break
            for r in sorted(rows):
                v = rows[r].get(col_nume, "")
                if r > start and db.cheie_nume(v):
                    lista.append({"nume": v, "echipa": s["name"], "coloana": _numar(_text(rows[r], col_col))})
        are_coloana = any(p["coloana"] for p in lista)
        return {"tip": "personal", "coloana": coloana or ("" if are_coloana else "3"), "personal": lista}
    foi = [f for f in (_foaie_registru(s, coloana, an) for s in sheets if not s["hidden"]) if f and f["randuri"]]
    if foi:
        return {"tip": "registru", "foi": foi}
    raise ValueError("Nu recunosc formatul acestui fisier.")


# ---------------------------------------------------------------- salvare

def _angajat_pentru(con, nume, coloana, raport, adauga=True):
    if not db.cheie_nume(nume):
        return None
    a = db.gaseste_angajat(con, nume)
    if a:
        return a["id"]
    if not adauga:
        return None
    raport["angajati_noi"].append(db.nume_normal(nume))
    return db.adauga_angajat(con, nume, coloana=coloana, de_verificat=1)


def _cunoscuti(con, analiza):
    """cheie -> nume, din Personal (si din Prezenta aflata in acelasi fisier)."""
    cunoscuti = {r["cheie"]: r["nume"] for r in con.execute("SELECT cheie,nume FROM angajati")}
    if analiza["tip"] == "principal":
        for p in analiza["personal"]:
            cunoscuti.setdefault(db.cheie_nume(p["nume"]), db.nume_normal(p["nume"]))
    return cunoscuti


def _aparitii(con, analiza):
    """(nume asa cum e scris, unde apare) pentru toti soferii din fisier."""
    if analiza["tip"] == "personal":
        return [(p["nume"], p["echipa"]) for p in analiza["personal"]]
    sezon = db.setare(con, "sezon_start")
    return [(r["sofer"], f"{db.eticheta_tura(f['data'] or sezon, f['tura'])} pe {r['nr']}")
            for f in analiza.get("foi", []) if not f["data"] or f["data"] >= sezon
            for r in f["randuri"]]


def soferi_noi(con, analiza):
    """Soferii din fisier care nu exista in Personal."""
    cunoscuti = _cunoscuti(con, analiza)
    noi = {}
    for nume, unde in _aparitii(con, analiza):
        k = db.cheie_nume(nume)
        if not k or k in cunoscuti or db.gaseste_angajat(con, nume):
            continue
        n = noi.setdefault(k, {"cheie": k, "nume": db.nume_normal(nume), "unde": [],
                               "alta_ordine": next((v for c, v in cunoscuti.items() if db.alta_ordine(c, k)), ""),
                               "sugestii": [cunoscuti[c] for c in db.nume_apropiate(k, cunoscuti)]})
        n["unde"].append(unde)
    return sorted(noi.values(), key=lambda n: n["cheie"])


def nume_scrise_diferit(con, analiza):
    """Nume cu semne, spatii duble sau scrise altfel decat in Personal (litere mari/diacritice nu conteaza)."""
    cunoscuti = _cunoscuti(con, analiza)
    aparitii = _aparitii(con, analiza)
    if analiza["tip"] == "principal":
        aparitii = [(p["nume"], "Prezenta") for p in analiza["personal"]] + aparitii
    gasite = {}
    for brut, unde in aparitii:
        k = db.cheie_nume(brut)
        if not k:
            continue
        a = db.gaseste_angajat(con, brut)
        trecut = a["nume"] if a else cunoscuti.get(k) or db.nume_normal(brut)
        scris = brut.strip()
        if db.fara_diacritice(scris).upper() == db.fara_diacritice(trecut).upper():
            continue
        gasite.setdefault(scris, {"fisier": scris, "trecut": trecut, "unde": unde})
    return sorted(gasite.values(), key=lambda g: g["trecut"])


def _aplica_potriviri(con, potriviri):
    """Nume din fisier pe care utilizatorul le-a declarat aceeasi persoana cu una existenta."""
    for cheie, nume in (potriviri or {}).items():
        k = db.cheie_nume(cheie)
        if not k or not nume or db.gaseste_angajat(con, k):
            continue
        a = db.gaseste_angajat(con, nume)
        if not a:
            raise ValueError(f"{nume} nu exista in Personal.")
        con.execute("INSERT OR REPLACE INTO alias VALUES(?,?)", (k, a["id"]))


def _corecteaza(randuri, corecturi):
    """Aplica modificarile facute in previzualizare, inainte de salvare."""
    if len(randuri) != len(corecturi):
        raise ValueError("Previzualizarea nu mai corespunde fisierului. Incarcati-l din nou.")
    rezultat = []
    for r, c in zip(randuri, corecturi):
        if c.get("sterge"):
            continue
        nr = db.nr_afisat(c.get("nr"))
        if not nr:
            raise ValueError("Un rand are numarul de inmatriculare gol. Completati-l sau excludeti randul.")
        nou = dict(r, nr=nr, sofer=db.curat(c.get("sofer")), foaie=db.curat(c.get("foaie")),
                   obs=db.observatie(c.get("obs")))
        if db.cheie_nr(nr) != db.cheie_nr(r["nr"]):
            nou.update(tip="", marca="", cod="")
        rezultat.append(nou)
    return rezultat


def _salveaza_foaie(con, foaie, sursa, raport, import_id, istoric=False):
    data, tura, interval = foaie["data"], foaie["tura"], foaie["interval"]
    dt.date.fromisoformat(data)
    if interval not in db.INTERVALE.get(tura, []):
        raise ValueError(f"Intervalul {interval} nu apartine turei {tura} (foaia {foaie['nume']}).")
    randuri = foaie["randuri"]
    # reimport: randurile vechi ale aceleiasi ture si coloane trec in arhiva, ca sa nu se dubleze
    for col in {r["coloana"] for r in randuri}:
        raport["inlocuite"] += db.arhiveaza_registru(
            con, "data=? AND tura=? AND interval=? AND coloana=?", (data, tura, interval, col),
            "inlocuit la reimport", import_id)
    for r in randuri:
        u = db.utilaj(con, r["nr"])
        if u and r["coloana"] and not u["coloana"] and not istoric:
            con.execute("UPDATE utilaje SET coloana=? WHERE cheie=?", (r["coloana"], u["cheie"]))
        angajat = _angajat_pentru(con, r["sofer"], r["coloana"], raport, adauga=not istoric)
        con.execute(
            f"INSERT INTO registru({db.COLOANE_REGISTRU}) VALUES({','.join('?' * 15)})",
            (data, tura, interval, r["coloana"], db.cheie_nr(r["nr"]), u["nr"] if u else r["nr"],
             u["tip"] if u else r["tip"], u["marca"] if u else r["marca"], u["cod"] if u else r["cod"],
             angajat, r["foaie"], r["obs"], sursa,
             "" if angajat else db.nume_normal(r["sofer"]), import_id))
        raport["randuri"] += 1


def salveaza(con, analiza, nume_fisier, optiuni, import_id):
    raport = {"randuri": 0, "inlocuite": 0, "angajati_noi": [], "mesaje": []}
    diferite = nume_scrise_diferit(con, analiza) if analiza["tip"] != "centralizator" else []
    if diferite:
        raport["mesaje"].append("Nume scrise diferit, trecute normal: " + "; ".join(
            f"'{d['fisier']}' -> {d['trecut']}" for d in diferite) + ".")
    tip = analiza["tip"]
    if tip == "centralizator":
        for u in analiza["utilaje"]:
            rec = dict(u, cheie=db.cheie_nr(u["nr"]), nr=db.nr_afisat(u["nr"]))
            rec["ordine"] = int(float(u["ordine"] or 0))
            rec["sursa"] = ""  # din Centralizator, nu adăugat din Parc auto
            cols = list(rec)
            upd = ",".join(f"{c}=excluded.{c}" for c in cols if c not in ("cheie", "coloana"))
            con.execute(
                f"INSERT INTO utilaje({','.join(cols)}) VALUES({','.join('?' * len(cols))}) "
                f"ON CONFLICT(cheie) DO UPDATE SET {upd}, "
                "coloana=CASE WHEN excluded.coloana<>'' THEN excluded.coloana ELSE coloana END",
                [rec[c] for c in cols])
        raport["mesaje"].append(f"Centralizator: {len(analiza['utilaje'])} utilaje.")
        if optiuni.get("istoric", True) and analiza.get("istoric"):
            sezon = db.setare(con, "sezon_start")
            for foaie in analiza["istoric"]:
                _salveaza_foaie(con, foaie, nume_fisier, raport, import_id, istoric=foaie["data"] < sezon)
            raport["mesaje"].append(f"Registru vechi: {raport['randuri']} randuri din {len(analiza['istoric'])} ture.")
    elif tip == "personal":
        coloana = db.curat(optiuni.get("coloana") or analiza["coloana"])
        noi = actualizati = 0
        _aplica_potriviri(con, optiuni.get("potriviri"))
        dubluri = []
        vazute = set()
        for p in analiza["personal"]:
            col = db.curat(optiuni.get("coloana")) or p.get("coloana") or coloana
            k = db.cheie_nume(p["nume"])
            if k in vazute:
                dubluri.append(f"{db.nume_normal(p['nume'])} ({p['echipa']})")
                continue
            vazute.add(k)
            a = db.gaseste_angajat(con, p["nume"])
            if a:
                con.execute("UPDATE angajati SET coloana=?, echipa=?, de_verificat=0 WHERE id=?", (col, p["echipa"], a["id"]))
                actualizati += 1
            else:
                db.adauga_angajat(con, p["nume"], coloana=col, echipa=p["echipa"])
                noi += 1
        raport["mesaje"].append(f"Personal: {noi} adaugati, {actualizati} actualizati (coloana si echipa din fisier).")
        if dubluri:
            raport["mesaje"].append("Nume care apar de doua ori in lista (pastrate o singura data): " + ", ".join(dubluri) + ".")
    else:
        if tip == "principal":
            noi, dubluri = 0, []
            vazute = set()
            for p in analiza["personal"]:
                k = db.cheie_nume(p["nume"])
                if k in vazute:
                    dubluri.append(db.nume_normal(p["nume"]))
                    continue
                vazute.add(k)
                a = db.gaseste_angajat(con, p["nume"])
                if a:
                    con.execute("UPDATE angajati SET program=?, functie=?, coloana=?, de_verificat=0 WHERE id=?",
                                (p["program"], p["functie"], p["coloana"], a["id"]))
                else:
                    db.adauga_angajat(con, p["nume"], p["program"], p["functie"], p["coloana"])
                    noi += 1
            raport["mesaje"].append(f"Personal: {noi} adaugati din {len(vazute)}.")
            if dubluri:
                raport["mesaje"].append(
                    "Nume care apar de doua ori in Prezenta (pastrate o singura data; daca sunt persoane "
                    "diferite, adaugati-o pe a doua din Personal): " + ", ".join(dubluri))
        _aplica_potriviri(con, optiuni.get("potriviri"))
        alese = optiuni.get("foi")
        for i, foaie in enumerate(analiza["foi"]):
            o = alese[i] if alese and i < len(alese) else {}
            if o.get("ignora"):
                continue
            f = dict(foaie)
            for k in ("data", "tura", "interval"):
                f[k] = o.get(k) or f[k]
            if o.get("coloana"):
                f["coloana"] = o["coloana"]
                f["randuri"] = [dict(r, coloana=o["coloana"]) for r in f["randuri"]]
            if o.get("randuri"):
                f["randuri"] = _corecteaza(f["randuri"], o["randuri"])
            if not f["data"]:
                raise ValueError(f"Completati data pentru foaia {f['nume']}.")
            _salveaza_foaie(con, f, nume_fisier, raport, import_id,
                            istoric=f["data"] < db.setare(con, "sezon_start"))
        for cheie, camp in (("tichete", ["kg"]), ("ore_mp", ["minute", "index_pornire", "index_oprire"])):
            adaugate = 0
            ramase = {}
            for f in analiza.get(cheie, []):
                u = db.utilaj(con, f["nr"])
                rec = {k: f[k] for k in ["data", "interval", "nr", "tip", "marca", "cod"] + camp}
                if u:
                    rec.update(nr=u["nr"], tip=u["tip"], marca=u["marca"], cod=u["cod"])
                rec["cheie_utilaj"] = db.cheie_nr(f["nr"])
                semn = tuple(rec[k] for k in ["data", "interval", "cheie_utilaj"] + camp)
                if semn not in ramase:
                    cond = " AND ".join(f"{k}=?" for k in ["data", "interval", "cheie_utilaj"] + camp)
                    ramase[semn] = con.execute(f"SELECT COUNT(*) FROM {cheie} WHERE {cond}", semn).fetchone()[0]
                if ramase[semn] > 0:       # exista deja (reimport)
                    ramase[semn] -= 1
                    continue
                con.execute(f"INSERT INTO {cheie}({','.join(rec)}) VALUES({','.join('?' * len(rec))})",
                            list(rec.values()))
                adaugate += 1
            if analiza.get(cheie):
                raport["mesaje"].append(f"{'Tichete cantar' if cheie == 'tichete' else 'Ore MP'}: {adaugate} fise noi.")
        raport["mesaje"].append(f"Registru: {raport['randuri']} randuri importate, {raport['inlocuite']} inlocuite.")
    return raport


# ---------------------------------------------------------------- fisiere citite de AI

CAMPURI_HARTA = ("nr", "sofer", "foaie", "obs", "coloana", "tip", "marca", "cod", "data_ora", "nume",
                 "stare", "alocare", "latime_plug", "latime_lucru", "solid", "lichid", "transport",
                 "urg0", "urg1", "urg2")


def _fara_cnp(v):
    """CNP-urile (12-13 cifre) nu se trimit niciodata AI-ului."""
    return "[CNP ascuns]" if re.fullmatch(r"\d{12,13}(\.0)?", v.strip()) else v


def foi_ca_text(sheets, primele=None, ultimele=5, maxim=150000):
    """Continutul fisierului ca text simplu (r<rand>: c<coloana>=valoare), pentru AI."""
    parti = []
    for s in sheets:
        randuri = sorted(s["rows"])
        parti.append(f"=== FOAIA '{s['name']}'{' (ascunsa)' if s['hidden'] else ''}: {len(randuri)} randuri cu date")
        alese = randuri if primele is None or len(randuri) <= primele + ultimele else \
            randuri[:primele] + [None] + randuri[-ultimele:]
        for r in alese:
            if r is None:
                parti.append("   … (randuri omise) …")
                continue
            parti.append(f"r{r}: " + " | ".join(f"c{c}={_fara_cnp(v)}" for c, v in sorted(s["rows"][r].items())))
    text = "\n".join(parti)
    return text if len(text) <= maxim else text[:maxim] + "\n… (restul fisierului a fost taiat)"


def _data_celula(text, an):
    """Data dintr-o celula: text (04/12/2026 07:00-19:00) sau numar de zi Excel (46360.29)."""
    if re.fullmatch(r"\d{5}(\.\d+)?", text):
        zile = float(text)
        d = dt.date(1899, 12, 30) + dt.timedelta(days=int(zile))
        return d, ""
    d = date_din_text(text.split(" ")[0], an) or date_din_text(text, an)
    return (d[0] if d else None), interval_normalizat(text)


def din_harta(sheets, harta, an):
    """Construieste analiza importului din harta coloanelor intoarsa de AI (fara a modifica fisierul)."""
    dupa_nume = {s["name"]: s for s in sheets}
    tip = harta.get("tip")
    foi, personal, utilaje = [], [], []
    for h in harta.get("foi", []):
        s = dupa_nume.get(h.get("nume_foaie"))
        if not s or not h.get("foloseste"):
            continue
        col = {k: v for k, v in (h.get("col") or {}).items() if k in CAMPURI_HARTA and isinstance(v, int) and v > 0}
        start = int(h.get("rand_antet") or 0)
        rows = s["rows"]
        val = lambda row, camp: _text(row, col.get(camp))
        if tip == "registru" and "nr" in col:
            ture = {}
            note = [f"Citit de AI: {db.curat(h.get('nota'))}"] if db.curat(h.get("nota")) else []
            for r in sorted(rows):
                row = rows[r]
                nr = val(row, "nr")
                if r <= start or not nr or not re.search(r"\d", nr):
                    continue
                data, interval = None, h.get("interval") or ""
                if h.get("data"):
                    try:
                        data = dt.date.fromisoformat(h["data"])
                    except ValueError:
                        data = None
                if "data_ora" in col:
                    d, iv = _data_celula(val(row, "data_ora"), an)
                    if iv:
                        interval = iv
                    if d:
                        data = d - dt.timedelta(days=1) if interval.startswith("00") else d
                interval = interval if interval in ("07:00-19:00", "19:00-07:00", "00:00-07:00") else "07:00-19:00"
                cheie = (data.isoformat() if data else "", tura_din_interval(interval), interval)
                ture.setdefault(cheie, []).append({
                    "nr": db.nr_afisat(nr), "tip": val(row, "tip"), "marca": val(row, "marca"),
                    "cod": _numar(val(row, "cod")), "coloana": _numar(val(row, "coloana")) or db.curat(h.get("coloana_implicita")),
                    "sofer": _brut(row, col.get("sofer")), "foaie": _numar(val(row, "foaie")),
                    "obs": db.observatie(val(row, "obs")), "ora": ""})
            for (data, tura, interval), randuri in sorted(ture.items()):
                coloane = {x["coloana"] for x in randuri} - {""}
                foi.append({"nume": s["name"] if len(ture) == 1 else f"{s['name']} · {data[8:10]}.{data[5:7]} {tura}",
                            "data": data, "tura": tura, "interval": interval,
                            "coloana": coloane.pop() if len(coloane) == 1 else "", "randuri": randuri,
                            "note": note + ([] if data else ["Nu am gasit data; completati-o."])})
        elif tip == "personal" and ("nume" in col or "sofer" in col):
            c_nume = col.get("nume") or col.get("sofer")
            for r in sorted(rows):
                nume = rows[r].get(c_nume, "")
                if r > start and db.cheie_nume(nume) and not re.search(r"\d{6,}", nume):
                    personal.append({"nume": nume, "echipa": db.curat(h.get("echipa")) or s["name"],
                                     "coloana": _numar(val(rows[r], "coloana")) or db.curat(h.get("coloana_implicita"))})
        elif tip == "centralizator" and "nr" in col:
            for r in sorted(rows):
                row = rows[r]
                nr = val(row, "nr")
                if r <= start or not nr or not re.search(r"\d", nr):
                    continue
                u = {k: _numar(val(row, k)) for k in ("tip", "marca", "cod", "latime_plug", "latime_lucru", "solid",
                                                       "lichid", "transport", "alocare", "stare", "urg0", "urg1", "urg2")}
                u = {k: ("" if v == "-" else v) for k, v in u.items()}
                u.update(nr=nr, solid=_rotunjit(u["solid"]), coloana=_numar(val(row, "coloana")),
                         ordine=str(len(utilaje) + 1))
                utilaje.append(u)
    if tip == "registru" and foi:
        return {"tip": "registru", "foi": foi, "ai": harta.get("explicatie", "")}
    if tip == "personal" and personal:
        return {"tip": "personal", "coloana": "", "personal": personal, "ai": harta.get("explicatie", "")}
    if tip == "centralizator" and utilaje:
        return {"tip": "centralizator", "utilaje": utilaje, "istoric": [], "ai": harta.get("explicatie", "")}
    raise ValueError("Nici AI-ul nu a gasit date de importat in acest fisier. " + (harta.get("explicatie") or ""))


# ---------------------------------------------------------------- formate invatate de la AI
# Dupa ce AI-ul a citit un fisier nou si importul a fost confirmat, programul tine minte unde sunt
# datele (harta coloanelor + capul de tabel al fiecarei foi). Un fisier cu acelasi format se citeste
# apoi direct de program, fara AI si fara cost.

INTERVALE_VALIDE = ("07:00-19:00", "19:00-07:00", "00:00-07:00")


def _semnatura(rows, r):
    """Capul de tabel al unei foi, normalizat (coloana:text). Gol daca are prea putine celule."""
    celule = [(c, _norm(v)) for c, v in sorted(rows.get(r, {}).items()) if _norm(v)]
    return "|".join(f"{c}:{v}" for c, v in celule) if len(celule) >= 3 else ""


def sablon_din_harta(sheets, harta):
    """(amprenta, sablon) pentru o harta data de AI, sau None daca formatul nu se poate recunoaste sigur."""
    if harta.get("tip") not in ("registru", "personal", "centralizator"):
        return None
    dupa_nume = {s["name"]: s for s in sheets}
    sabloane = {}
    for h in harta.get("foi", []):
        s = dupa_nume.get(h.get("nume_foaie"))
        if not s:
            continue
        sem = _semnatura(s["rows"], int(h.get("rand_antet") or 0))
        if not sem:
            if h.get("foloseste"):
                return None         # o foaie folosita fara cap de tabel clar: nu invatam
            continue
        if sem in sabloane and sabloane[sem]["foloseste"]:
            continue
        sabloane[sem] = {
            "semnatura": sem, "foloseste": bool(h.get("foloseste")),
            "col": {k: v for k, v in (h.get("col") or {}).items() if isinstance(v, int) and v > 0},
            "cu_data": bool(h.get("data")), "cu_interval": bool(h.get("interval")),
            "cu_coloana": bool(h.get("coloana_implicita")),
            "echipa": db.curat(h.get("echipa")) if _norm(h.get("echipa")) != _norm(s["name"]) else ""}
    folosite = sorted(k for k, v in sabloane.items() if v["foloseste"])
    if not folosite:
        return None
    return harta["tip"] + "#" + "#".join(folosite), {"tip": harta["tip"], "sabloane": list(sabloane.values())}


def _data_din(text, an):
    d = date_din_text(text or "", an)
    if not d:
        return None
    zi = d[0]
    # sezonul trece peste Anul Nou: ianuarie-iunie fara an scris tin de anul urmator
    if zi.year == an and zi.month < 7 and not re.search(rf"{zi.month}[./]{an}|{zi.month:02d}[./]{an}", text):
        zi = zi.replace(year=an + 1)
    return zi


def _interval_din(text):
    iv = interval_normalizat(text or "")
    if iv in INTERVALE_VALIDE:
        return iv
    schimb = re.search(r"sch\w*\.?\s*(\d)", text or "", re.I)
    if schimb:
        return "07:00-19:00" if schimb[1] == "1" else "19:00-07:00"
    t = _norm(text)
    if re.search(r"(?<![a-z])noapte(a)?(?![a-z])", t):
        return "19:00-07:00"
    if re.search(r"(?<![a-z])(zi|ziua)(?![a-z])", t):
        return "07:00-19:00"
    return ""


def din_sablon(sheets, sablon, nume_fisier, an):
    """Citeste un fisier dupa un format invatat. None daca fisierul nu are exact acel format."""
    foi = []
    for s in sheets:
        if s["hidden"] or not s["rows"]:
            continue
        gasit = None
        for r in sorted(s["rows"])[:30]:
            sem = _semnatura(s["rows"], r)
            x = next((x for x in sablon["sabloane"] if x["semnatura"] == sem), None) if sem else None
            if x:
                gasit = (r, x)
                break
        if not gasit:
            if len(s["rows"]) >= 3:
                return None         # o foaie cu date pe care formatul invatat nu o cunoaste
            continue
        r, x = gasit
        if not x["foloseste"]:
            continue
        titlu = " ".join(v for rr in sorted(s["rows"]) if rr < r for v in s["rows"][rr].values())
        h = {"nume_foaie": s["name"], "foloseste": True, "rand_antet": r, "col": x["col"], "nota": "",
             "data": "", "interval": "", "coloana_implicita": "", "echipa": x["echipa"]}
        # data, tura si coloana tin de fiecare fisier: se cauta din nou, la fel ca prima data
        if x["cu_data"]:
            zi = _data_din(s["name"], an) or _data_din(titlu, an) or _data_din(nume_fisier, an)
            if not zi:
                return None
            h["data"] = zi.isoformat()
        if x["cu_interval"]:
            h["interval"] = _interval_din(s["name"]) or _interval_din(titlu) or _interval_din(nume_fisier)
            if not h["interval"]:
                return None
            if h["data"] and h["interval"].startswith("00"):
                h["data"] = (dt.date.fromisoformat(h["data"]) - dt.timedelta(days=1)).isoformat()
        if x["cu_coloana"]:
            m = re.search(r"col\w*?\W*(\d)", nume_fisier, re.I) or re.match(r"\s*(\d)\D", nume_fisier)
            if not m:
                return None
            h["coloana_implicita"] = m[1]
        foi.append(h)
    if not foi:
        return None
    try:
        return din_harta(sheets, {"tip": sablon["tip"], "explicatie": "", "foi": foi}, an)
    except ValueError:
        return None


def din_formate_invatate(con, sheets, nume_fisier, an):
    for f in con.execute("SELECT id, fisier, sablon FROM formate_invatate ORDER BY id DESC"):
        analiza = din_sablon(sheets, json.loads(f["sablon"]), nume_fisier, an)
        if analiza:
            analiza.update(sursa="format", format_id=f["id"], format_fisier=f["fisier"], ai="")
            return analiza
    return None


def invata_format(con, sheets, harta, nume_fisier):
    rezultat = sablon_din_harta(sheets, harta)
    if not rezultat:
        return False
    amprenta, sablon = rezultat
    con.execute("INSERT INTO formate_invatate(amprenta,tip,sablon,fisier,moment) VALUES(?,?,?,?,?) "
                "ON CONFLICT(amprenta) DO UPDATE SET sablon=excluded.sablon, fisier=excluded.fisier, moment=excluded.moment",
                (amprenta, sablon["tip"], json.dumps(sablon, ensure_ascii=False), nume_fisier, db.acum()))
    return True
