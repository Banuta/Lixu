"use strict";
const $ = (s, r = document) => r.querySelector(s);

/* construieste elemente; textul este pus mereu ca text, niciodata ca HTML */
function h(tag, attr = {}, ...copii) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attr || {})) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (["value", "checked", "disabled", "selected"].includes(k)) e[k] = v;
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const c of copii.flat(Infinity)) if (c != null && c !== false) e.append(c.nodeType ? c : String(c));
  return e;
}

function mesaj(text, eroare = false) {
  const m = h("div", { class: eroare ? "eroare" : "" }, text);
  $("#mesaje").append(m);
  setTimeout(() => m.remove(), eroare ? 9000 : 4500);
}

async function api(cale, corp, optiuni = {}) {
  const r = await fetch("/api/" + cale, corp === undefined ? {} :
    { method: "POST", headers: { "X-App": "deszapezire" }, body: optiuni.brut ? corp : JSON.stringify(corp) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.eroare || "Eroare");
  return j;
}

async function incearca(fn) {
  try { return await fn(); } catch (e) { mesaj(e.message, true); }
}

const ro = d => d ? d.split("-").reverse().join(".") : "";
const ziuaUrmatoare = d => { const x = new Date(d + "T12:00:00Z"); x.setUTCDate(x.getUTCDate() + 1); return x.toISOString().slice(0, 10); };
const hhmm = m => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
const INTERVALE = [["07:00-19:00", "I"], ["19:00-07:00", "III"], ["00:00-07:00", "III"]];
const stare = { pagina: "tablou", data: "", tura: "I", luna: "", arhivat: { tichete: 0, ore_mp: 0 } };

const camp = (eticheta, el) => h("label", {}, eticheta, el);
const intrare = (nume, valoare = "", extra = {}) => h("input", { name: nume, value: valoare ?? "", ...extra });
const alege = (nume, optiuni, valoare) => h("select", { name: nume },
  optiuni.map(o => { const [v, t] = Array.isArray(o) ? o : [o, o]; return h("option", { value: v, selected: v === valoare }, t); }));
const lista = (id, valori) => h("datalist", { id }, valori.map(([v, t]) => h("option", { value: v }, t || "")));
const tabel = (antet, randuri) => h("div", { class: "tabel" },
  h("table", {}, h("thead", {}, h("tr", {}, antet.map(a => h("th", {}, a)))), h("tbody", {}, randuri)));
function butoaneAlerta(x, dupa) {
  const r = x.randuri || [];
  return [r.map(y => h("button", { type: "button", class: "mic", onclick: () => incearca(() => editeazaRand(y.id, dupa)) }, `Editează ${y.nr}`)),
  x.cod === "sofer_dublat" && r.length === 2 ? [[r[0], r[1]], [r[1], r[0]]].map(([a, b]) => h("button", {
    type: "button", class: "mic", title: "Marchează în observații că șoferul a schimbat utilajul",
    onclick: () => incearca(async () => { await api("registru/schimbare", { vechi: a.id, nou: b.id }); await dupa(); })
  }, `A schimbat: ${a.nr} → ${b.nr}`)) : null];
}
const alerte = (p, dupa = () => arata()) => p.length ? h("div", { class: "alerte" }, p.map(x => h("div", { class: "alerta " + x.nivel }, x.mesaj, " ", butoaneAlerta(x, dupa))))
  : h("div", { class: "alerta bine" }, "Nu există probleme.");

function observatii(id, valoare, dupa = () => arata()) {
  return h("input", {
    class: "obs", value: valoare, list: "l-obs", "aria-label": "Observații",
    onchange: e => incearca(async () => { await api("registru/observatii", { id, observatii: e.target.value }); mesaj("Observație salvată."); await dupa(); })
  });
}

async function editeazaRand(rand, dupa = () => arata()) {
  const [personal, utilaje, x] = await Promise.all([api("personal"), api("utilaje"),
  typeof rand === "object" ? rand : api("rand?id=" + rand)]);
  const activi = personal.filter(a => !a.demisionat || (a.data_demisie && x.data < a.data_demisie));
  dialog(x.id ? "Modifică rândul" : "Rând nou", [
    camp("Data turei", intrare("data", x.data, { type: "date", required: true })),
    camp("Interval", alege("iv", INTERVALE.map(([i, t]) => [i, `${t} · ${i}`]), x.interval)),
    camp("Nr. înmatriculare", intrare("nr", x.nr, { list: "l-nr", required: true })),
    camp("Coloana", intrare("coloana", x.coloana)),
    camp("Șofer", intrare("sofer", x.sofer, { list: "l-sof", autocomplete: "off" })),
    camp("Nr. foaie parcurs", intrare("foaie", x.foaie)),
    camp("Observații", intrare("observatii", x.observatii, { list: "l-obs" })),
    lista("l-nr", utilaje.map(u => [u.nr, `${u.tip} ${u.cod}`])),
    lista("l-sof", activi.map(a => [a.nume, `col. ${a.coloana} ${a.echipa}`])),
  ], async v => {
    const tura = INTERVALE.find(i => i[0] === v.iv)[1];
    const rasp = await api("registru/salveaza", { ...v, id: x.id, tura, interval: v.iv });
    if (rasp.avertisment) mesaj(rasp.avertisment, true);
    if (stare.pagina === "registru") { stare.data = v.data; stare.tura = tura; }
  }, [], dupa);
}

function valori(form) {
  const o = {};
  for (const e of form.querySelectorAll("[name]")) o[e.name] = e.type === "checkbox" ? e.checked : e.value;
  return o;
}

function dialog(titlu, campuri, laSalvare, extra = [], dupa = () => arata()) {
  const d = $("#dialog");
  const eroare = h("div", {});
  const f = h("form", {
    onsubmit: async ev => {
      ev.preventDefault();
      try { await laSalvare(valori(f)); d.close(); await dupa(); }
      catch (e) { eroare.replaceChildren(h("div", { class: "alerta eroare" }, e.message)); }
    }
  }, h("h2", {}, titlu), h("div", { class: "formular" }, campuri), eroare, extra,
    h("div", { class: "bara" }, h("button", { class: "principal" }, "Salvează"),
      h("button", { type: "button", onclick: () => d.close() }, "Renunță")));
  d.replaceChildren(f);
  d.showModal();
}

async function sterge(intrebare, cale, corp) {
  if (!confirm(intrebare)) return;
  await incearca(async () => { await api(cale, corp); arata(); });
}

/* ------------------------------------------------------------ pagini */

/* ---- Ore de funcționare utilaje: căsuța de introducere și pontajul lor ---- */
const oreRo = v => v ? String(Math.round(v * 100) / 100).replace(".", ",") : "";
const aziISO = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
async function cardOreUtilaje(dupa) {
  const [utilaje, ultimele] = await Promise.all([api("utilaje"), api("ore_utilaje/ultimele")]);
  const nr = intrare("nr", stare.oreNr || "", { list: "l-utilaje-ore", placeholder: "B 123 ABC", required: true, autocomplete: "off" });
  const data = intrare("data", stare.oreData || aziISO(), { type: "date", required: true });
  const ore = intrare("ore", "", { placeholder: "8 sau 8:30", inputmode: "decimal", required: true, size: 8 });
  const obs = intrare("observatii", "", { placeholder: "opțional" });
  const ultimeleDiv = h("div", {});
  const deseneazaLista = l => ultimeleDiv.replaceChildren(l.length ? tabel(["Utilaj", "Data", "Ore", "Observații", "Introdus la"],
    l.map(x => h("tr", {}, h("td", {}, x.nr), h("td", {}, ro(x.data)), h("td", {}, oreRo(x.ore)), h("td", {}, x.observatii || ""), h("td", {}, x.moment))))
    : h("p", {}, "Încă nu s-au introdus ore."));
  deseneazaLista(ultimele);
  const form = h("form", { class: "bara", onsubmit: e => { e.preventDefault(); incearca(async () => {
    const r = await api("ore_utilaje/salveaza", { nr: nr.value, data: data.value, ore: ore.value, observatii: obs.value });
    stare.oreNr = ""; stare.oreData = data.value;
    mesaj(r.ore ? `Salvat: ${r.nr}, ${ro(r.data)}: ${oreRo(r.ore)} ore` + (r.vechi != null ? ` (în loc de ${oreRo(r.vechi)})` : "") + "."
      : `Șters: orele pentru ${r.nr} din ${ro(r.data)}.`);
    nr.value = ""; ore.value = ""; obs.value = ""; nr.focus();
    deseneazaLista(await api("ore_utilaje/ultimele"));
    if (dupa) await dupa();
  }); } },
    camp("Utilaj", nr), camp("Data în care a lucrat", data), camp("Ore de funcționare", ore), camp("Observații", obs),
    h("button", { class: "principal" }, "Salvează orele"));
  return h("div", { class: "card" }, h("h2", {}, "Ore de funcționare utilaje"),
    h("p", {}, "Alege utilajul, ziua și câte ore a funcționat. Dacă pentru aceeași zi există deja ore, se înlocuiesc. Lasă orele 0 ca să ștergi ziua. Totalurile se văd în „Pontaj utilaje”."),
    lista("l-utilaje-ore", utilaje.map(u => [u.nr, [u.tip, u.coloana ? "col. " + u.coloana : ""].filter(Boolean).join(" · ")])),
    form, h("h3", {}, "Ultimele introduse"), ultimeleDiv);
}

const PAGINI = {
  tablou: ["Tablou", async () => {
    const t = await api("tablou");
    return [h("div", { class: "statistici" }, Object.entries(t.statistici).map(([k, v]) => h("div", {}, h("b", {}, v), k))),
      h("div", { class: "card" }, h("h2", {}, "Alerte"), alerte(t.probleme))];
  }],

  import: ["Import", async () => {
    const zona = h("div", {});
    const fisier = h("input", { type: "file", accept: ".xlsx", multiple: true, hidden: true });
    const [setariAI, personal] = await Promise.all([api("ai/conversatie").then(c => c.setari).catch(() => ({})), api("personal")]);
    const aiGata = setariAI.are_cheie && setariAI.sdk_instalat;
    // fisierele cunoscute (recunoscute de program sau cu format invatat) trec gratuit;
    // AI-ul verifica automat doar fisierele noi, pe care le-a citit el
    const bifaAI = h("input", { type: "checkbox", checked: false, disabled: !aiGata });
    const importa = h("button", { class: "principal", hidden: true }, "Importă");
    const rezumat = h("div", {});
    const analizeaza = async (f, cuAI) => api("import/analizeaza?nume=" + encodeURIComponent(f.name) + (cuAI ? "&ai=1" : ""), await f.arrayBuffer(), { brut: true });
    const ORDINE = { centralizator: 0, personal: 1, principal: 2, registru: 3 };
    const formate = h("div", {});
    formate.reincarca = async () => {
      const lista = await api("formate");
      formate.replaceChildren(...(lista.length ? [h("div", { class: "card" }, h("h2", {}, "Formate învățate de la AI"),
        h("p", {}, "Fișierele cu aceste formate le citește programul singur, gratuit. Dacă un format a fost învățat greșit, șterge-l: data viitoare fișierul va fi citit din nou de AI."),
        tabel(["Învățat din fișierul", "Tip", "Când", "Folosit de", ""], lista.map(f => h("tr", {},
          h("td", {}, f.fisier), h("td", {}, f.tip), h("td", {}, f.moment), h("td", {}, `${f.folosiri} ori`),
          h("td", {}, h("button", { class: "mic pericol", onclick: () => incearca(async () => {
            if (!confirm(`Ștergi formatul învățat din „${f.fisier}”?`)) return;
            await api("formate/sterge", { id: f.id }); formate.reincarca();
          }) }, "Șterge"))))))] : []));
    };
    formate.reincarca();
    const carduri = () => [...zona.children].filter(c => c.importa && !c.importat);
    const actualizeaza = () => {
      const c = carduri();
      importa.hidden = !c.length;
      importa.textContent = c.length > 1 ? `Importă toate (${c.length} fișiere)` : "Importă";
    };
    const citeste = async f => {
      const loc = h("div", { class: "card" }, h("p", {}, `Citesc „${f.name}”…`));
      zona.append(loc);
      try {
        let a;
        try { a = await analizeaza(f); }
        catch (e) {
          if (!e.message.endsWith("[ai]")) throw e;
          loc.replaceChildren(h("p", {}, `Programul nu recunoaște „${f.name}”. Îl citește Asistentul AI… (poate dura 1-2 minute)`));
          a = await analizeaza(f, true);
        }
        loc.replaceWith(cardImport(a, personal, actualizeaza));
      } catch (e) {
        loc.replaceWith(h("div", { class: "card" }, h("h2", {}, f.name), h("div", { class: "alerta eroare" }, e.message.replace(" [ai]", "") +
          (aiGata ? "" : " (Asistentul AI ar putea citi fișierul: configurează-l din butonul „Asistent AI”.)"))));
      }
      actualizeaza();
    };
    fisier.addEventListener("change", async () => {
      const alese = [...fisier.files];
      fisier.value = "";
      zona.replaceChildren();
      rezumat.replaceChildren();
      for (const f of alese) await citeste(f);
    });
    importa.addEventListener("click", () => incearca(async () => {
      importa.disabled = true;
      const facute = [];
      try {
        // utilajele si soferii intai, ca registrul sa poata fi verificat fata de ele
        for (const card of carduri().sort((x, y) => ORDINE[x.tip] - ORDINE[y.tip])) {
          const r = await card.importa();
          if (r) facute.push({ token: card.token, import_id: r.import_id, citit_de: card.citit_de });
        }
      } finally { importa.disabled = false; actualizeaza(); }
      rezumat.replaceChildren(h("div", { class: "alerta bine" }, `Import terminat: ${facute.length} fișier${facute.length === 1 ? "" : "e"}. Rezultatul este în fiecare card de mai jos.`));
      const deVerificat = aiGata ? facute.filter(x => bifaAI.checked || x.citit_de === "ai") : [];
      const gratuite = facute.length - deVerificat.length;
      if (gratuite) rezumat.append(h("div", { class: "alerta bine" },
        `${gratuite} fișier${gratuite === 1 ? "" : "e"} cunoscut${gratuite === 1 ? "" : "e"} de program: verificat${gratuite === 1 ? "" : "e"} doar cu regulile programului, fără AI și fără cost.`));
      if (deVerificat.length) {
        await api("ai/verifica-importuri", { importuri: deVerificat });
        rezumat.append(h("div", { class: "alerta" }, `Asistentul AI verifică acum ${deVerificat.length === 1 ? "fișierul citit de el" : deVerificat.length + " fișiere"}. Răspunsul apare în „Asistent AI” (dreapta sus).`));
        deschideAI();
      }
      formate.reincarca();
    }));
    return [h("div", { class: "card" }, h("h2", {}, "Import fișiere Excel"),
      h("div", { class: "bara" }, h("button", { class: "principal", onclick: () => fisier.click() }, "Alege fișierele Excel…"), fisier,
        h("label", { class: "bifa", title: aiGata ? "" : "Configurează întâi Asistentul AI (dreapta sus)" }, bifaAI, "Verifică cu AI și fișierele cunoscute (costă)")),
      h("p", {}, "Poți alege mai multe fișiere deodată. Programul recunoaște singur ce este fiecare (utilaje, șoferi, registru de mișcare); ce nu recunoaște citește Asistentul AI, fără să modifici fișierul. Verifică ce a găsit și apasă „Importă”: ordinea corectă o pune programul."),
      h("p", {}, "Fișierele cunoscute trec gratuit: sunt verificate doar cu regulile programului. Asistentul AI verifică automat numai fișierele noi, citite de el, iar după import programul ține minte formatul lor, ca data viitoare să le citească singur."),
      h("p", {}, "Nimic nu se salvează până nu apeși „Importă”. La un reimport pentru aceeași dată, tură și coloană, rândurile vechi trec în arhivă (Istoric importuri).")),
    zona, h("div", { class: "bara" }, importa), rezumat, await cardOreUtilaje(), formate];
  }],

  registru: ["Registru mișcare", async () => {
    const ture = await api("ture");
    if (!stare.data) {
      if (ture.length) { stare.data = ture[0].data; stare.tura = ture[0].tura; }
      else stare.data = (await api("setari")).sezon_start;
    }
    const r = await api(`registru?data=${stare.data}&tura=${stare.tura}`);
    const nivel = {};
    for (const p of r.probleme) for (const i of p.ids) {
      if (p.nivel === "eroare") nivel[i] = "eroare";
      else if (["lipsa_centralizator", "inlocuire", "sofer_nou"].includes(p.cod)) nivel[i] ||= "atentie";
    }
    const interval = stare.tura === "I" ? "07:00-19:00" : "19:00-07:00";
    const editeaza = x => incearca(() => editeazaRand(x));
    const col = intrare("col", "3", { size: 3 });
    const start = intrare("start", "", { size: 10, placeholder: "ex. 30001" });
    return [
      h("div", { class: "bara" },
        camp("Data turei", intrare("data", stare.data, { type: "date", onchange: e => { stare.data = e.target.value; arata(); } })),
        camp("Tura", h("select", { onchange: e => { stare.tura = e.target.value; arata(); } },
          [["I", "I (07-19)"], ["III", "III (19-07)"]].map(([v, t]) => h("option", { value: v, selected: v === stare.tura }, t)))),
        camp("Ture existente", h("select", { onchange: e => { if (!e.target.value) return; [stare.data, stare.tura] = e.target.value.split("|"); arata(); } },
          h("option", { value: "" }, "alege…"),
          ture.map(t => h("option", { value: `${t.data}|${t.tura}` }, `${ro(t.data)} ${t.tura} (${t.randuri})`)))),
        h("button", { class: "principal", onclick: () => editeaza({ data: stare.data, interval, coloana: col.value, nr: "", sofer: "", foaie: "", observatii: "Aşteptare" }) }, "+ Rând")),
      h("div", { class: "card bara" },
        camp("Coloana", col),
        h("button", { onclick: () => incearca(async () => { const a = await api("registru/genereaza", { data: stare.data, tura: stare.tura, interval, coloana: col.value }); mesaj(`${a.adaugate} utilaje adăugate.`); arata(); }) }, "Adaugă utilajele coloanei în tură"),
        camp("Prima foaie liberă", start),
        h("button", { onclick: () => incearca(async () => { const a = await api("registru/numeroteaza", { data: stare.data, tura: stare.tura, coloana: col.value, start: start.value }); mesaj(`${a.numerotate} foi numerotate.`); arata(); }) }, "Numerotează foile lipsă"),
        h("button", { class: "pericol", onclick: () => sterge(`Ștergi toate rândurile din tura ${ro(stare.data)} ${stare.tura}?`, "registru/sterge-tura", { data: stare.data, tura: stare.tura }) }, "Șterge tura")),
      r.probleme.length ? alerte(r.probleme) : null,
      tabel(["Interval", "Nr.", "Tip utilaj", "Marca / Model", "ID", "Nr. înmatriculare", "Col.", "Șofer", "Foaie", "Observații", ""],
        r.randuri.map((x, i) => h("tr", { class: nivel[x.id] || "" },
          [x.interval, i + 1, x.tip, x.marca, x.cod].map(v => h("td", {}, v)),
          h("td", {}, x.nr, x.in_centralizator ? null : h("span", { class: "eticheta rosu" }, "nu e în centralizator")),
          h("td", {}, x.coloana),
          h("td", {}, x.sofer, x.sofer_nou ? h("span", { class: "eticheta rosu" }, "șofer nou") : null),
          h("td", {}, x.foaie), h("td", {}, observatii(x.id, x.observatii)),
          h("td", {}, h("button", { class: "mic", onclick: () => editeaza(x) }, "Modifică"), " ",
            h("button", { class: "mic pericol", onclick: () => sterge(`Ștergi rândul ${x.nr}?`, "registru/sterge", { id: x.id }) }, "Șterge")))))
    ];
  }],

  pontaj: ["Pontaj", async () => {
    const s = await api("setari");
    const luni = [];
    for (let d = new Date(s.sezon_start.slice(0, 7) + "-01T12:00:00Z"); d.toISOString().slice(0, 7) <= s.sezon_sfarsit.slice(0, 7); d.setUTCMonth(d.getUTCMonth() + 1))
      luni.push(d.toISOString().slice(0, 7));
    if (!luni.includes(stare.luna)) {
      const azi = new Date().toISOString().slice(0, 7);
      stare.luna = luni.includes(azi) ? azi : luni[0];
    }
    const [an, l] = stare.luna.split("-").map(Number);
    let a = `${stare.luna}-01`, b = `${stare.luna}-${new Date(Date.UTC(an, l, 0)).getUTCDate()}`;
    if (a < s.sezon_start) a = s.sezon_start;
    if (b > s.sezon_sfarsit) b = s.sezon_sfarsit;
    const p = await api(`pontaj?start=${a}&sfarsit=${b}`);
    const cauta = intrare("cauta", stare.cauta || "", { placeholder: "caută nume…" });
    const col = alege("col", [["", "toate"], ...[...new Set(p.persoane.map(x => x.coloana))].sort()], stare.col || "");
    const doar = h("input", { type: "checkbox", checked: !!stare.doar });
    const zona = h("div", {});
    const deseneaza = () => {
      stare.cauta = cauta.value; stare.col = col.value; stare.doar = doar.checked;
      const q = cauta.value.trim().toUpperCase();
      const vizibili = p.persoane.filter(x => x.nume.includes(q) && (!col.value || x.coloana === col.value) && (!doar.checked || x.total));
      zona.replaceChildren(h("div", { class: "tabel" }, h("table", { class: "pontaj" },
        h("thead", {}, h("tr", {}, h("th", { class: "fix" }, "Nume Prenume"), ["Program", "Funcția", "Col.", "Total"].map(t => h("th", {}, t)),
          p.zile.map(z => ["I", "III"].map(t => h("th", {}, `${z.slice(8)}.${z.slice(5, 7)} ${t}`))))),
        h("tbody", {}, vizibili.map(x => h("tr", { class: x.demisionat ? "demis" : "" },
          h("td", { class: "fix" }, x.nume, x.conflicte.length ? h("span", { class: "eticheta rosu" }, "ture lipite") : null),
          [x.program, x.functie, x.coloana, x.total].map(v => h("td", {}, v)),
          p.zile.map(z => ["I", "III"].map(t => {
            const m = x.marcaje[`${z}|${t}`];
            const blocat = !m && x.demisionat && (!x.data_demisie || z >= x.data_demisie);
            const clasa = "x " + (m || "") + (m && x.conflicte.includes(`${z}|${t}`) ? " conflict" : "") + (blocat ? " blocat" : "");
            return h("td", {
              class: clasa, title: m === "R" ? "din registru" : m === "M" ? "bifă manuală" : "",
              onclick: () => incearca(async () => { await api("pontaj/comuta", { angajat_id: x.id, data: z, tura: t }); await arata(); })
            }, m ? "x" : "");
          }))))))));
    };
    for (const e of [cauta, col, doar]) e.addEventListener("input", deseneaza);
    deseneaza();
    const conflicte = p.persoane.flatMap(x => x.conflicte.filter(k => k.endsWith("|III")).flatMap(k => {
      const z = k.split("|")[0], urm = ziuaUrmatoare(z), m = [];
      if (x.conflicte.includes(`${z}|I`)) m.push({ nivel: "eroare", mesaj: `${x.nume} apare în ambele ture pe ${ro(z)}.` });
      if (x.conflicte.includes(`${urm}|I`)) m.push({ nivel: "eroare", mesaj: `${x.nume} a lucrat noaptea de ${ro(z)} și apare și ziua pe ${ro(urm)} (fără odihnă).` });
      return m;
    }));
    return [h("div", { class: "bara" },
      camp("Luna", h("select", { onchange: e => { stare.luna = e.target.value; arata(); } }, luni.map(m => h("option", { value: m, selected: m === stare.luna }, m.split("-").reverse().join("."))))),
      camp("Nume", cauta), camp("Coloana", col), h("label", { class: "bifa" }, doar, "doar cu X"),
      h("button", { class: "principal", onclick: () => editeazaPersoana({}) }, "+ Persoană nouă")),
      h("p", {}, "Verde = X din registru · Albastru = bifă manuală (clic pe celulă) · Roșu = ture lipite fără odihnă (I și III din aceeași zi, sau noaptea urmată de ziua următoare)."),
      conflicte.length ? alerte(conflicte) : null, zona];
  }],

  ore_utilaje: ["Pontaj utilaje", async () => {
    const s = await api("setari");
    const luni = [];
    for (let d = new Date(s.sezon_start.slice(0, 7) + "-01T12:00:00Z"); d.toISOString().slice(0, 7) <= s.sezon_sfarsit.slice(0, 7); d.setUTCMonth(d.getUTCMonth() + 1))
      luni.push(d.toISOString().slice(0, 7));
    if (!luni.includes(stare.lunaU)) {
      const azi = new Date().toISOString().slice(0, 7);
      stare.lunaU = luni.includes(azi) ? azi : luni[0];
    }
    const [an, l] = stare.lunaU.split("-").map(Number);
    let a = `${stare.lunaU}-01`, b = `${stare.lunaU}-${new Date(Date.UTC(an, l, 0)).getUTCDate()}`;
    if (a < s.sezon_start) a = s.sezon_start;
    if (b > s.sezon_sfarsit) b = s.sezon_sfarsit;
    const p = await api(`ore_utilaje?start=${a}&sfarsit=${b}`);
    const cauta = intrare("cauta", stare.cautaU || "", { placeholder: "caută număr…" });
    const col = alege("col", [["", "toate"], ...[...new Set(p.utilaje.map(x => x.coloana).filter(Boolean))].sort()], stare.colU || "");
    const doar = h("input", { type: "checkbox", checked: stare.doarU !== false });
    const zona = h("div", {});
    const editeaza = (u, z) => incearca(async () => {
      const v = prompt(`Ore de funcționare pentru ${u.nr} pe ${ro(z)} (gol sau 0 = șterge):`, oreRo(u.ore[z]));
      if (v === null) return;
      await api("ore_utilaje/salveaza", { nr: u.nr, data: z, ore: v });
      await arata();
    });
    const deseneaza = () => {
      stare.cautaU = cauta.value; stare.colU = col.value; stare.doarU = doar.checked;
      const q = cauta.value.replace(/[\s-]/g, "").toUpperCase();
      const vizibili = p.utilaje.filter(x => x.nr.replace(/[\s-]/g, "").toUpperCase().includes(q) && (!col.value || x.coloana === col.value) && (!doar.checked || x.total));
      const totalVizibil = vizibili.reduce((t, x) => t + x.total, 0);
      zona.replaceChildren(h("div", { class: "tabel" }, h("table", { class: "pontaj" },
        h("thead", {}, h("tr", {}, h("th", { class: "fix" }, "Utilaj"), ["Tip", "Col.", "Total ore"].map(t => h("th", {}, t)),
          p.zile.map(z => h("th", {}, `${z.slice(8)}.${z.slice(5, 7)}`)))),
        h("tbody", {}, vizibili.length ? vizibili.map(x => h("tr", {},
          h("td", { class: "fix" }, x.nr, x.lipsa ? h("span", { class: "eticheta rosu" }, "nu e în centralizator") : null),
          h("td", {}, x.tip), h("td", {}, x.coloana), h("td", {}, h("b", {}, oreRo(x.total) || "0")),
          p.zile.map(z => h("td", { class: "x" + (x.ore[z] ? " R" : ""), title: "clic pentru a modifica", onclick: () => editeaza(x, z) }, oreRo(x.ore[z])))))
          : h("tr", {}, h("td", { colspan: 4 + p.zile.length }, doar.checked ? "Niciun utilaj cu ore în această lună. Debifează „doar cu ore” ca să vezi toate utilajele." : "Niciun utilaj."))),
        h("tfoot", {}, h("tr", {}, h("th", { class: "fix" }, "TOTAL"), h("th", {}), h("th", {}), h("th", {}, oreRo(totalVizibil) || "0"),
          p.zile.map(z => h("th", {}, oreRo(vizibili.reduce((t, x) => t + (x.ore[z] || 0), 0)))))))));
    };
    for (const e of [cauta, col, doar]) e.addEventListener("input", deseneaza);
    deseneaza();
    const cuOre = p.utilaje.filter(x => x.total).length;
    return [await cardOreUtilaje(arata),
      h("div", { class: "card" }, h("h2", {}, "Pontaj utilaje – ore de funcționare"),
        h("div", { class: "statistici" }, h("div", {}, h("b", {}, oreRo(p.total) || "0"), "ore în luna aleasă"),
          h("div", {}, h("b", {}, cuOre), "utilaje cu ore"),
          h("div", {}, h("b", {}, cuOre ? oreRo(p.total / cuOre) : "0"), "ore în medie pe utilaj")),
        h("div", { class: "bara" },
          camp("Luna", h("select", { onchange: e => { stare.lunaU = e.target.value; arata(); } }, luni.map(m => h("option", { value: m, selected: m === stare.lunaU }, m.split("-").reverse().join("."))))),
          camp("Număr", cauta), camp("Coloana", col), h("label", { class: "bifa" }, doar, "doar cu ore")),
        h("p", {}, "Fiecare celulă arată orele din ziua respectivă; clic pe celulă ca să le modifici. Totalul pe utilaj este în coloana „Total ore”, totalul pe zi în ultimul rând. La Export, orele apar în foaia „Ore utilaje”."),
        zona)];
  }],

  personal: ["Personal", async () => {
    const p = await api("personal");
    const cauta = intrare("cauta", stare.cautaP || "", { placeholder: "caută nume…" });
    const filtru = alege("f", [["activi", "activi"], ["verificat", "de verificat"], ["demisionati", "demisionați"], ["toti", "toți"]], stare.filtru || "activi");
    const zona = h("div", {});
    const deseneaza = () => {
      stare.cautaP = cauta.value; stare.filtru = filtru.value;
      const q = cauta.value.trim().toUpperCase();
      const v = p.filter(a => a.nume.includes(q) && ({ activi: !a.demisionat, verificat: a.de_verificat, demisionati: a.demisionat, toti: true })[filtru.value]);
      zona.replaceChildren(h("p", {}, `${v.length} persoane`), tabel(["Nume Prenume", "Program", "Funcția", "Coloana", "Echipa", "Demisionat", ""],
        v.map(a => h("tr", { class: a.demisionat ? "demis" : a.de_verificat ? "atentie" : "" },
          h("td", {}, a.nume, a.sugestii.map(s => h("button", {
            class: "mic", title: "Aceeași persoană: unește",
            onclick: () => sterge(`Unești „${a.nume}” cu „${s.nume}”? Toate prezențele trec la „${s.nume}”.`, "personal/uneste", { sursa: a.id, tinta: s.id })
          }, `= ${s.nume}?`))),
          [a.program, a.functie, a.coloana, a.echipa].map(x => h("td", {}, x)),
          h("td", {}, h("input", {
            type: "checkbox", checked: !!a.demisionat, onchange: e => {
              const bifat = e.target.checked; e.target.checked = !bifat;
              if (bifat) editeazaPersoana({ ...a, demisionat: 1 });
              else if (confirm(`${a.nume} redevine activ?`)) incearca(async () => { await api("personal/salveaza", { ...a, demisionat: false }); arata(); });
            }
          }), a.demisionat ? ` din ${ro(a.data_demisie)}` : ""),
          h("td", {}, a.de_verificat ? [h("button", { class: "mic", onclick: () => incearca(async () => { await api("personal/confirma", { id: a.id }); arata(); }) }, "Confirmă ca nou"), " "] : null,
            h("button", { class: "mic", onclick: () => editeazaPersoana(a, p) }, "Modifică"), " ",
            h("button", { class: "mic pericol", onclick: () => sterge(`Ștergi definitiv ${a.nume}?`, "personal/sterge", { id: a.id }) }, "Șterge"))))));
    };
    for (const e of [cauta, filtru]) e.addEventListener("input", deseneaza);
    deseneaza();
    return [h("div", { class: "bara" }, camp("Nume", cauta), camp("Arată", filtru),
      h("button", { class: "principal", onclick: () => editeazaPersoana({}) }, "+ Persoană nouă")), zona];
  }],

  istoric: ["Istoric importuri", async () => {
    const d = await api("importuri");
    return [h("div", { class: "card" }, h("h2", {}, "Fișiere importate"), h("p", {}, "Fiecare import este păstrat în baza de date, cu fișierul original.")),
      tabel(["Data și ora", "Fișier", "Rezultat", "Rânduri înlocuite", ""], d.importuri.map(i => h("tr", {},
        h("td", {}, i.moment), h("td", {}, i.fisier), h("td", { style: "white-space:normal;min-width:420px" }, i.rezumat), h("td", {}, i.inlocuite),
        h("td", {}, h("a", { href: "/api/import/fisier?id=" + i.id }, "Descarcă originalul"))))),
      h("h3", {}, "Arhiva registrului (rânduri înlocuite sau șterse)"),
      tabel(["Arhivat la", "Motiv", "Data turei", "Tura", "Nr. înmatriculare", "Șofer", "Foaie", "Observații", "Sursa", ""],
        d.arhiva.map(x => h("tr", {}, [x.moment, x.motiv, ro(x.data), `${x.tura} · ${x.interval}`, x.nr, x.sofer, x.foaie, x.observatii, x.sursa].map(v => h("td", {}, v)),
          h("td", {}, h("button", { class: "mic", onclick: () => incearca(async () => { await api("arhiva/restaureaza", { aid: x.aid }); mesaj("Rând restaurat."); arata(); }) }, "Restaurează")))))];
  }],

  utilaje: ["Centralizator", async () => {
    const u = await api("utilaje");
    const nume = { nr: "Nr. înmatriculare", tip: "Tip utilaj", marca: "Marca / Model", cod: "ID", coloana: "Coloana", stare: "Stare", alocare: "Alocare", observatii: "Observații", latime_plug: "Lățime plug", latime_lucru: "Lățime lucru", solid: "Solid m³", lichid: "Lichid l", front: "Front lucru", transport: "Transport m³", urg0: "Urgența 0", urg1: "Urgența 1", urg2: "Urgența 2" };
    const editeaza = x => dialog(x.cheie ? "Modifică utilajul" : "Utilaj nou",
      Object.entries(nume).map(([k, t]) => camp(t, intrare(k, x[k]))), v => api("utilaje/salveaza", { ...v, cheie: x.cheie }));
    const cauta = intrare("cauta", "", { placeholder: "caută număr, tip, ID…" });
    const zona = h("div", {});
    const deseneaza = () => {
      const q = cauta.value.trim().toUpperCase();
      zona.replaceChildren(tabel([...Object.values(nume).slice(0, 10), ""],
        u.filter(x => `${x.nr} ${x.tip} ${x.marca} ${x.cod} ${x.stare}`.toUpperCase().includes(q)).map(x => h("tr", { class: x.stare && !/^(apt|-)/i.test(x.stare.trim()) ? "atentie" : "" },
          Object.keys(nume).slice(0, 10).map(k => h("td", {}, x[k])),
          h("td", {}, h("button", { class: "mic", onclick: () => editeaza(x) }, "Modifică"), " ",
            h("button", { class: "mic pericol", onclick: () => sterge(`Ștergi ${x.nr} din centralizator?`, "utilaje/sterge", { cheie: x.cheie }) }, "Șterge"))))));
    };
    cauta.addEventListener("input", deseneaza);
    deseneaza();
    return [h("div", { class: "bara" }, camp("Caută", cauta), h("button", { class: "principal", onclick: () => editeaza({}) }, "+ Utilaj")), zona];
  }],

  tichete: ["Tichete cântar", () => paginaFise("tichete")],
  ore_mp: ["Ore MP", () => paginaFise("ore_mp")],

  export: ["Export", async () => {
    const [t, s] = await Promise.all([api("tablou"), api("setari")]);
    const erori = t.probleme.filter(p => p.nivel === "eroare");
    const descarca = ciorna => incearca(async () => {
      const r = await fetch("/api/export" + (ciorna ? "?ciorna=1" : ""));
      if (!r.ok) throw new Error((await r.json()).eroare);
      const nume = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition"))[1];
      const a = h("a", { href: URL.createObjectURL(await r.blob()), download: nume });
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    });
    const a = intrare("a", s.sezon_start, { type: "date" }), b = intrare("b", s.sezon_sfarsit, { type: "date" });
    return [h("div", { class: "card" }, h("h2", {}, "Perioada pontajului"), h("div", { class: "bara" }, camp("De la", a), camp("Până la", b),
      h("button", { onclick: () => incearca(async () => { await api("setari", { sezon_start: a.value, sezon_sfarsit: b.value }); mesaj("Perioada salvată."); }) }, "Salvează"))),
    h("div", { class: "card" }, h("h2", {}, "Export Excel"),
      h("p", {}, "Conține, pentru perioada de mai sus: sinteza (centralizator), registrul de mișcare pe luni (formatul foii „nov”), Prezenta și lista de verificări. Tichetele și orele MP rămân doar în fișe."),
      erori.length ? h("div", { class: "alerta eroare" }, `Exportul final este blocat: ${erori.length} erori de corectat.`)
        : h("div", { class: "alerta bine" }, "Nu există erori. Exportul final este disponibil."),
      h("div", { class: "bara" }, h("button", { class: "principal", disabled: erori.length > 0, onclick: () => descarca(false) }, "Export final"),
        h("button", { onclick: () => descarca(true) }, "Export ciornă (cu erorile marcate)"))),
    await foaieExcel(),
    h("div", { class: "card" }, h("h2", {}, "Verificări"), alerte(t.probleme))];
  }],
};

const litera = n => { let s = ""; while (n) { s = String.fromCharCode(65 + (n - 1) % 26) + s; n = Math.floor((n - 1) / 26); } return s; };
const pozitie = ref => { const m = /([A-Z]+)(\d+)/.exec(ref); return [Number(m[2]), [...m[1]].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0)]; };

