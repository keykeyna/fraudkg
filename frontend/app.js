"use strict";
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const LABEL = {confirmed:"Frauduleux", suspect:"Suspect", review:"En révision", pending:"En attente", ok:"Légitime"};
const COLOR = {confirmed:"#c0392b", suspect:"#b7791f", review:"#1a56a8", pending:"#3b82f6", ok:"#1e7e4f"};
const tag = (s) => `<span class="tag t-${esc(s)}">${esc(LABEL[s] || s)}</span>`;
const SPLIT = {train: "entraînement", val: "validation", test: "test"};
const splitTag = (x) => x ? `<span class="tag t-split-${esc(x)}" title="${x === "train" ? "Score calculé sur un avis vu à l'entraînement : non évaluatif" : "Avis non utilisé pour entraîner le modèle"}">${esc(SPLIT[x] || x)}</span>` : "—";
const pct = (x) => (x == null ? "—" : Math.round(x * 100) + " %");
let TOKEN = sessionStorage.getItem("tok"), ROLE = sessionStorage.getItem("role"), NAME = sessionStorage.getItem("name");
let page = 0; const PAGE = 25; let authMode = "login"; let cy = null;

async function api(path, opt = {}) {
  const r = await fetch("/api" + path, {
    ...opt, headers: {"Content-Type": "application/json", ...(TOKEN ? {Authorization: "Bearer " + TOKEN} : {}), ...(opt.headers || {})},
  });
  const ct = r.headers.get("content-type") || "";
  const body = ct.includes("json") ? await r.json() : await r.text();
  if (r.status === 401 && TOKEN) { logout(); throw new Error("Session expirée"); }
  if (!r.ok) throw new Error(body.detail ? (Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join("; ") : body.detail) : "Erreur " + r.status);
  return body;
}

/* ---------- authentification ---------- */
// Bascule Connexion / Créer un compte : adapte le bouton, l'autocomplete et
// n'affiche la barre de robustesse qu'en mode création de compte.
function setAuthMode(mode) {
  authMode = mode;
  document.querySelectorAll("#authTabs button").forEach((x) => x.classList.toggle("active", x.dataset.m === mode));
  $("#authGo").textContent = mode === "login" ? "Se connecter" : "Créer mon compte";
  $("#authErr").hidden = true;
  const strength = $("#strength");
  if (strength) strength.hidden = mode !== "register";
  const pw = $("#p");
  if (pw) pw.setAttribute("autocomplete", mode === "register" ? "new-password" : "current-password");
}
document.querySelectorAll("#authTabs button").forEach((b) => b.onclick = () => setAuthMode(b.dataset.m));
$("#authGo").onclick = async () => {
  const u = $("#u").value.trim();
  const p = $("#p").value;
  // Garde-fou client : la politique serveur exige ≥ 8 caractères.
  if (authMode === "register" && p.length < 8) {
    $("#authErr").textContent = "Le mot de passe doit contenir au moins 8 caractères.";
    $("#authErr").hidden = false;
    return;
  }
  const body = JSON.stringify({username: u, password: p});
  try {
    if (authMode === "register") { await api("/auth/register", {method: "POST", body}); }
    const r = await api("/auth/login", {method: "POST", body});
    TOKEN = r.token; ROLE = r.role; NAME = r.username;
    sessionStorage.setItem("tok", TOKEN); sessionStorage.setItem("role", ROLE); sessionStorage.setItem("name", NAME);
    start();
  } catch (e) { $("#authErr").textContent = e.message; $("#authErr").hidden = false; }
};
function logout() { sessionStorage.clear(); TOKEN = ROLE = NAME = null; location.reload(); }
$("#logout").onclick = logout;

/* ---------- navigation ---------- */
const VIEWS = {
  admin: [["dashboard","Tableau de bord"],["alerts","Avis & alertes"],["graph","Graphe"],["models","Modèles"],["sparql","SPARQL"],["onto","Ontologie & KG"],["submit","Déposer un avis"]],
  user: [["submit","Déposer un avis"],["mine","Mes avis"]],
};
function start() {
  $("#login").hidden = true; $("#app").hidden = false; $("#who").textContent = NAME + " (" + ROLE + ")";
  $("#nav").innerHTML = VIEWS[ROLE].map(([k, l]) => `<button data-v="${k}">${esc(l)}</button>`).join("");
  $("#nav").querySelectorAll("button").forEach((b) => b.onclick = () => show(b.dataset.v));
  show(VIEWS[ROLE][0][0]);
}
async function show(v) {
  document.querySelectorAll("main > section").forEach((s) => s.hidden = s.id !== "v-" + v);
  $("#nav").querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.v === v));
  try { await ({dashboard, alerts, graph: () => {}, models, sparql, onto, submit, mine}[v])(); } catch (e) { alert(e.message); }
}

