"""Toate regulile de verificare, intr-un singur loc."""
from collections import defaultdict

import db


def randuri_registru(con, unde="", params=()):
    return [dict(r) for r in con.execute(
        "SELECT r.*, COALESCE(a.nume, r.sofer_text, '') AS sofer, COALESCE(a.de_verificat,0) AS sofer_nou, COALESCE(a.demisionat,0) AS demisionat, "
        "COALESCE(a.data_demisie,'') AS data_demisie, "
        "EXISTS(SELECT 1 FROM utilaje u WHERE u.cheie=r.cheie_utilaj) AS in_centralizator "
        f"FROM registru r LEFT JOIN angajati a ON a.id=r.angajat_id {unde} ORDER BY r.data, "
        "CASE r.tura WHEN 'I' THEN 1 ELSE 2 END, r.interval, CAST(r.coloana AS INTEGER), r.id", params)]


def _inlocuire(a, b):
    """Acelasi sofer pe utilajul inlocuit si pe cel care il inlocuieste."""
    def zice(x, y):
        o = db.fara_diacritice(x["observatii"]).lower()
        return o.startswith("inlocui") and y["cheie_utilaj"] in db.cheie_nr(x["observatii"])
    return zice(a, b) or zice(b, a)


def demisionat_la(angajat, data):
    return bool(angajat["demisionat"]) and (not angajat["data_demisie"] or data >= angajat["data_demisie"])


def verifica(con):
    """Lista de probleme: {nivel: eroare|avertisment, cod, mesaj, data, tura, ids}."""
    probleme = []

    def add(nivel, cod, mesaj, data="", tura="", ids=()):
        probleme.append({"nivel": nivel, "cod": cod, "mesaj": mesaj, "data": data, "tura": tura,
                         "ids": list(ids)})

    sezon = (db.setare(con, "sezon_start"), db.setare(con, "sezon_sfarsit"))
    randuri = randuri_registru(con, "WHERE r.data BETWEEN ? AND ?", sezon)
    ture = defaultdict(list)
    for r in randuri:
        ture[(r["data"], r["tura"])].append(r)

    for (data, tura), lista in sorted(ture.items()):
        et = db.eticheta_tura(data, tura)
        for camp, cod, nume in (("cheie_utilaj", "utilaj_dublat", "Numarul de inmatriculare"),
                                ("angajat_id", "sofer_dublat", "Soferul"),
                                ("foaie", "foaie_dublata", "Foaia de parcurs")):
            grup = defaultdict(list)
            for r in lista:
                if r[camp]:
                    grup[r[camp]].append(r)
            for g in grup.values():
                if len(g) < 2:
                    continue
                val = g[0]["sofer" if camp == "angajat_id" else "nr" if camp == "cheie_utilaj" else "foaie"]
                ids = [r["id"] for r in g]
                if camp == "angajat_id" and len(g) == 2 and _inlocuire(g[0], g[1]):
                    vechi, nou = g if db.fara_diacritice(g[0]["observatii"]).lower().startswith("inlocuit") else g[::-1]
                    add("avertisment", "inlocuire",
                        f"{et}: {val} A SCHIMBAT UTILAJUL: de pe {vechi['nr']} pe {nou['nr']}.", data, tura, ids)
                    continue
                add("eroare", cod, f"{et}: {nume} {val} apare de {len(g)} ori in aceeasi tura "
                    f"({', '.join(r['nr'] for r in g)}).", data, tura, ids)

    prezente = defaultdict(lambda: defaultdict(list))   # (angajat, data) -> tura -> ids
    nume = {}
    for r in randuri:
        if r["angajat_id"]:
            prezente[(r["angajat_id"], r["data"])][r["tura"]].append(r["id"])
            nume[r["angajat_id"]] = r["sofer"]
    manuale = list(con.execute("SELECT p.*, a.nume, a.demisionat, a.data_demisie FROM pontaj_manual p "
                               "JOIN angajati a ON a.id=p.angajat_id WHERE p.data BETWEEN ? AND ?", sezon))
    for p in manuale:
        prezente[(p["angajat_id"], p["data"])][p["tura"]]
        nume[p["angajat_id"]] = p["nume"]
        if demisionat_la(p, p["data"]):
            add("eroare", "demisionat", f"{db.eticheta_tura(p['data'], p['tura'])}: {p['nume']} este "
                "demisionat, dar are X in pontaj.", p["data"], p["tura"])
    for (aid, data), t in sorted(prezente.items(), key=lambda x: (x[0][1], nume[x[0][0]])):
        if "I" in t and "III" in t:
            add("eroare", "doua_ture", f"{data[8:10]}.{data[5:7]}: {nume[aid]} apare si in tura I si in "
                "tura III din aceeasi zi.", data, "", t["I"] + t["III"])
        if "III" in t:
            # noaptea D (19:00-07:00) urmata de ziua D+1 (07:00-19:00): fara odihna
            urm, _ = db.ture_vecine(data, "III")[1]
            t2 = prezente.get((aid, urm), {})
            if "I" in t2:
                add("eroare", "noapte_zi", f"{urm[8:10]}.{urm[5:7]}: {nume[aid]} a lucrat noaptea de "
                    f"{data[8:10]}.{data[5:7]} (19:00-07:00) si apare din nou in tura I (07:00-19:00) fara odihna. "
                    "Dupa o noapte poate intra abia la 19:00.", urm, "", t["III"] + t2["I"])

    foi = defaultdict(set)
    for r in randuri:
        et = db.eticheta_tura(r["data"], r["tura"])
        if r["angajat_id"] and demisionat_la(r, r["data"]):
            add("eroare", "demisionat", f"{et}: {r['sofer']} este demisionat, dar apare pe {r['nr']}.",
                r["data"], r["tura"], [r["id"]])
        if not r["in_centralizator"]:
            add("avertisment", "lipsa_centralizator",
                f"{et}: {r['nr']} NU exista in centralizator.", r["data"], r["tura"], [r["id"]])
        if r["foaie"]:
            foi[r["foaie"]].add((r["data"], r["tura"]))
    for foaie, t in sorted(foi.items()):
        if len(t) > 1:
            add("avertisment", "foaie_refolosita", f"Foaia de parcurs {foaie} este folosita in mai multe "
                "ture: " + ", ".join(db.eticheta_tura(*x) for x in sorted(t)) + ".")
    for (data, tura), lista in sorted(ture.items()):
        for camp, cod, txt in (("sofer", "fara_sofer", "fara sofer"), ("foaie", "fara_foaie", "fara foaie de parcurs")):
            g = [r for r in lista if not r[camp]]
            if g:
                add("avertisment", cod, f"{db.eticheta_tura(data, tura)}: {len(g)} utilaje {txt}.",
                    data, tura, [r["id"] for r in g])
    toti = list(con.execute("SELECT nume,cheie FROM angajati"))
    for a in con.execute("SELECT * FROM angajati WHERE de_verificat=1 AND demisionat=0 ORDER BY cheie"):
        ale_lui = [r for r in randuri if r["angajat_id"] == a["id"]]
        unde = ", ".join(f"{db.eticheta_tura(r['data'], r['tura'])} pe {r['nr']}" for r in ale_lui[:3])
        unde = f"apare in {unde}" + (" ..." if len(ale_lui) > 3 else "") if ale_lui else "din lista de personal"
        add("avertisment", "sofer_nou", f"SOFER NOU: {a['nume']} nu era in Personal ({unde}). "
            "Verificati in Personal." + "".join(
                f" Aceleasi cuvinte in alta ordine ca {b['nume']}." for b in toti if db.alta_ordine(b["cheie"], a["cheie"])),
            ids=[r["id"] for r in ale_lui])
    ordine = {"inlocuire": 0, "sofer_nou": 1}
    probleme.sort(key=lambda p: (p["nivel"] != "eroare", ordine.get(p["cod"], 2)))
    numere = {r["id"]: r["nr"] for r in randuri}
    for p in probleme:
        p["randuri"] = [{"id": i, "nr": numere[i]} for i in p["ids"][:8] if i in numere]
    return probleme


