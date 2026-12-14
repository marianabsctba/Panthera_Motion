"use strict";

const $ = (s) => document.querySelector(s);
const estado = { formato: "16:9", qualidade: "rascunho", duracao: 2, tema: "", catalogo: null, arquivo: null };

const ROTULO_ESTADO = {
  fila: "Na fila", gerando: "Gerando", baixando: "Finalizando",
  pronto: "Pronto", erro: "Erro", cancelado: "Cancelado",
};

async function api(caminho, opcoes = {}) {
  const r = await fetch(caminho, opcoes);
  let corpo = null;
  try { corpo = await r.json(); } catch { /* sem corpo */ }
  if (!r.ok) {
    const det = corpo && corpo.detail;
    const msg = typeof det === "string" ? det : Array.isArray(det) ? det.map((d) => d.msg).join("; ") : `Erro ${r.status}`;
    throw new Error(msg);
  }
  return corpo;
}

function el(tag, props = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null) e.setAttribute(k, v);
  }
  for (const f of filhos) e.append(f);
  return e;
}

function segmentos(container, opcoes, chave, aoMudar) {
  container.replaceChildren();
  for (const op of opcoes) {
    const b = el("button", { type: "button", "aria-pressed": String(estado[chave] === op.valor) }, op.rotulo);
    b.addEventListener("click", () => {
      estado[chave] = op.valor;
      container.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      if (aoMudar) aoMudar();
      atualizarResumo();
    });
    container.append(b);
  }
}

function atualizarResumo() {
  const c = estado.catalogo;
  if (!c) return;
  const [w, h] = c.resolucoes[estado.qualidade][estado.formato];
  const q = c.qualidades.find((x) => x.id === estado.qualidade);
  $("#dica-qualidade").textContent = q ? q.dica : "";
  $("#resumo").textContent = `${w} × ${h} px · ${estado.duracao} s · ${c.fps} quadros por segundo`;
}

async function carregarCatalogo() {
  const c = await api("/api/catalogo");
  estado.catalogo = c;

  const temas = $("#temas");
  for (const t of c.temas) {
    const b = el("button", { type: "button", class: "chip", "aria-pressed": "false" }, t.rotulo);
    b.addEventListener("click", () => {
      estado.tema = t.id;
      temas.querySelectorAll(".chip").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      $("#prompt").value = t.prompt;
    });
    temas.append(b);
  }
  for (const cam of c.cameras) $("#camera").append(el("option", { value: cam.id }, cam.rotulo));
  for (const es of c.estilos) $("#estilo").append(el("option", { value: es.id }, es.rotulo));
  $("#negativo").value = c.negativo_padrao;

  segmentos($("#formatos"), c.formatos.map((f) => ({ valor: f, rotulo: f })), "formato");
  segmentos($("#qualidades"), c.qualidades.map((q) => ({ valor: q.id, rotulo: q.nome })), "qualidade");
  segmentos($("#duracoes"), c.duracoes.map((d) => ({ valor: d, rotulo: `${d} s` })), "duracao");
  atualizarResumo();
}

// ---------- foto ----------
function escolherArquivo(arq) {
  if (!arq) return;
  if (!/^image\/(png|jpeg|webp)$/.test(arq.type)) {
    $("#erro-form").textContent = "Use uma foto JPG, PNG ou WEBP.";
    return;
  }
  $("#erro-form").textContent = "";
  estado.arquivo = arq;
  const previa = $("#previa");
  if (previa.src) URL.revokeObjectURL(previa.src);
  previa.src = URL.createObjectURL(arq);
  previa.hidden = false;
  $("#soltar-texto").hidden = true;
}

function ligarSoltar() {
  const zona = $("#soltar");
  $("#foto").addEventListener("change", (e) => escolherArquivo(e.target.files[0]));
  zona.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("#foto").click(); } });
  ["dragenter", "dragover"].forEach((ev) => zona.addEventListener(ev, (e) => { e.preventDefault(); zona.classList.add("arrastando"); }));
  ["dragleave", "drop"].forEach((ev) => zona.addEventListener(ev, (e) => { e.preventDefault(); zona.classList.remove("arrastando"); }));
  zona.addEventListener("drop", (e) => escolherArquivo(e.dataTransfer.files[0]));
}

// ---------- gerar ----------
async function enviar(e) {
  e.preventDefault();
  const erro = $("#erro-form");
  erro.textContent = "";
  if (!estado.arquivo) { erro.textContent = "Escolha uma foto primeiro."; return; }
  if (!$("#prompt").value.trim()) { erro.textContent = "Escolha um tema ou descreva a cena."; return; }

  const fd = new FormData();
  fd.append("foto", estado.arquivo);
  fd.append("prompt", $("#prompt").value);
  fd.append("negativo", $("#negativo").value);
  fd.append("formato", estado.formato);
  fd.append("qualidade", estado.qualidade);
  fd.append("duracao", String(estado.duracao));
  fd.append("semente", $("#semente").value.trim());
  fd.append("tema", estado.tema);
  fd.append("camera", $("#camera").value);
  fd.append("estilo", $("#estilo").value);

  const botao = $("#gerar");
  botao.disabled = true;
  botao.textContent = "Enviando…";
  try {
    await api("/api/gerar", { method: "POST", body: fd });
    await atualizarLista();
  } catch (err) {
    erro.textContent = err.message;
  } finally {
    botao.disabled = false;
    botao.textContent = "Gerar vídeo";
  }
}

// ---------- lista ----------
const cards = new Map();

function formatarTempo(s) {
  if (s == null) return "";
  const m = Math.floor(s / 60), r = s % 60;
  return m ? `${m} min ${String(r).padStart(2, "0")} s` : `${r} s`;
}