/* ---------- tableau de bord ---------- */
async function dashboard() {
  const [s, m] = await Promise.all([api("/stats"), api("/models")]);
  const d = m.dataset, st = s.by_status;
  const tbl = (rows, h) => `<table><tr><th>${h}</th><th>Alertes</th></tr>${rows.map((r) => `<tr><td>${esc(r.name)}</td><td>${r.n_alerts}</td></tr>`).join("")}</table>`;
  $("#v-dashboard").innerHTML = `<h2>Tableau de bord</h2>
   ${d && d.is_synthetic ? '<div class="warn">Jeu de données <b>synthétique</b> : démonstration uniquement, résultats sans valeur scientifique.</div>' : ""}
   <div class="grid" style="margin:12px 0">${["confirmed","suspect","review","pending","ok"].map((k) => `<div class="card stat"><b>${st[k] || 0}</b>${tag(k)}</div>`).join("")}
   <div class="card stat"><b>${s.total}</b>avis au total</div></div>
   ${Object.keys(s.by_split || {}).some((k) => k !== "none") ? `<div class="card" style="margin-bottom:12px"><h3>Répartition par partition</h3><table><tr><th>Partition</th><th>Avis</th><th>Alertes</th></tr>${["test", "val", "train"].filter((k) => (s.by_split || {})[k]).map((k) => `<tr><td>${splitTag(k)}</td><td>${s.by_split[k]}</td><td>${(s.alerts_by_split || {})[k] || 0}</td></tr>`).join("")}</table><p class="muted">Seules les partitions « test » et « validation » mesurent une vraie détection ; les scores « entraînement » sont en échantillon.</p></div>` : ""}
   <div class="grid"><div class="card"><h3>Auteurs les plus signalés</h3>${tbl(s.top_users, "Auteur")}</div>
   <div class="card"><h3>Produits les plus visés</h3>${tbl(s.top_products, "Produit")}</div></div>
   ${d ? `<div class="card" style="margin-top:12px"><h3>Traçabilité du jeu de données</h3><table>
   <tr><td>Nom / version</td><td>${esc(d.name)} · ${esc(d.version)}</td></tr><tr><td>Source</td><td>${esc(d.source_url)}</td></tr>
   <tr><td>Licence / citation</td><td>${esc(d.license)}</td></tr><tr><td>SHA-256</td><td>${esc(d.sha256 || "—")}</td></tr>
   <tr><td>Volumétrie</td><td>${d.n_nodes} avis · ${d.n_edges} arêtes · ${d.n_spam} spam</td></tr><tr><td>Limites</td><td>${esc(d.limits)}</td></tr></table></div>` : ""}`;
}

