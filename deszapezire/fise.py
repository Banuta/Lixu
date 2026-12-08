"""Fise Tichete cantar si Ore MP: adaugare, modificare, arhivare, stergere."""
import datetime as dt
import re

import db

TABELE = ("tichete", "ore_mp")


def _minute(s):
    m = re.fullmatch(r"\s*(\d{1,2}):([0-5]\d)\s*", str(s or ""))
    if not m:
        raise ValueError("Orele se scriu ca hh:mm, de exemplu 02:30.")
    total = int(m[1]) * 60 + int(m[2])
    if total > 24 * 60:
        raise ValueError("Orele nu pot depasi 24:00.")
    return total


def lista(con, tabel, arhivat):
    randuri = [dict(r) for r in con.execute(
        f"SELECT f.*, EXISTS(SELECT 1 FROM utilaje u WHERE u.cheie=f.cheie_utilaj) AS in_centralizator "
        f"FROM {tabel} f WHERE arhivat=? ORDER BY data DESC, interval, id DESC", (arhivat,))]
    camp = "kg" if tabel == "tichete" else "minute"
    pe_utilaj = {}
    for r in randuri:
        t = pe_utilaj.setdefault(r["nr"], {"nr": r["nr"], "tip": r["tip"], "fise": 0, "total": 0})
        t["fise"] += 1
        t["total"] += r[camp]
    return {"randuri": randuri, "total": sum(r[camp] for r in randuri),
            "pe_utilaj": sorted(pe_utilaj.values(), key=lambda t: -t["total"])}


def salveaza(con, tabel, d):
    data = dt.date.fromisoformat(d.get("data", "")).isoformat()
    interval = d.get("interval")
    if interval not in [i for v in db.INTERVALE.values() for i in v]:
        raise ValueError("Alegeti intervalul.")
    nr = db.nr_afisat(d.get("nr"))
    if not nr:
        raise ValueError("Completati numarul de inmatriculare.")
    u = db.utilaj(con, nr)
    rec = {"data": data, "interval": interval, "cheie_utilaj": db.cheie_nr(nr), "nr": u["nr"] if u else nr,
           "tip": u["tip"] if u else "", "marca": u["marca"] if u else "", "cod": u["cod"] if u else "",
           "mentiune": db.curat(d.get("mentiune"))}
    if tabel == "tichete":
        try:
            rec["kg"] = float(str(d.get("kg", "")).replace(",", "."))
        except ValueError:
            raise ValueError("Cantitatea trebuie sa fie un numar (kg).")
        if not 0 < rec["kg"] < 100000:
            raise ValueError("Cantitatea trebuie sa fie intre 1 si 99999 kg.")
    else:
        rec["minute"] = _minute(d.get("ore"))
        rec["index_pornire"] = db.curat(d.get("index_pornire"))
        rec["index_oprire"] = db.curat(d.get("index_oprire"))
        try:
            a, b = float(rec["index_pornire"] or 0), float(rec["index_oprire"] or 0)
        except ValueError:
            raise ValueError("Indexul trebuie sa fie numar.")
        if rec["index_pornire"] and rec["index_oprire"] and b < a:
            raise ValueError("Indexul de oprire este mai mic decat cel de pornire.")
    if d.get("id"):
        con.execute(f"UPDATE {tabel} SET {','.join(k + '=?' for k in rec)} WHERE id=?",
                    list(rec.values()) + [int(d["id"])])
    else:
        con.execute(f"INSERT INTO {tabel}({','.join(rec)}) VALUES({','.join('?' * len(rec))})", list(rec.values()))
    return {"avertisment": "" if u else f"{nr} NU exista in centralizator."}