async function foaieExcel() {
  const f = await api("export/previzualizare?foaie=" + encodeURIComponent(stare.foaie || "nov"));
  stare.foaie = f.nume;
  const celule = new Map(f.celule.map(([r, c, v, s]) => [r + ":" + c, [v, s]]));
  const unite = new Map(), ascunse = new Set();
  for (const u of f.unite) {
    const [a, b] = u.split(":").map(pozitie);
    unite.set(a.join(":"), [b[0] - a[0] + 1, b[1] - a[1] + 1]);
    for (let r = a[0]; r <= b[0]; r++) for (let c = a[1]; c <= b[1]; c++) if (r !== a[0] || c !== a[1]) ascunse.add(r + ":" + c);
  }
  const coloane = Array.from({ length: f.coloane }, (_, i) => i + 1);
  const randuri = Array.from({ length: f.randuri }, (_, i) => i + 1).map(r => {
    const id = f.rand[r];
    return h("tr", {}, h("th", { class: "nr" }, r), coloane.map(c => {
      const k = r + ":" + c;
      if (ascunse.has(k)) return null;
      const [v, s] = celule.get(k) || ["", ""];
      const [rs, cs] = unite.get(k) || [1, 1];
      const editabil = id && c === 10;
      return h("td", {
        class: "s-" + s + (id ? " editabil" : ""), rowspan: rs > 1 ? rs : null, colspan: cs > 1 ? cs : null,
        title: id && !editabil ? "dublu clic pentru a edita rândul" : null,
        ondblclick: id && !editabil ? () => incearca(() => editeazaRand(id)) : () => { }
      }, editabil ? observatii(id, v ?? "") : v ?? "");
    }));
  });
  const latimi = coloane.map(c => h("col", { style: `width:${Math.round((f.latimi[c] || 10) * 7)}px` }));
  const total = coloane.reduce((n, c) => n + Math.round((f.latimi[c] || 10) * 7), 42);
  return h("div", { class: "card" }, h("h2", {}, "Previzualizare Excel"),
    h("p", {}, "Așa va arăta fișierul exportat. Coloana „Observatii” se editează direct în celulă; pentru restul rândului faceți dublu clic."),
    h("div", { class: "excel" }, h("table", { style: `width:${total}px` }, h("colgroup", {}, h("col", { style: "width:42px" }), latimi),
      h("thead", {}, h("tr", {}, h("th", { class: "nr" }), coloane.map(c => h("th", {}, litera(c))))), h("tbody", {}, randuri))),
    h("div", { class: "foi" }, f.foi.map(n => h("button", { type: "button", class: n === f.nume ? "activ" : "", onclick: () => { stare.foaie = n; arata(); } }, n))));
}