/* ---------- avis & alertes ---------- */
const PROD_FALLBACK = "/img/products/default.svg";
// Miniature de produit avec repli automatique : .jpg → .svg → image par défaut.
function prodThumb(photo, name, cls = "tthumb") {
  const src = esc(photo || PROD_FALLBACK);
  return `<img class="${cls}" src="${src}" alt="${esc(name)}" loading="lazy"
    onerror="if(this.src.endsWith('.jpg')){this.src=this.src.replace(/\\.jpg$/,'.svg');}
             else if(this.src.endsWith('.svg')&&this.src.indexOf('default.svg')<0){this.src='${PROD_FALLBACK}';}">`;
}
function reviewRows(items, withBtn = true) {
  return `<tr><th>Avis</th><th>Produit</th><th>Auteur</th><th>★</th><th>Score</th><th>Statut</th><th>Jeu</th><th>Motifs</th></tr>` + items.map((r) =>
    `<tr class="click" data-id="${esc(r.id)}"><td>${esc(r.id)}<div class="muted">${esc((r.text || "").slice(0, 60))}</div></td>
     <td>${prodThumb(r.product_photo, r.product_name)}<span class="pcell">${esc(r.product_name)}</span></td>
     <td>${esc(r.reviewer_name)}</td><td>${r.stars ?? "—"}</td><td>${pct(r.score)}</td><td>${tag(r.status)}</td><td>${splitTag(r.split)}</td><td>${r.motifs.length}</td></tr>`).join("");
}
async function alerts() {
  const q = new URLSearchParams({limit: PAGE, offset: page * PAGE, min_score: $("#fMin").value || 0});
  if ($("#fStatus").value) q.set("status", $("#fStatus").value);
  if ($("#fSource").value) q.set("source", $("#fSource").value);
  if ($("#fSplit").value) q.set("split", $("#fSplit").value);
  if ($("#fSearch").value.trim()) q.set("search", $("#fSearch").value.trim());
  const r = await api("/reviews?" + q);
  $("#tAlerts").innerHTML = reviewRows(r.items);
  $("#tAlerts").querySelectorAll("tr.click").forEach((tr) => tr.onclick = () => detail(tr.dataset.id));
  $("#pageInfo").textContent = `${r.total ? page * PAGE + 1 : 0}–${Math.min(r.total, (page + 1) * PAGE)} sur ${r.total}`;
  $("#prev").disabled = page === 0; $("#next").disabled = (page + 1) * PAGE >= r.total;
}
$("#fGo").onclick = () => { page = 0; alerts().catch((e) => alert(e.message)); };
$("#fCsv").onclick = async () => {
  const q = new URLSearchParams({min_score: $("#fMin").value || 0});
  for (const [id, k] of [["#fStatus", "status"], ["#fSource", "source"], ["#fSplit", "split"]]) if ($(id).value) q.set(k, $(id).value);
  try {
    const r = await fetch("/api/reviews/export.csv?" + q, {headers: {Authorization: "Bearer " + TOKEN}});
    if (!r.ok) throw new Error("Export impossible (" + r.status + ")");
    const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = "avis.csv"; a.click(); URL.revokeObjectURL(a.href);
  } catch (e) { alert(e.message); }
};
$("#prev").onclick = () => { page--; alerts(); }; $("#next").onclick = () => { page++; alerts(); };

async function detail(id) {
  const r = await api("/reviews/" + encodeURIComponent(id)); const ex = r.explanation, g = ex.models.gnn;
  const prodImg = r.product_photo ? prodThumb(r.product_photo, r.product_name, "dbig") : "";
  $("#mBody").innerHTML = `<h3>Avis ${esc(r.id)} ${tag(r.status)}</h3>
   ${r.text ? `<p class="muted"><i>« ${esc(r.text)} »</i></p>` : '<p class="muted">Texte non disponible dans YelpChi.mat (caractéristiques numériques seulement).</p>'}
   ${prodImg ? `<div class="dprod">${prodImg}<div><b>${esc(r.product_name)}</b><div class="muted">${esc([r.product_category, r.product_city].filter(Boolean).join(" · "))}</div></div></div>` : ""}
   <table><tr><td>Auteur / produit</td><td>${esc(r.reviewer_name)} · ${esc(r.product_name)}</td></tr>
   <tr><td>Scores</td><td>règles ${pct(ex.scores.rules)} · GNN ${pct(ex.scores.gnn)} · référence ${pct(ex.scores.baseline)}</td></tr>
   <tr><td>Partition</td><td>${splitTag(r.split)}</td></tr>
   <tr><td>Étiquette de référence</td><td>${r.label == null ? "inconnue" : r.label ? "spam" : "légitime"}</td></tr></table>
   ${r.score_is_in_sample ? '<div class="warn">Cet avis appartient à la partition d\'<b>entraînement</b> : son score a été calculé sur des données déjà vues par le modèle. Il illustre le raisonnement du modèle mais ne mesure pas sa capacité de détection.</div>' : ""}
   <h3>Pourquoi cette alerte ?</h3>
   ${ex.motifs.length ? "<b>Motifs symboliques</b><ul>" + ex.motifs.map((m) => `<li>${esc(m.label)} <span class="muted">(+${m.weight})</span></li>`).join("") + "</ul>" : ""}
   ${g ? `<b>Explication du GNN</b><p>${esc(g.summary)}</p>
     <table><tr><th>Relation</th><th>Voisins</th><th>% voisins suspects</th><th>Baisse du score si retirée</th></tr>${g.relations.map((x) => `<tr><td>${esc(x.relation)}</td><td>${x.n_neighbors}</td><td>${pct(x.suspect_neighbor_share)}</td><td>${x.score_drop_if_removed.toFixed(3)}</td></tr>`).join("")}</table>
     <table><tr><th>Caractéristique</th><th>Valeur (norm.)</th><th>Attribution</th></tr>${g.top_features.map((f) => `<tr><td>${esc(f.feature)}</td><td>${f.value.toFixed(2)}</td><td>${f.attribution.toFixed(3)}</td></tr>`).join("")}</table>
     <p class="muted">Attribution par gradient × entrée : approximation locale, pas une preuve causale.</p>` : (ex.motifs.length ? "" : '<p class="muted">Aucune explication disponible pour cet avis.</p>')}
   ${ROLE === "admin" ? `<h3>Décision</h3><select id="stSel">${Object.keys(LABEL).map((k) => `<option value="${k}" ${k === r.status ? "selected" : ""}>${LABEL[k]}</option>`).join("")}</select>
     <p><button class="btn" id="stGo">Enregistrer le statut</button> <button class="btn ghost" id="toGraph">Voir le graphe</button></p>` : ""}`;
  $("#modal").hidden = false;
  if (ROLE === "admin") {
    $("#stGo").onclick = async () => { await api(`/reviews/${encodeURIComponent(id)}/status`, {method: "PATCH", body: JSON.stringify({status: $("#stSel").value})}); $("#modal").hidden = true; alerts(); };
    $("#toGraph").onclick = () => { $("#modal").hidden = true; show("graph"); $("#gId").value = id; drawGraph(); };
  }
}
$("#mClose").onclick = () => $("#modal").hidden = true;

