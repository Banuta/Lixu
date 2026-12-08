"""Pontajul (formatul foii Prezenta), calculat din registru plus bifele manuale."""
import datetime as dt

import db
import validare


def zile(start, sfarsit):
    d, end = dt.date.fromisoformat(start), dt.date.fromisoformat(sfarsit)
    if (end - d).days > 400:
        raise ValueError("Perioada este prea lunga.")
    while d <= end:
        yield d.isoformat()
        d += dt.timedelta(days=1)


def calculeaza(con, start, sfarsit):
    marcaje = {}   # angajat -> "data|tura" -> "R" (registru) / "M" (manual)
    for r in con.execute("SELECT angajat_id,data,tura FROM pontaj_manual WHERE data BETWEEN ? AND ?",
                         (start, sfarsit)):
        marcaje.setdefault(r[0], {})[f"{r[1]}|{r[2]}"] = "M"
    for r in con.execute("SELECT angajat_id,data,tura FROM registru WHERE angajat_id IS NOT NULL "
                         "AND data BETWEEN ? AND ?", (start, sfarsit)):
        marcaje.setdefault(r[0], {})[f"{r[1]}|{r[2]}"] = "R"
    persoane = []
    for a in con.execute("SELECT * FROM angajati ORDER BY cheie"):
        m = marcaje.get(a["id"], {})
        if a["demisionat"] and not m:
            continue
        # celulele "data|tura" lipite de o alta tura lucrata (fara odihna intre ele)
        conflicte = sorted(k for k in m if any(f"{d}|{t}" in m for d, t in db.ture_vecine(*k.split("|"))))
        persoane.append({**dict(a), "marcaje": m, "conflicte": conflicte, "total": len(m)})
    return {"zile": list(zile(start, sfarsit)), "persoane": persoane}


def comuta(con, angajat_id, data, tura):
    """Pune sau scoate un X manual. Ridica ValueError cu motivul daca nu se poate."""
    dt.date.fromisoformat(data)
    if tura not in db.INTERVALE:
        raise ValueError("Tura necunoscuta.")
    a = con.execute("SELECT * FROM angajati WHERE id=?", (angajat_id,)).fetchone()
    if not a:
        raise ValueError("Persoana nu exista.")
    if con.execute("SELECT 1 FROM registru WHERE angajat_id=? AND data=? AND tura=?",
                   (angajat_id, data, tura)).fetchone():
        raise ValueError("X-ul vine din registrul de miscare. Modificati randul din Registru.")
    if con.execute("DELETE FROM pontaj_manual WHERE angajat_id=? AND data=? AND tura=?",
                   (angajat_id, data, tura)).rowcount:
        return "sters"
    if validare.demisionat_la(a, data):
        raise ValueError(f"{a['nume']} este demisionat si nu mai poate fi pontat.")
    for d2, t2 in db.ture_vecine(data, tura):
        for tabel in ("registru", "pontaj_manual"):
            if con.execute(f"SELECT 1 FROM {tabel} WHERE angajat_id=? AND data=? AND tura=?",
                           (angajat_id, d2, t2)).fetchone():
                raise ValueError(f"ALERTA: {a['nume']} are deja X pe {db.eticheta_tura(d2, t2)}. "
                                 f"Nu poate aparea si pe {db.eticheta_tura(data, tura)} (ture lipite, fara odihna).")
    con.execute("INSERT INTO pontaj_manual VALUES(?,?,?)", (angajat_id, data, tura))
    return "adaugat"