/* previzualizarea randurilor din fisier, editabila inainte de import */
function editorImport(a, personal, optiuniFoi, optiuni) {
  const randuri = a.foi.map(f => f.detalii.map(d => {
    const el = {
      nr: intrare("nr", d.nr, { size: 12 }), sofer: intrare("sofer", d.sofer, { size: 30, list: "l-imp-" + a.token, autocomplete: "off" }),
      foaie: intrare("foaie", d.foaie, { size: 9 }), obs: intrare("obs", d.obs, { size: 30, list: "l-obs" }),
      sterge: h("input", { type: "checkbox" })
    };
    const note = h("td", { class: "note" });
    const tr = h("tr", {}, h("td", {}, el.nr), h("td", {}, el.sofer), h("td", {}, el.foaie), h("td", {}, el.obs), h("td", {}, el.sterge), note);
    return { el, tr, note };
  }));
  const rezumat = h("div", {});
  const doar = h("input", { type: "checkbox" });
  const sectiuni = a.foi.map((f, i) => {
    const titlu = h("summary", {}, f.nume);
    return { titlu, el: h("details", {}, titlu, tabel(["Nr. înmatriculare", "Șofer", "Foaie", "Observații", "Exclude", "Probleme"], randuri[i].map(r => r.tr))) };
  });
  const corecturi = i => randuri[i].map(({ el }) => ({ nr: el.nr.value, sofer: el.sofer.value, foaie: el.foaie.value, obs: el.obs.value, sterge: el.sterge.checked }));
  const filtreaza = () => { for (const g of randuri) for (const r of g) r.tr.hidden = doar.checked && !r.note.textContent; };
  let ultima = 0;
  async function verifica() {
    const n = ++ultima;
    try {
      const v = await api("import/verifica", { ...optiuni(), foi: optiuniFoi() });
      if (n !== ultima) return;
      for (const g of randuri) for (const r of g) { r.note.replaceChildren(); r.tr.className = ""; }
      const numar = a.foi.map(() => [0, 0]);
      for (const p of v.probleme) for (const [i, j] of p.pozitii) {
        const r = randuri[i][j];
        r.note.append(h("div", {}, p.mesaj));
        if (p.nivel === "eroare") r.tr.className = "eroare"; else r.tr.className ||= "atentie";
        numar[i][p.nivel === "eroare" ? 0 : 1]++;
      }
      sectiuni.forEach((s, i) => s.titlu.textContent = `${a.foi[i].nume}: ${numar[i][0]} erori, ${numar[i][1]} alerte (pe rânduri) – deschide pentru editare`);
      const erori = v.probleme.filter(p => p.nivel === "eroare"), schimbari = v.probleme.filter(p => p.cod === "inlocuire");
      rezumat.replaceChildren(h("div", { class: "alerte" },
        erori.map(p => h("div", { class: "alerta eroare" }, p.mesaj)), schimbari.map(p => h("div", { class: "alerta" }, p.mesaj)),
        erori.length ? null : h("div", { class: "alerta bine" }, "Nu sunt erori de dublare în acest import.")));
      erori.forEach(p => p.pozitii.forEach(([i]) => sectiuni[i].el.open = true));
      filtreaza();
    } catch (e) { if (n === ultima) rezumat.replaceChildren(h("div", { class: "alerta eroare" }, e.message)); }
  }
  doar.addEventListener("change", filtreaza);
  const el = h("div", {}, h("h3", {}, "Verificare și corectare înainte de import"), rezumat,
    h("label", { class: "bifa" }, doar, "Arată doar rândurile cu probleme"),
    lista("l-imp-" + a.token, personal.map(p => [p.nume])), sectiuni.map(s => s.el));
  return { el, corecturi, verifica };
}