/* ---------- graphe (Cytoscape.js) ---------- */
async function drawGraph() {
  const id = $("#gId").value.trim(); if (!id) return;
  const g = await api("/graph/" + encodeURIComponent(id));
  if (typeof cytoscape === "undefined") { alert("Cytoscape.js non chargé (réseau requis pour le CDN)."); return; }
  const els = [...g.nodes.map((n) => ({data: {...n, id: n.id}})), ...g.edges.map((e, i) => ({data: {id: "e" + i, ...e}}))];
  if (cy) cy.destroy();
  cy = cytoscape({container: $("#cy"), elements: els, layout: {name: "cose", animate: false, padding: 20},
    style: [
      {selector: "node", style: {label: "data(label)", "font-size": 9, "text-valign": "bottom", color: "#888", width: 22, height: 22}},
      {selector: 'node[kind="review"]', style: {"background-color": (n) => COLOR[n.data("status")] || "#888"}},
      {selector: 'node[kind="user"]', style: {shape: "diamond", "background-color": "#7c2c8e", width: 28, height: 28}},
      {selector: 'node[kind="product"]', style: {shape: "round-rectangle", "background-color": "#0f8b8d", width: 28, height: 28}},
      {selector: `node[id="${g.center.replace(/"/g, "")}"]`, style: {"border-width": 4, "border-color": "#111", width: 34, height: 34}},
      {selector: "edge", style: {width: 1.2, "line-color": "#aab", label: "data(relation)", "font-size": 7, color: "#99a", "curve-style": "bezier"}},
    ]});
  cy.on("tap", 'node[kind="review"]', (ev) => detail(ev.target.data("label")));
}
$("#gGo").onclick = () => drawGraph().catch((e) => alert(e.message));