function montarCard(t) {
  const card = $("#tpl-card").content.firstElementChild.cloneNode(true);
  card.dataset.id = t.id;
  card.dataset.chave = "";
  return card;
}

function preencherCard(card, t) {
  const p = t.parametros;
  const chave = [t.estado, t.etapa, t.progresso, t.erro, t.video, t.tempo_geracao].join("|");
  if (card.dataset.chave === chave) return;
  const estadoAnterior = card.dataset.estado;
  card.dataset.chave = chave;
  card.dataset.estado = t.estado;

  const midia = card.querySelector(".midia");
  midia.style.aspectRatio = `${p.largura} / ${p.altura}`;
  if (t.estado === "pronto" && t.video) {
    if (estadoAnterior !== "pronto") {
      midia.replaceChildren(el("video", { src: t.video, controls: "", loop: "", muted: "", playsinline: "", preload: "metadata", poster: t.foto }));
    }
  } else if (!midia.querySelector("img")) {
    midia.replaceChildren(el("img", { src: t.foto, alt: "Foto de origem", class: "esperando", loading: "lazy" }));
  }

  const selo = card.querySelector(".selo");
  selo.className = `selo ${t.estado}`;
  selo.textContent = ROTULO_ESTADO[t.estado] || t.estado;
  card.querySelector(".tempo").textContent = t.tempo_geracao != null ? formatarTempo(t.tempo_geracao) : "";
  card.querySelector(".texto").textContent = p.prompt;
  card.querySelector(".texto").title = p.prompt;

  const ativo = ["fila", "gerando", "baixando"].includes(t.estado);
  const barra = card.querySelector(".barra");
  barra.hidden = !ativo;
  const temPct = t.progresso != null && t.estado === "gerando" && t.etapa === "Gerando o movimento";
  barra.classList.toggle("indeterminada", ativo && !temPct);
  barra.firstElementChild.style.width = temPct ? `${Math.round(t.progresso * 100)}%` : "";

  const etapa = card.querySelector(".etapa");
  etapa.className = "etapa";
  if (t.estado === "erro" || t.estado === "cancelado") {
    etapa.textContent = t.erro || "";
    if (t.estado === "erro") etapa.classList.add("erro");
  } else if (ativo) {
    etapa.textContent = (t.etapa || "") + (temPct ? ` · ${Math.round(t.progresso * 100)}%` : "");
  } else {
    etapa.textContent = "";
  }
  card.querySelector(".detalhes").textContent =
    `${p.formato} · ${p.largura}×${p.altura} · ${p.duracao} s · semente ${p.semente}`;

  const acoes = card.querySelector(".acoes");
  acoes.replaceChildren();
  if (t.estado === "pronto" && t.video) {
    acoes.append(el("a", { href: `${t.video}?baixar=1`, download: "" }, "Baixar"));
  }
  if (ativo) {
    acoes.append(el("button", { type: "button", onclick: () => acao(`/api/trabalhos/${t.id}/cancelar`, "POST") }, "Cancelar"));
  } else {
    acoes.append(el("button", { type: "button", onclick: () => acao(`/api/trabalhos/${t.id}/repetir`, "POST") }, "Gerar de novo"));
    acoes.append(el("button", { type: "button", class: "perigo", onclick: () => apagar(t.id) }, "Apagar"));
  }
}

async function acao(url, metodo) {
  try { await api(url, { method: metodo }); } catch (e) { alert(e.message); }
  atualizarLista();
}

async function apagar(id) {
  if (!confirm("Apagar este vídeo e a foto dele deste computador?")) return;
  await acao(`/api/trabalhos/${id}`, "DELETE");
}

async function atualizarLista() {
  let lista;
  try { lista = await api("/api/trabalhos"); } catch { return; }
  const container = $("#lista");
  $("#vazio").hidden = lista.length > 0;
  const vistos = new Set();
  lista.forEach((t, i) => {
    vistos.add(t.id);
    let card = cards.get(t.id);
    if (!card) { card = montarCard(t); cards.set(t.id, card); }
    preencherCard(card, t);
    if (container.children[i] !== card) container.insertBefore(card, container.children[i] || null);
  });
  for (const [id, card] of cards) {
    if (!vistos.has(id)) { card.remove(); cards.delete(id); }
  }
  return lista;
}

async function atualizarEstado() {
  const box = $("#status"), txt = $("#status-texto");
  try {
    const s = await api("/api/estado");
    if (s.motor_online) {
      const faltando = Object.entries(s.modelos || {}).filter(([, ok]) => !ok).map(([k]) => k);
      box.className = faltando.length ? "status fora" : "status ok";
      txt.textContent = faltando.length
        ? `Motor sem arquivos: ${faltando.join(", ")}`
        : `Motor local pronto · ${s.gpu ? s.gpu.replace(/^cuda:\d+\s*/, "").split(":")[0] : "GPU"} · ${s.vram_total_gb} GB`;
    } else {
      box.className = "status fora";
      txt.textContent = "Motor desligado. Rode o start.ps1";
    }
    $("#armazenamento").textContent = `${s.armazenamento.usado_gb} de ${s.armazenamento.limite_gb} GB usados`;
  } catch {
    box.className = "status fora";
    txt.textContent = "App fora do ar";
  }
}

async function ciclo() {
  const lista = await atualizarLista();
  const ativos = (lista || []).some((t) => ["fila", "gerando", "baixando"].includes(t.estado));
  setTimeout(ciclo, ativos ? 1500 : 5000);
}

ligarSoltar();
$("#form").addEventListener("submit", enviar);
carregarCatalogo().catch((e) => { $("#erro-form").textContent = e.message; });
atualizarEstado();
setInterval(atualizarEstado, 10000);
ciclo();