function editeazaPersoana(a, toti) {
  const unire = a.id && toti ? h("div", { class: "bara" }, camp("Unește această persoană în:",
    h("select", { id: "tinta" }, h("option", { value: "" }, "alege…"), toti.filter(x => x.id !== a.id).map(x => h("option", { value: x.id }, x.nume)))),
    h("button", {
      type: "button", onclick: async () => {
        const t = $("#tinta").value;
        if (!t || !confirm("Unirea nu poate fi anulată din aplicație. Continui?")) return;
        await incearca(async () => { await api("personal/uneste", { sursa: a.id, tinta: t }); $("#dialog").close(); arata(); });
      }
    }, "Unește")) : null;
  dialog(a.id ? "Modifică persoana" : "Persoană nouă", [
    camp("Nume Prenume", intrare("nume", a.nume, { required: true })),
    camp("Program", alege("program", ["12h", "8h"], (a.program || "12h").trim())),
    camp("Funcția", alege("functie", [...new Set(["Sofer", "Tractorist", a.functie || "Sofer"])], a.functie || "Sofer")),
    camp("Coloana", intrare("coloana", a.coloana)),
    camp("Echipa", intrare("echipa", a.echipa)),
    h("label", { class: "bifa" }, h("input", { type: "checkbox", name: "demisionat", checked: !!a.demisionat }), "Demisionat"),
    camp("Data demisiei (gol = azi)", intrare("data_demisie", a.data_demisie, { type: "date" })),
  ], async v => {
    const r = await api("personal/salveaza", { ...v, id: a.id });
    if (r.avertisment) mesaj(r.avertisment, true);
  }, unire ? [unire] : []);
}

