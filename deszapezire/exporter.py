"""Export Excel final: sinteza, registrul pe luni (formatul foii 'nov'), pontaj, verificari."""
import db
import ore_utilaje
import pontaj
import validare
from xlsx import Sheet, col_letter, write_workbook

LUNI = ["ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "nov", "dec"]


def _val(s):
    s = str(s or "")
    return int(s) if s.isdigit() and not s.startswith("0") and len(s) < 12 else s


def _sinteza(con, randuri):
    s = Sheet("sinteza")
    s.widths = {1: 6, 2: 30, 3: 18, 4: 7, 5: 13, 6: 11, 7: 11, 8: 9, 9: 9, 10: 10, 11: 10, 12: 28, 13: 9, 14: 9, 15: 9}
    s.set(1, 1, "Compania Romprest Service S.A.", "bold")
    s.set(2, 1, "Divizia Salubritate - Sector 1", "bold")
    s.set(4, 1, "SINTEZA PE UTILAJE A PROGRAMULUI DE DESZĂPEZIRE", "title")
    s.merges.append("A4:O4")
    for r in (6, 7, 8):
        s.row(r, [""] * 15, "head")
    for col, text in enumerate(["Nr. Crt.", "Tip Utilaj", "Marca / Model", "ID", "Număr înmatriculare"], 1):
        s.set(6, col, text, "head")
        s.merges.append(f"{col_letter(col)}6:{col_letter(col)}8")
    s.set(6, 6, "Dotare", "head")
    s.set(7, 6, "Pluguit", "head")
    s.set(7, 8, "Combatere Polei", "head")
    s.set(7, 11, "Transport zapadă (m³)", "head")
    for col, text in ((6, "Lățime efectivă plug (m)"), (7, "Lățime de lucru plug (m)"), (8, "Solid (m³)"),
                      (9, "Lichid (litri)"), (10, "Front de lucru (m)")):
        s.set(8, col, text, "head")
    s.set(6, 12, "Alocarea utilajelor", "head")
    s.set(6, 13, "Program alocat", "head")
    for col, text in ((13, "Urgența 0"), (14, "Urgența 1"), (15, "Urgența 2")):
        s.set(8, col, text, "head")
    s.merges += ["F6:K6", "F7:G7", "H7:J7", "K7:K8", "L6:L8", "M6:O7"]
    s.heights = {8: 40}
    r = 9
    for i, u in enumerate(con.execute("SELECT * FROM utilaje ORDER BY ordine=0, ordine, rowid"), 1):
        s.row(r, [i, u["tip"], u["marca"], _val(u["cod"]), u["nr"], u["latime_plug"], u["latime_lucru"],
                  _val(u["solid"]), _val(u["lichid"]), u["front"], _val(u["transport"]), u["alocare"],
                  _val(u["urg0"]), _val(u["urg1"]), _val(u["urg2"])])
        r += 1
    s.autofilter = f"A8:O{max(r - 1, 9)}"
    s.freeze = (8, 0)
    lipsa = {}
    for x in randuri:
        if not x["in_centralizator"]:
            lipsa[x["cheie_utilaj"]] = x
    if lipsa:
        r += 1
        s.set(r, 1, "NUMERE CARE NU EXISTĂ ÎN CENTRALIZATOR", "bold")
        for x in lipsa.values():
            r += 1
            s.row(r, ["!", x["tip"], x["marca"], _val(x["cod"]), x["nr"]], "bad")
    return s


def _registru(nume, randuri, erori, avertismente):
    s = Sheet(nume)
    s.widths = {1: 27, 2: 6, 3: 30, 4: 18, 5: 7, 6: 15, 7: 9, 8: 34, 9: 12, 10: 30}
    s.set(1, 1, "Compania Romprest Service S.A.", "bold")
    s.set(3, 1, "REGISTRU MISCARE", "title")
    s.merges.append("A3:J3")
    s.set(4, 1, "Sector 1", "bold")
    s.row(5, ["Data", "Nr. crt.", "Tip Utilaj", "Marca / Model", "ID", "Nr. Inmatriculare", "Coloana",
              "Nume si prenume sofer", "Nr foaie parcurs", "Observatii"], "head")
    s.heights = {5: 32}
    ordonate = sorted(randuri, key=lambda x: (db.data_calendar(x["data"], x["interval"]), x["interval"],
                                              int(x["coloana"]) if x["coloana"].isdigit() else 99, x["id"]))
    eticheta, n = None, 0
    for r, x in enumerate(ordonate, 6):
        et = f"{db.data_calendar(x['data'], x['interval']):%d/%m/%Y} {x['interval']}"
        n = n + 1 if et == eticheta else 1
        eticheta = et
        stil = "bad" if x["id"] in erori else "warn" if x["id"] in avertismente else "cell"
        s.rand[r] = x["id"]
        s.row(r, [et, n, x["tip"], x["marca"], _val(x["cod"]), x["nr"], _val(x["coloana"]), x["sofer"],
                  _val(x["foaie"]), x["observatii"]], stil)
    s.autofilter = f"A5:J{len(ordonate) + 5}"
    s.freeze = (5, 0)
    return s


def _pontaj(con):
    p = pontaj.calculeaza(con, db.setare(con, "sezon_start"), db.setare(con, "sezon_sfarsit"))
    s = Sheet("Prezenta")
    s.widths = {1: 34, 2: 10, 3: 12, 4: 8}
    coloane = [(d, t) for d in p["zile"] for t in ("I", "III")]
    for i in range(len(coloane) + 1):
        s.widths[5 + i] = 8
    s.row(1, ["Nume Prenume", "program lucru", "Functia", "coloana"] +
          [db.eticheta_tura(d, t) for d, t in coloane] + ["Total"], "head")
    ultim = len(p["persoane"]) + 1
    totaluri = [0] * len(coloane)
    for r, a in enumerate(p["persoane"], 2):
        nume = a["nume"] + (" (demisionat)" if a["demisionat"] else "")
        s.row(r, [nume, a["program"], a["functie"], _val(a["coloana"])])
        for i, (d, t) in enumerate(coloane):
            are = f"{d}|{t}" in a["marcaje"]
            stil = "center"
            if are:
                totaluri[i] += 1
                stil = "bad" if f"{d}|{t}" in a["conflicte"] else "mark"
            s.set(r, 5 + i, "x" if are else "", stil)
        fin = col_letter(4 + len(coloane))
        s.set(r, 5 + len(coloane), a["total"], "total", f'COUNTIF(E{r}:{fin}{r},"x")')
    if p["persoane"]:
        s.row(ultim + 1, ["TOTAL pe tură", "", "", ""], "total")
        for i, t in enumerate(totaluri):
            c = col_letter(5 + i)
            s.set(ultim + 1, 5 + i, t, "total", f'COUNTIF({c}2:{c}{ultim},"x")')
        c = col_letter(5 + len(coloane))
        s.set(ultim + 1, 5 + len(coloane), sum(totaluri), "total", f"SUM({c}2:{c}{ultim})")
    s.freeze = (1, 4)
    s.autofilter = f"A1:D{max(ultim, 2)}"
    return s


def construieste(con):
    probleme = validare.verifica(con)
    erori = {i for p in probleme if p["nivel"] == "eroare" for i in p["ids"]}
    avert = {i for p in probleme if p["cod"] in ("lipsa_centralizator", "inlocuire") for i in p["ids"]}
    randuri = validare.randuri_registru(
        con, "WHERE r.data BETWEEN ? AND ?", (db.setare(con, "sezon_start"), db.setare(con, "sezon_sfarsit")))
    sheets = [_sinteza(con, randuri)]
    luni = {}
    for x in randuri:
        d = db.data_calendar(x["data"], x["interval"])
        luni.setdefault((d.year, d.month), []).append(x)
    mai_multi_ani = len({m for _, m in luni}) != len(luni)
    for (an, luna), lista in sorted(luni.items()):
        nume = LUNI[luna - 1] + (f" {an}" if mai_multi_ani else "")
        sheets.append(_registru(nume, lista, erori, avert))
    sheets.append(_pontaj(con))
    if con.execute("SELECT 1 FROM ore_utilaje LIMIT 1").fetchone():
        sheets.append(ore_utilaje.foaie_export(con))
    if probleme:
        v = Sheet("Verificari")
        v.widths = {1: 14, 2: 110}
        v.row(1, ["Nivel", "Problema"], "head")
        for r, p in enumerate(probleme, 2):
            v.row(r, [p["nivel"].upper(), p["mesaj"]], "bad" if p["nivel"] == "eroare" else "warn")
        sheets.append(v)
    return sheets


def exporta(con):
    return write_workbook(construieste(con))


def previzualizare(con, nume):
    sheets = construieste(con)
    s = next((x for x in sheets if x.name == nume), sheets[0])
    return {"foi": [x.name for x in sheets], "nume": s.name,
            "randuri": max((r for r, _ in s.cells), default=1), "coloane": max((c for _, c in s.cells), default=1),
            "latimi": s.widths, "unite": s.merges, "rand": s.rand,
            "celule": [[r, c, v, stil] for (r, c), (v, stil, _) in s.cells.items()]}