def conflicte_rand(con, rand, ignora_id=None):
    """Motivele pentru care un rand introdus manual nu poate fi salvat."""
    motive = []
    data, tura = rand["data"], rand["tura"]
    altele = [r for r in randuri_registru(con, "WHERE r.data=?", (data,)) if r["id"] != ignora_id]
    aceeasi = [r for r in altele if r["tura"] == tura]
    for r in aceeasi:
        if r["cheie_utilaj"] == rand["cheie_utilaj"]:
            motive.append(f"{rand['nr']} este deja in tura {db.eticheta_tura(data, tura)}.")
        if rand["foaie"] and r["foaie"] == rand["foaie"]:
            motive.append(f"Foaia de parcurs {rand['foaie']} este deja folosita in aceasta tura ({r['nr']}).")
    if rand["angajat_id"]:
        a = con.execute("SELECT * FROM angajati WHERE id=?", (rand["angajat_id"],)).fetchone()
        if demisionat_la(a, data):
            motive.append(f"{a['nume']} este demisionat si nu mai poate fi folosit.")
        for r in aceeasi:
            if r["angajat_id"] == a["id"] and not _inlocuire(r, rand):
                motive.append(f"{a['nume']} este deja pe {r['nr']} in aceasta tura.")
        for d2, t2 in db.ture_vecine(data, tura):
            if con.execute("SELECT 1 FROM registru WHERE angajat_id=? AND data=? AND tura=? AND id IS NOT ?",
                           (a["id"], d2, t2, ignora_id)).fetchone() or con.execute(
                    "SELECT 1 FROM pontaj_manual WHERE angajat_id=? AND data=? AND tura=?", (a["id"], d2, t2)).fetchone():
                motive.append(f"{a['nume']} are deja X pe {db.eticheta_tura(d2, t2)}; nu poate fi si pe "
                              f"{db.eticheta_tura(data, tura)} (ture lipite, fara odihna).")
    return list(dict.fromkeys(motive))