async function paginaFise(tabelDb) {
  const tichet = tabelDb === "tichete";
  const [f, utilaje, s] = await Promise.all([api(`${tabelDb}?arhivat=${stare.arhivat[tabelDb]}`), api("utilaje"), api("setari")]);
  const total = v => tichet ? `${v.toLocaleString("ro-RO")} kg` : hhmm(v);
  const editeaza = x => dialog(x.id ? "Modifică fișa" : "Fișă nouă", [
    camp("Data turei", intrare("data", x.data || s.sezon_start, { type: "date", required: true })),
    camp("Interval", alege("interval", INTERVALE.map(i => i[0]), x.interval)),
    camp("Nr. înmatriculare", intrare("nr", x.nr, { list: "l-nr", required: true })),
    lista("l-nr", utilaje.map(u => [u.nr, `${u.tip} ${u.cod}`])),
    tichet ? camp("Cantitate (kg)", intrare("kg", x.kg, { required: true, inputmode: "decimal" }))
      : [camp("Ore motor pornit (hh:mm)", intrare("ore", x.id ? hhmm(x.minute) : "", { required: true })),
      camp("Index pornire", intrare("index_pornire", x.index_pornire)), camp("Index oprire", intrare("index_oprire", x.index_oprire))],
    camp("Mențiune", intrare("mentiune", x.mentiune)),
  ], async v => { const r = await api(`${tabelDb}/salveaza`, { ...v, id: x.id }); if (r.avertisment) mesaj(r.avertisment, true); });
  const arhiva = stare.arhivat[tabelDb];
  return [h("div", { class: "bara" },
    h("button", { class: "principal", onclick: () => editeaza({}) }, "+ Fișă nouă"),
    h("button", { onclick: () => { stare.arhivat[tabelDb] = arhiva ? 0 : 1; arata(); } }, arhiva ? "Arată fișele active" : "Arată arhiva"),
    h("b", {}, `${arhiva ? "Arhivă" : "Active"}: ${f.randuri.length} fișe · total ${total(f.total)}`)),
  tabel(["Data", "Interval", "Tip utilaj", "Marca / Model", "ID", "Nr. înmatriculare", ...(tichet ? ["Cantitate (kg)"] : ["Ore MP", "Index pornire", "Index oprire"]), "Mențiune", ""],
    f.randuri.map(x => h("tr", { class: x.in_centralizator ? "" : "atentie" },
      [ro(x.data), x.interval, x.tip, x.marca, x.cod].map(v => h("td", {}, v)),
      h("td", {}, x.nr, x.in_centralizator ? null : h("span", { class: "eticheta rosu" }, "nu e în centralizator")),
      (tichet ? [x.kg] : [hhmm(x.minute), x.index_pornire, x.index_oprire]).map(v => h("td", {}, v)),
      h("td", {}, x.mentiune),
      h("td", {}, h("button", { class: "mic", onclick: () => editeaza(x) }, "Modifică"), " ",
        h("button", { class: "mic", onclick: () => incearca(async () => { await api(`${tabelDb}/arhiveaza`, { id: x.id, arhivat: !arhiva }); arata(); }) }, arhiva ? "Reactivează" : "Arhivează"), " ",
        h("button", { class: "mic pericol", onclick: () => sterge(`Ștergi definitiv fișa pentru ${x.nr}?`, `${tabelDb}/sterge`, { id: x.id }) }, "Șterge"))))),
  h("h3", {}, "Total pe utilaj"),
  tabel(["Nr. înmatriculare", "Tip utilaj", "Fișe", "Total"], f.pe_utilaj.map(t => h("tr", {}, [t.nr, t.tip, t.fise, total(t.total)].map(v => h("td", {}, v)))))];
}

