"""Orele de funcționare ale utilajelor: introducere pe zi și pontaj cu totaluri."""
import datetime as dt
import re

import db
from xlsx import Sheet, col_letter

def citeste_ore(text):
    """'8', '8,5', '8.5' sau '8:30' -> ore cu zecimale. Gol -> None (ștergere)."""
    s = str(text if text is not None else "").strip()
    if not s:
        return None
    m = re.fullmatch(r"(\d{1,2}):([0-5]\d)", s)
    if m:
        ore = int(m[1]) + int(m[2]) / 60
    else:
        try:
            ore = float(s.replace(",", "."))
        except ValueError:
            raise ValueError("Orele se scriu ca număr (8 sau 8,5) sau ca hh:mm (8:30).") from None
    if not 0 <= ore <= 24:
        raise ValueError("Într-o zi un utilaj poate avea între 0 și 24 de ore.")
    return round(ore, 2)


def _data(text):
    try:
        return dt.date.fromisoformat(str(text or "")[:10]).isoformat()
    except ValueError:
        raise ValueError("Alegeți data în care s-au făcut orele.") from None


def salveaza(con, d):
    nr = db.curat(d.get("nr"))
    if not nr:
        raise ValueError("Alegeți utilajul.")
    cheie = db.cheie_nr(nr)
    u = con.execute("SELECT cheie, nr FROM utilaje WHERE cheie=?", (cheie,)).fetchone()
    if not u:
        raise ValueError(f"{nr} nu există în Centralizator. Adăugați-l întâi acolo.")
    data = _data(d.get("data"))
    ore = citeste_ore(d.get("ore"))
    vechi = con.execute("SELECT ore FROM ore_utilaje WHERE cheie_utilaj=? AND data=?", (cheie, data)).fetchone()
    if ore is None or ore == 0:
        con.execute("DELETE FROM ore_utilaje WHERE cheie_utilaj=? AND data=?", (cheie, data))
    else:
        con.execute("INSERT INTO ore_utilaje(cheie_utilaj,nr,data,ore,observatii,moment) VALUES(?,?,?,?,?,?) "
                    "ON CONFLICT(cheie_utilaj,data) DO UPDATE SET ore=excluded.ore, nr=excluded.nr, "
                    "observatii=excluded.observatii, moment=excluded.moment",
                    (cheie, u["nr"], data, ore, db.curat(d.get("observatii")), db.acum()))
    return {"nr": u["nr"], "data": data, "ore": ore or 0, "vechi": vechi["ore"] if vechi else None}


def ultimele(con, cate=8):
    return [dict(r) for r in con.execute(
        "SELECT nr, data, ore, observatii, moment FROM ore_utilaje ORDER BY moment DESC LIMIT ?", (cate,))]


def calculeaza(con, start, sfarsit):
    """Pontajul utilajelor între două date: ore pe zi, total pe utilaj, pe zi și general."""
    a, b = dt.date.fromisoformat(start), dt.date.fromisoformat(sfarsit)
    zile = [(a + dt.timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]
    utilaje = {r["cheie"]: {"cheie": r["cheie"], "nr": r["nr"], "tip": r["tip"], "coloana": r["coloana"],
                            "ore": {}, "total": 0.0}
               for r in con.execute("SELECT cheie, nr, tip, coloana FROM utilaje ORDER BY ordine=0, ordine, rowid")}
    total_zile = {}
    for r in con.execute("SELECT * FROM ore_utilaje WHERE data BETWEEN ? AND ? ORDER BY data", (start, sfarsit)):
        u = utilaje.setdefault(r["cheie_utilaj"], {"cheie": r["cheie_utilaj"], "nr": r["nr"], "tip": "",
                                                    "coloana": "", "ore": {}, "total": 0.0, "lipsa": True})
        u["ore"][r["data"]] = r["ore"]
        u["total"] = round(u["total"] + r["ore"], 2)
        total_zile[r["data"]] = round(total_zile.get(r["data"], 0) + r["ore"], 2)
    return {"zile": zile, "utilaje": list(utilaje.values()), "total_zile": total_zile,
            "total": round(sum(total_zile.values()), 2)}


def foaie_export(con):
    """Foaia 'Ore utilaje' din exportul final, pe tot sezonul, cu formule de total."""
    p = calculeaza(con, db.setare(con, "sezon_start"), db.setare(con, "sezon_sfarsit"))
    zile = [z for z in p["zile"] if z in p["total_zile"]]          # doar zilele cu ore
    cu_ore = [u for u in p["utilaje"] if u["total"]]
    s = Sheet("Ore utilaje")
    s.widths = {1: 14, 2: 30, 3: 8}
    for i in range(len(zile) + 1):
        s.widths[4 + i] = 9
    s.row(1, ["Nr. auto", "Tip", "Coloana"] + [f"{z[8:]}.{z[5:7]}" for z in zile] + ["Total ore"], "head")
    for r, u in enumerate(cu_ore, 2):
        s.row(r, [u["nr"], u["tip"], u["coloana"]])
        for i, z in enumerate(zile):
            s.set(r, 4 + i, u["ore"].get(z, ""), "center")
        fin = col_letter(3 + len(zile)) if zile else "C"
        s.set(r, 4 + len(zile), u["total"], "total", f"SUM(D{r}:{fin}{r})" if zile else None)
    ultim = len(cu_ore) + 1
    if cu_ore:
        s.row(ultim + 1, ["TOTAL pe zi", "", ""], "total")
        for i, z in enumerate(zile + ["total"]):
            c = col_letter(4 + i)
            s.set(ultim + 1, 4 + i, p["total_zile"].get(z, p["total"]), "total", f"SUM({c}2:{c}{ultim})")
    s.freeze = (1, 3)
    return s