/* ---------- modèles ---------- */
async function models() {
  const m = await api("/models"); const runs = m.runs;
  const row = (n, t, src) => `<tr><td>${esc(n)}</td><td>${t.auc.toFixed(3)}</td><td>${t.average_precision != null ? t.average_precision.toFixed(3) : "—"}</td><td>${t.recall.toFixed(3)}</td><td>${t.precision != null ? t.precision.toFixed(3) : "—"}</td><td>${t.f1 != null ? t.f1.toFixed(3) : "—"}</td><td>${esc(src)}</td></tr>`;
  const gnn = runs.find((r) => r.kind === "gnn");
  let ev = null; try { ev = await api("/evaluation"); } catch (e) { /* pas encore lancée */ }
  const pm = (a) => a.mean.toFixed(3) + " ± " + a.std.toFixed(3);
  const evHtml = ev ? `<div class="card" style="margin-top:12px"><h3>Évaluation multi-graines (${ev.meta.seeds.length} graines, test)</h3>
     <table><tr><th>Modèle</th><th>AUC</th><th>AP</th><th>Rappel</th><th>Précision</th><th>F1</th></tr>${Object.entries(ev.models).map(([n, d]) => `<tr><td>${esc(n)}</td><td>${pm(d.auc)}</td><td>${pm(d.average_precision)}</td><td>${pm(d.recall)}</td><td>${pm(d.precision)}</td><td>${pm(d.f1)}</td></tr>`).join("")}</table>
     ${ev.gnn_minus_rf_auc ? `<p>AUC(GNN) − AUC(forêt) : <b>${pm(ev.gnn_minus_rf_auc)}</b> (apparié par graine)</p>` : ""}
     ${Object.keys(ev.relation_ablation_auc || {}).length ? `<p class="muted">Ablation (AUC test sans la relation) : ${Object.entries(ev.relation_ablation_auc).map(([k, v]) => esc(k) + " " + pm(v)).join(" · ")}</p>` : ""}</div>`
     : '<p class="muted">Évaluation multi-graines non lancée : <code>python -m fraudkg evaluate --seeds 5</code>.</p>';
  $("#v-models").innerHTML = `<h2>Évaluation des modèles</h2>
   <p class="muted">Découpage stratifié train/validation/test ; seuil choisi sur la validation ; métriques sur le jeu de TEST. Classes déséquilibrées : AUC, précision moyenne et rappel sont plus informatifs que l'exactitude.</p>
   <div class="tablewrap"><table><tr><th>Modèle</th><th>AUC</th><th>AP</th><th>Rappel</th><th>Précision</th><th>F1</th><th>Source</th></tr>
   ${runs.map((r) => row(r.name, r.metrics.test, "ce projet")).join("")}
   ${Object.entries(m.published).filter(([k]) => k[0] !== "_").map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v.auc}</td><td>—</td><td>${v.recall}</td><td>—</td><td>—</td><td>publié (${esc(m.published._source)})</td></tr>`).join("")}</table></div>
   ${evHtml}
   ${runs.length ? "" : '<p class="warn">Aucun entraînement : lancez <code>python -m fraudkg train</code>.</p>'}
   ${gnn ? `<div class="grid" style="margin-top:12px"><div class="card"><h3>Matrice de confusion (test)</h3><table><tr><th></th><th>Prédit légitime</th><th>Prédit spam</th></tr>
     <tr><td>Réel légitime</td><td>${gnn.confusion.tn}</td><td>${gnn.confusion.fp}</td></tr><tr><td>Réel spam</td><td>${gnn.confusion.fn}</td><td>${gnn.confusion.tp}</td></tr></table></div>
     <div class="card"><h3>Courbe d'entraînement</h3><canvas id="loss" width="560" height="200"></canvas></div></div>` : ""}
   ${m.dataset && m.dataset.is_synthetic ? '<p class="warn">Résultats obtenus sur données synthétiques : non comparables aux valeurs publiées.</p>' : ""}`;
  if (gnn && gnn.history.loss) plot($("#loss"), gnn.history.loss, gnn.history.val_auc);
}
function plot(c, a, b) {
  const x = c.getContext("2d"), W = c.width, H = c.height; x.clearRect(0, 0, W, H);
  const line = (arr, col) => { const mn = Math.min(...arr), mx = Math.max(...arr) || 1; x.strokeStyle = col; x.beginPath();
    arr.forEach((v, i) => { const px = 10 + (i / Math.max(arr.length - 1, 1)) * (W - 20), py = H - 10 - ((v - mn) / (mx - mn || 1)) * (H - 20); i ? x.lineTo(px, py) : x.moveTo(px, py); }); x.stroke(); };
  line(a, "#c0392b"); line(b, "#1e7e4f"); x.fillStyle = "#888"; x.font = "11px sans-serif"; x.fillText("rouge : loss · vert : AUC validation (échelles normalisées)", 12, 14);
}

/* ---------- SPARQL ---------- */
async function sparql() {
  if ($("#samples").children.length) return;
  const s = await api("/sparql/samples");
  $("#samples").innerHTML = s.map((x, i) => `<span class="chip" data-i="${i}">${esc(x.name)}</span>`).join("");
  $("#samples").querySelectorAll(".chip").forEach((c) => c.onclick = () => $("#q").value = s[c.dataset.i].q);
  $("#q").value = s[0].q;
}
$("#qGo").onclick = async () => {
  try {
    const t0 = performance.now(); const r = await api("/sparql", {method: "POST", body: JSON.stringify({query: $("#q").value})});
    $("#tSparql").innerHTML = `<tr>${r.vars.map((v) => `<th>${esc(v)}</th>`).join("")}</tr>` + r.rows.map((row) => `<tr>${row.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("");
    $("#qMeta").textContent = `${r.rows.length} ligne(s)${r.truncated ? " (tronqué)" : ""} · ${Math.round(performance.now() - t0)} ms`;
  } catch (e) { $("#qMeta").textContent = "Erreur : " + e.message; }
};