function cardImport(a, personal, laSchimbare) {
  const tipuri = { centralizator: "Centralizator utilaje", personal: "Listă de personal", registru: "Registru de mișcare", principal: "Fișier principal (personal, registru, tichete, ore)" };
  const info = [];
  if (a.tip === "centralizator") info.push(`${a.nr_utilaje} utilaje.`);
  if (a.tip === "personal") info.push(`${a.nr_personal} nume.`);
  if (a.tip === "principal") info.push(`${a.nr_personal} persoane, ${a.nr_tichete} tichete, ${a.nr_ore} fișe ore MP.`);
  if (a.foi.length) info.push(`${a.foi.length} ture, ${a.foi.reduce((n, f) => n + f.randuri, 0)} rânduri.`);
  const col = intrare("coloana", a.coloana, { size: 3 });
  const istoric = h("input", { type: "checkbox", checked: true });
  const foi = a.foi.map(f => {
    const el = {
      ignora: h("input", { type: "checkbox", checked: true }),
      data: intrare("data", f.data, { type: "date" }),
      interval: alege("interval", INTERVALE.map(([i, t]) => [i, `${t} · ${i}`]), f.interval),
      coloana: intrare("coloana", f.coloana, { size: 3, placeholder: a.tip === "principal" ? "mixt" : "" }),
    };
    const note = [...f.note];
    if (f.existente) note.push(`${f.existente} rânduri existente trec în arhivă și sunt înlocuite.`);
    if (f.lipsa_centralizator.length) note.push("Nu sunt în centralizator: " + f.lipsa_centralizator.join(", "));
    return {
      el, rand: h("tr", { class: f.lipsa_centralizator.length ? "atentie" : "" },
        h("td", {}, el.ignora), h("td", {}, f.nume), h("td", {}, el.data), h("td", {}, el.interval), h("td", {}, el.coloana),
        h("td", {}, f.randuri), h("td", { style: "white-space:normal" }, note.map(n => h("div", {}, n))))
    };
  });
  const alegeri = a.soferi_noi.map(n => ({
    n, el: intrare("p", "", { list: "l-pers-" + a.token, placeholder: "gol = persoană nouă", size: 34, autocomplete: "off" })
  }));
  const noi = alegeri.length && !personal.length ? h("div", { class: "alerta" }, a.tip === "personal"
      ? `Personal este gol: cele ${alegeri.length} persoane din fișier vor fi adăugate.`
      : "Lista de șoferi nu este încă în baza de date. Dacă o imporți împreună cu acest fișier, se importă înaintea lui și șoferii sunt recunoscuți; cei negăsiți apar după import ca persoane noi, de verificat în Personal.")
    : alegeri.length ? h("div", {},
    h("div", { class: "alerta eroare" }, `ATENȚIE: ${alegeri.length} șoferi din fișier nu există în Personal. Pot fi persoane noi sau nume scrise altfel.`),
    h("p", {}, "Lasă câmpul gol pentru o persoană nouă. Dacă este cineva deja existent, alege numele corect."),
    lista("l-pers-" + a.token, personal.map(p => [p.nume])),
    tabel(["Nume în fișier", "Unde apare", "Este aceeași persoană cu…"], alegeri.map(({ n, el }) => h("tr", {},
      h("td", {}, n.nume, n.alta_ordine ? h("div", {}, h("span", { class: "eticheta rosu" }, `aceleași cuvinte în altă ordine: ${n.alta_ordine}`)) : null),
      h("td", { style: "white-space:normal" }, n.unde.slice(0, 3).join(", ") + (n.unde.length > 3 ? " …" : "")),
      h("td", {}, el, n.sugestii.map(s => h("button", { type: "button", class: "mic", onclick: () => { el.value = s; } }, `= ${s}?`)))))))
    : a.tip !== "centralizator" ? h("div", { class: "alerta bine" }, "Toți șoferii din fișier există deja în Personal.") : null;
  const diferite = a.scrise_diferit.length ? h("div", {},
    h("div", { class: "alerta" }, `NUME SCRIS DIFERIT: ${a.scrise_diferit.length}. Vor fi trecute normal, ca în coloana din dreapta.`),
    tabel(["Scris în fișier", "Unde apare", "Trecut ca"], a.scrise_diferit.map(d => h("tr", {},
      h("td", { style: "white-space:pre" }, d.fisier), h("td", {}, d.unde), h("td", {}, d.trecut))))) : null;
  const rezultat = h("div", {});
  let editor = null;
  const optiuni = () => ({
    token: a.token, coloana: col.value, istoric: istoric.checked,
    potriviri: Object.fromEntries(alegeri.filter(x => x.el.value.trim()).map(x => [x.n.cheie, x.el.value.trim()]))
  });
  const optiuniFoi = () => foi.map(({ el }, i) => ({ ignora: !el.ignora.checked, data: el.data.value, interval: el.interval.value, tura: INTERVALE.find(x => x[0] === el.interval.value)[1], coloana: el.coloana.value !== a.foi[i].coloana ? el.coloana.value : "", randuri: editor ? editor.corecturi(i) : null }));
  const importa = async () => {
    try {
      const r = await api("import/confirma", { ...optiuni(), foi: optiuniFoi() });
      card.importat = true;
      card.classList.add("importat");
      for (const e of card.querySelectorAll("input, select")) if (!rezultat.contains(e)) e.disabled = true;
      const ids = new Set(r.probleme.flatMap(p => p.ids)), ramase = h("div", {});
      const arataRamase = lista => ramase.replaceChildren(h("h3", {}, "Probleme rămase (se pot edita)"), alerte(lista, dupaImport));
      const dupaImport = async () => arataRamase((await api("tablou")).probleme.filter(p => p.ids.some(i => ids.has(i))));
      if (r.probleme.length) arataRamase(r.probleme);
      rezultat.replaceChildren(h("h3", {}, "Importat"), ...r.mesaje.map(m => h("div", { class: "alerta bine" }, m)),
        r.angajati_noi.length ? h("div", { class: "alerta" }, `Persoane noi, de verificat în Personal (${r.angajati_noi.length}): ${r.angajati_noi.join(", ")}`) : "",
        ramase);
      return r;
    } catch (e) {
      rezultat.replaceChildren(h("div", { class: "alerta eroare" }, "Nu s-a importat: " + e.message));
      return null;
    }
  };
  if (foi.length) {
    editor = editorImport(a, personal, optiuniFoi, optiuni);
    let intarziere;
    const reverifica = () => { clearTimeout(intarziere); intarziere = setTimeout(editor.verifica, 400); };
    editor.el.addEventListener("change", reverifica);
    for (const e of [...foi.flatMap(f => Object.values(f.el)), ...alegeri.map(x => x.el)]) e.addEventListener("change", reverifica);
    editor.verifica();
  }
  const scoate = h("button", { type: "button", class: "mic pericol", title: "Nu importa acest fișier", onclick: () => { card.remove(); laSchimbare(); } }, "Scoate");
  const card = h("div", { class: "card" }, h("div", { class: "bara", style: "justify-content:space-between" },
      h("h2", { style: "margin:0" }, `${a.fisier}`), scoate),
    h("div", { class: "alerta bine" }, `Am recunoscut: ${tipuri[a.tip]}${a.citit_de === "ai" ? " (citit de Asistentul AI)" : a.citit_de === "format" ? ` (după formatul învățat din „${a.format_fisier}”, fără AI, gratuit)` : ""}. ${info.join(" ")}`),
    a.citit_de === "format" ? h("div", { class: "alerta" }, "Verifică data, tura și coloana fiecărei foi înainte de import: programul le-a dedus din numele foilor și al fișierului.") : null,
    a.ai ? h("div", { class: "alerta" }, "Asistentul AI: " + a.ai + " Verifică previzualizarea înainte de import.") : null,
    a.fara_centralizator ? h("div", { class: "alerta" }, "Centralizatorul de utilaje nu este încă în baza de date. Alege-l împreună cu acest fișier: se importă primul.") : null,
    a.tip === "personal" ? h("div", { class: "bara" }, camp("Coloana pentru toți (gol = din fișier)", col)) : null,
    a.nr_istoric ? h("label", { class: "bifa" }, istoric, `Păstrează în baza de date și registrul vechi din fișier (${a.nr_istoric} rânduri)`) : null,
    foi.length ? tabel(["Import", "Foaia", "Data turei", "Tura · interval", "Col.", "Rânduri", "Observații"], foi.map(f => f.rand)) : null,
    diferite, noi, editor ? editor.el : null, rezultat);
  Object.assign(card, { importa, tip: a.tip, token: a.token, citit_de: a.citit_de });
  return card;
}


/* ------------------------------------------------------------ asistentul AI */
const AI = { deschis: false, temporizator: null, vazute: -1, elemente: null };
const bani = v => `$${(v || 0).toFixed((v || 0) < 1 ? 4 : 2)}`;
const tokeni = n => (n || 0).toLocaleString("ro-RO");

function cadruAI() {
  if (AI.elemente) return AI.elemente;
  const discutie = h("div", { class: "discutie" }), stareEl = h("div", { class: "stare" });
  const text = h("textarea", { placeholder: "Întreabă ceva sau cere o verificare… (Ctrl+Enter trimite)" });
  const model = h("select", {}), cheie = intrare("cheie", "", { type: "password", placeholder: "sk-ant-…", autocomplete: "off" });
  const infoCheie = h("span", {}), costuri = h("div", {});
  const trimite = adanc => incearca(async () => {
    const t = text.value.trim() || (adanc ? "Fă o verificare completă a datelor din sezonul curent și spune-mi tot ce nu este corect." : "");
    await api("ai/trimite", { text: t, adanc });
    text.value = "";
    await incarcaAI();
  });
  text.addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); trimite(false); } });
  const el = $("#ai");
  el.replaceChildren(
    h("div", { class: "cap" }, h("b", {}, "Asistent AI"), h("button", { type: "button", class: "mic", onclick: inchideAI }, "Închide ✕")),
    discutie, stareEl,
    h("div", { class: "scrie" }, text, h("div", { class: "bara", style: "margin:0" },
      h("button", { type: "button", class: "principal", onclick: () => trimite(false) }, "Trimite"),
      h("button", { type: "button", title: "Verifică registrul, personalul și centralizatorul și listează ce nu e corect", onclick: () => trimite(true) }, "Verificare completă"),
      h("button", { type: "button", class: "pericol", onclick: () => { if (confirm("Ștergi discuția? Costul total rămâne înregistrat.")) incearca(async () => { await api("ai/nou", {}); await incarcaAI(); }); } }, "Conversație nouă"))),
    h("details", {}, h("summary", {}, "Setări și consum"), costuri,
      h("div", { class: "formular" }, camp("Model", model), camp("Cheie API Anthropic", cheie)), infoCheie,
      h("div", { class: "bara", style: "margin-top:8px" },
        h("button", { type: "button", onclick: () => incearca(async () => { await api("ai/setari", { model: model.value, cheie: cheie.value }); cheie.value = ""; mesaj("Setări AI salvate."); await incarcaAI(); }) }, "Salvează"),
        h("button", { type: "button", class: "pericol mic", onclick: () => incearca(async () => { await api("ai/setari", { sterge_cheia: true }); await incarcaAI(); }) }, "Șterge cheia"))));
  AI.elemente = { discutie, stareEl, model, infoCheie, costuri };
  return AI.elemente;
}