/* ---------- ontologie ---------- */
async function onto() {
  const ttl = await api("/ontology"); let rep = null;
  try { rep = await api("/kg/report"); } catch (e) { /* pas encore construit */ }
  $("#v-onto").innerHTML = `<h2>Ontologie RDF/OWL &amp; graphe de connaissances</h2>
   ${rep ? `<div class="card"><h3>Validation SHACL</h3><p>${rep.shacl.conforms ? "✅ conforme" : "❌ non conforme"} · ${rep.shacl.n_shapes} formes · ${rep.shacl.n_violations} violation(s) · ${rep.triples_total} triplets</p>
     <h3>Inférence</h3><pre>${esc(JSON.stringify(rep.inference_added, null, 1))}</pre><p class="muted">Vérification SQL : ${esc(JSON.stringify(rep.inference_check))}</p></div>` : '<p class="warn">KG non construit : <code>python -m fraudkg build-kg</code>.</p>'}
   <h3>Ontologie (Turtle)</h3><pre>${esc(ttl)}</pre>`;
}

/* ---------- dépôt d'avis ---------- */
async function submit() {
  const grid = $("#sProdGrid");
  $("#sProd").value = "";
  grid.innerHTML = '<p class="muted">Chargement des produits…</p>';
  let p;
  try {
    p = await api("/products");
  } catch (e) {
    grid.innerHTML = '<p class="err">Impossible de charger les produits. '
      + '<button type="button" class="btn ghost" id="sRetry">Réessayer</button></p>';
    const b = $("#sRetry"); if (b) b.onclick = submit;
    return;
  }
  if (!Array.isArray(p) || p.length === 0) {
    // Base vide (conteneur redémarré sans données démo) : on prévient l'utilisateur au lieu
    // de laisser un formulaire muet qui renvoie « Produit inconnu. » à la soumission.
    grid.innerHTML = '<p class="warn">Aucun produit n\'est disponible pour le moment. '
      + 'Réessayez dans quelques secondes, le temps que les données de démonstration se chargent. '
      + '<button type="button" class="btn ghost" id="sRetry">Réessayer</button></p>';
    const b = $("#sRetry"); if (b) b.onclick = submit;
    return;
  }
  grid.innerHTML = p.map((x) => `<button type="button" class="prod" role="radio" aria-checked="false" data-id="${esc(x.id)}">
      <img src="${esc(x.photo || "/img/products/default.svg")}" alt="${esc(x.name)}" loading="lazy">
      <span class="pname">${esc(x.name)}</span><span class="pmeta">${esc([x.category, x.city].filter(Boolean).join(" · "))}</span></button>`).join("");
  const pick = (btn) => {
    grid.querySelectorAll(".prod").forEach((b) => { const on = b === btn; b.classList.toggle("sel", on); b.setAttribute("aria-checked", on); });
    $("#sProd").value = btn.dataset.id;
  };
  grid.querySelectorAll(".prod").forEach((b) => {
    b.onclick = () => pick(b);
    const img = b.querySelector("img");
    img.addEventListener("error", function onErr() {           // .jpg absent → ancienne .svg → image par défaut
      if (/\.jpg$/.test(img.src)) img.src = img.src.replace(/\.jpg$/, ".svg");
      else { img.removeEventListener("error", onErr); img.src = "/img/products/default.svg"; }
    });
  });
  if (grid.firstElementChild) pick(grid.firstElementChild);
}
$("#sGo").onclick = async () => {
  try {
    $("#sErr").hidden = true;
    if (!$("#sProd").value) throw new Error("Choisissez d'abord un produit.");
    const r = await api("/reviews", {method: "POST", body: JSON.stringify({product_id: $("#sProd").value, stars: +$("#sStars").value, text: $("#sText").value})});
    $("#sRes").innerHTML = `<div class="card narrow" style="margin-top:12px"><h3>Avis ${esc(r.id)} déposé ${tag(r.status)}</h3>
      <p>Score automatique : <b>${pct(r.rules_score)}</b> (recommandation : ${tag(r.auto_status)})</p>
      <p>Motifs détectés : ${r.explanation.motifs.map((m) => esc(m.label)).join(", ") || "aucun"}</p>
      <p class="muted">Votre avis est publié immédiatement ; le modèle l'a classé automatiquement.</p></div>`;
    $("#sText").value = "";
  } catch (e) {
    $("#sErr").textContent = e.message; $("#sErr").hidden = false;
    if (/Produit inconnu/.test(e.message)) submit().catch(() => {});   // recharge la liste des produits
  }
};
async function mine() {
  const r = await api("/reviews/mine");
  $("#tMine").innerHTML = reviewRows(r.items);
  $("#tMine").querySelectorAll("tr.click").forEach((tr) => tr.onclick = () => detail(tr.dataset.id));
}

if (TOKEN && ROLE) start();

/* ---------- œil : afficher / cacher le mot de passe ---------- */
(function () {
  const btn = document.getElementById("eye");
  const open = document.getElementById("eye-open");
  const closed = document.getElementById("eye-closed");
  const input = document.getElementById("p");
  if (!btn || !input) return;
  btn.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    if (open) open.style.display = show ? "none" : "block";
    if (closed) closed.style.display = show ? "block" : "none";
    btn.setAttribute("aria-label", show ? "Cacher le mot de passe" : "Afficher le mot de passe");
  });
})();

/* ---------- barre de robustesse du mot de passe ---------- */
/* Quatre niveaux : Faible / Moyen / Fort / Très fort.
   Alignée sur la politique serveur (≥ 8 caractères, variété). */
(function () {
  const pw = document.getElementById("p");
  const strength = document.getElementById("strength");
  const lvl = document.getElementById("lvl");
  if (!pw || !strength || !lvl) return;
  const segs = strength.querySelectorAll(".seg");
  const crit = {
    len: document.getElementById("c-len"),
    up: document.getElementById("c-up"),
    low: document.getElementById("c-low"),
    num: document.getElementById("c-num"),
    sym: document.getElementById("c-sym"),
    variety: document.getElementById("c-var")
  };
  const ORDER = ["faible", "moyen", "fort", "tres-fort"];
  const LABELS = ["Faible", "Moyen", "Fort", "Très fort"];

  const clearSegs = () => segs.forEach((s) => { s.className = "seg"; });
  const resetCrit = () => Object.values(crit).forEach((c) => c && c.classList.remove("ok"));

  function setLevel(level) {
    clearSegs();
    lvl.className = "lvl";
    if (level <= 0) { lvl.textContent = "—"; return; }
    const tone = ORDER[level - 1];
    for (let i = 0; i < level; i++) {
      const s = segs[i];
      if (s) s.classList.add("on", "l-" + tone);
    }
    lvl.classList.add("c-" + tone);
    lvl.textContent = LABELS[level - 1];
  }

  function score(v) {
    const checks = {
      len: v.length >= 8,
      up: /[A-Z]/.test(v),
      low: /[a-z]/.test(v),
      num: /[0-9]/.test(v),
      sym: /[^A-Za-z0-9]/.test(v),
      variety: new Set(v).size >= 4
    };
    Object.keys(checks).forEach((k) => {
      const c = k === "variety" ? crit.variety : crit[k];
      if (c) c.classList.toggle("ok", checks[k] && v.length > 0);
    });

    let s = 0;
    if (v.length >= 8) s++;
    if (v.length >= 12) s++;
    if (checks.up && checks.low) s++;
    if (checks.num) s++;
    if (checks.sym) s++;

    if (v.length === 0) return 0;
    if (s <= 1) return 1;          // Faible
    if (s <= 3) return 2;          // Moyen
    if (s === 4) return 3;         // Fort
    return 4;                      // Très fort
  }

  pw.addEventListener("input", () => {
    const v = pw.value;
    if (v.length === 0) {
      clearSegs();
      resetCrit();
      lvl.className = "lvl";
      lvl.textContent = "—";
      return;
    }
    setLevel(score(v));
  });
})();

/* ---------- horloge de la barre d'état (téléphone Android) ---------- */
(function () {
  const el = document.getElementById("clock");
  if (!el) return;
  const pad = (n) => String(n).padStart(2, "0");
  const tick = () => { const d = new Date(); el.textContent = pad(d.getHours()) + ":" + pad(d.getMinutes()); };
  tick();
  setInterval(tick, 10000);
})();