function deseneazaAI(c) {
  const e = cadruAI();
  const jos = e.discutie.scrollHeight - e.discutie.scrollTop - e.discutie.clientHeight < 40;
  e.discutie.replaceChildren(...(c.mesaje.length ? c.mesaje.map(m => h("div", { class: "bula " + m.rol }, m.text,
    m.rol === "assistant" && m.consum ? h("div", { class: "consum" },
      `Consumul întrebării: ${m.consum.apeluri} apel${m.consum.apeluri === 1 ? "" : "uri"} · intrare ${tokeni(m.consum.intrare)} tokeni` +
      (m.consum.cache_citit ? ` + ${tokeni(m.consum.cache_citit)} din cache` : "") +
      (m.consum.cache_scris ? ` + ${tokeni(m.consum.cache_scris)} scriși în cache` : "") +
      ` · ieșire ${tokeni(m.consum.iesire)} tokeni · ≈ ${bani(m.consum.cost)}`) : null))
    : [h("div", { class: "bula assistant" }, "Bună! Sunt asistentul AI. Pot face o verificare suplimentară a registrului, personalului și centralizatorului, pot citi fișierele Excel pe care programul nu le recunoaște și pot discuta cu tine despre ce nu este corect. Apasă „Verificare completă” sau scrie o întrebare.")]));
  if (jos || c.lucreaza) e.discutie.scrollTop = e.discutie.scrollHeight;
  e.stareEl.className = "stare" + (c.eroare ? " eroare" : "");
  e.stareEl.textContent = c.lucreaza ? (c.pas || "Asistentul lucrează…") : c.eroare ? "Eroare: " + c.eroare
    : !c.setari.sdk_instalat ? "Lipsește biblioteca anthropic: închide aplicația și rulează  python -m pip install anthropic"
    : !c.setari.are_cheie ? "Introdu cheia API Anthropic în „Setări și consum” (mai jos)." : "";
  e.model.replaceChildren(...c.setari.modele.map(m => h("option", { value: m.id, selected: m.id === c.setari.model },
    `${m.eticheta} – $${m.pret[0]} / $${m.pret[1]} pe 1M tokeni (intrare / ieșire)` +
    (m.pret_lung ? `, $${m.pret_lung[0]} / $${m.pret_lung[1]} peste 100.000 tokeni pe cerere` : ""))));
  e.infoCheie.textContent = c.setari.cheie_mascata ? `Cheie salvată: ${c.setari.cheie_mascata}` : "Nicio cheie salvată.";
  e.costuri.replaceChildren(h("p", {}, `Conversația curentă: ${c.intrebari} întrebări · ≈ ${bani(c.cost_conversatie)}. Total de la instalare: ≈ ${bani(c.cost_total)}.`),
    h("p", {}, "Prețurile sunt cele publice ale Anthropic, în dolari; costul real apare în contul Anthropic."));
  const buton = $("#buton-ai");
  buton.classList.toggle("lucreaza", !!c.lucreaza);
  const raspunsuri = c.mesaje.filter(m => m.rol === "assistant").length;
  if (AI.vazute < 0 || AI.deschis) AI.vazute = raspunsuri;
  buton.classList.toggle("nou", !AI.deschis && raspunsuri > AI.vazute);
}

async function incarcaAI() {
  clearTimeout(AI.temporizator);
  const c = await api("ai/conversatie");
  deseneazaAI(c);
  if (c.lucreaza) AI.temporizator = setTimeout(() => incarcaAI().catch(() => { }), 1500);
  return c;
}
function deschideAI() { AI.deschis = true; cadruAI(); $("#ai").hidden = false; incearca(incarcaAI); }
function inchideAI() { AI.deschis = false; $("#ai").hidden = true; }
async function intreabaAI(text, adanc = false) {
  await api("ai/trimite", { text, adanc });
  deschideAI();
}
$("#buton-ai").addEventListener("click", () => AI.deschis ? inchideAI() : deschideAI());
incarcaAI().catch(() => { });

let cerere = 0, afisata = "";
async function arata() {
  const n = ++cerere;
  $("#meniu").replaceChildren(...Object.entries(PAGINI).map(([k, [t]]) =>
    h("button", { class: k === stare.pagina ? "activ" : "", onclick: () => { stare.pagina = k; location.hash = k; arata(); } }, t)));
  await incearca(async () => {
    const continut = await PAGINI[stare.pagina][1]();
    if (n !== cerere) return;
    const zone = () => [document.scrollingElement, ...document.querySelectorAll("#pagina .tabel, #pagina .excel")];
    const pozitii = afisata === stare.pagina ? zone().map(e => [e.scrollLeft, e.scrollTop]) : [];
    $("#pagina").replaceChildren(...continut.filter(Boolean));
    zone().forEach((e, i) => pozitii[i] && e.scrollTo(...pozitii[i]));
    afisata = stare.pagina;
  });
}

window.addEventListener("hashchange", () => {
  const p = location.hash.slice(1);
  if (PAGINI[p] && p !== stare.pagina) { stare.pagina = p; arata(); }
});
if (PAGINI[location.hash.slice(1)]) stare.pagina = location.hash.slice(1);
arata();
