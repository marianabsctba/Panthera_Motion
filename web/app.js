"use strict";

const $ = (s) => document.querySelector(s);
const estado = { formato: "16:9", qualidade: "rapida", duracao: 2, tema: "", catalogo: null, arquivo: null, juntar: [], vozes: [], boca: false };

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
  ligarContinuar(card);
  ligarFalar(card);
  return card;
}

// ---------- fazer falar ----------
function ligarFalar(card) {
  const form = card.querySelector("form.falar");
  const sel = form.querySelector(".falar-voz");
  for (const v of estado.vozes) sel.append(el("option", { value: v.id }, v.rotulo));
  const atraso = form.querySelector(".falar-atraso");
  atraso.addEventListener("input", () => { form.querySelector(".falar-atraso-valor").textContent = `${virgula(atraso.value / 10, 1)} s`; });
  form.querySelector(".fechar").addEventListener("click", () => { form.hidden = true; });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const erro = form.querySelector(".erro-form");
    erro.textContent = "";
    const fd = new FormData();
    fd.append("texto", form.querySelector("textarea").value);
    fd.append("voz_id", sel.value);
    fd.append("atraso", String(atraso.value / 10));
    const botao = form.querySelector("button[type=submit]");
    botao.disabled = true;
    try {
      await api(`/api/trabalhos/${card.dataset.id}/falar`, { method: "POST", body: fd });
      form.hidden = true;
      form.querySelector("textarea").value = "";
      await atualizarLista();
    } catch (err) {
      erro.textContent = err.message;
    } finally {
      botao.disabled = false;
    }
  });
}

function abrirFalar(card) {
  card.querySelector("form.continuar").hidden = true;
  const form = card.querySelector("form.falar");
  form.hidden = false;
  form.querySelector("textarea").focus();
}

// ---------- continuar cena ----------
function ligarContinuar(card) {
  const form = card.querySelector("form.continuar");
  const c = estado.catalogo;
  if (c) {
    const chips = form.querySelector(".chips");
    for (const t of c.temas) {
      const b = el("button", { type: "button", class: "chip" }, t.rotulo);
      b.addEventListener("click", () => { form.querySelector("textarea").value = t.continuacao || t.prompt; });
      chips.append(b);
    }
    for (const cam of c.cameras) form.querySelector(".cont-camera").append(el("option", { value: cam.id }, cam.rotulo));
    for (const es of c.estilos) form.querySelector(".cont-estilo").append(el("option", { value: es.id }, es.rotulo));
  }
  form.querySelector(".fechar").addEventListener("click", () => { form.hidden = true; });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const erro = form.querySelector(".erro-form");
    erro.textContent = "";
    const fd = new FormData();
    fd.append("prompt", form.querySelector("textarea").value);
    fd.append("camera", form.querySelector(".cont-camera").value);
    fd.append("estilo", form.querySelector(".cont-estilo").value);
    const botao = form.querySelector("button[type=submit]");
    botao.disabled = true;
    try {
      await api(`/api/trabalhos/${card.dataset.id}/continuar`, { method: "POST", body: fd });
      form.hidden = true;
      form.reset();
      await atualizarLista();
    } catch (err) {
      erro.textContent = err.message;
    } finally {
      botao.disabled = false;
    }
  });
}

function abrirContinuar(card) {
  card.querySelector("form.falar").hidden = true;
  const form = card.querySelector("form.continuar");
  form.hidden = false;
  form.querySelector("textarea").focus();
}

// ---------- juntar cenas ----------
const trabalhos = new Map();

function alternarJuntar(id) {
  const i = estado.juntar.indexOf(id);
  if (i >= 0) estado.juntar.splice(i, 1); else estado.juntar.push(id);
  desenharJuntar();
}

async function juntarSequencia(id) {
  try {
    const ids = await api(`/api/trabalhos/${id}/sequencia`);
    const prontas = ids.filter((x) => trabalhos.get(x)?.estado === "pronto");
    estado.juntar = prontas;
    desenharJuntar();
    $("#juntar").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { alert(e.message); }
}

function desenharJuntar() {
  estado.juntar = estado.juntar.filter((id) => trabalhos.get(id)?.estado === "pronto");
  const painel = $("#juntar");
  painel.hidden = estado.juntar.length === 0;
  const fila = $("#fila-cenas");
  fila.replaceChildren();
  let total = 0;
  estado.juntar.forEach((id, i) => {
    const t = trabalhos.get(id);
    total += t.parametros.duracao;
    const mover = (d) => {
      const j = i + d;
      [estado.juntar[i], estado.juntar[j]] = [estado.juntar[j], estado.juntar[i]];
      desenharJuntar();
    };
    fila.append(el("li", {},
      el("img", { src: t.foto, alt: "" }),
      el("div", { class: "rotulo" }, `${i + 1}. ${t.cena > 1 ? `Cena ${t.cena}` : "Cena 1"} · ${t.parametros.duracao} s`),
      el("div", { class: "botoes" },
        el("button", { type: "button", "aria-label": "Mover para a esquerda", disabled: i === 0 ? "" : null, onclick: () => mover(-1) }, "‹"),
        el("button", { type: "button", "aria-label": "Tirar", onclick: () => alternarJuntar(id) }, "×"),
        el("button", { type: "button", "aria-label": "Mover para a direita", disabled: i === estado.juntar.length - 1 ? "" : null, onclick: () => mover(1) }, "›"),
      ),
    ));
  });
  $("#resumo-juntar").textContent = `${estado.juntar.length} cena${estado.juntar.length === 1 ? "" : "s"} · uns ${total} s de vídeo`;
  $("#botao-juntar").textContent = estado.juntar.length > 1 ? `Juntar ${estado.juntar.length} cenas` : "Montar vídeo";
  for (const [id, card] of cards) {
    card.classList.toggle("na-fila", estado.juntar.includes(id));
    const b = card.querySelector(".botao-juntar");
    if (b) b.textContent = estado.juntar.includes(id) ? "Tirar da junção" : "Juntar";
  }
}

async function juntar() {
  const erro = $("#erro-juntar");
  erro.textContent = "";
  if (!estado.juntar.length) return;
  const fd = new FormData();
  fd.append("cenas", estado.juntar.join(","));
  const musica = $("#musica").files[0];
  if (musica) fd.append("musica", musica);
  fd.append("volume", String($("#volume").value / 100));
  fd.append("fade", $("#fade").value);
  const narracao = $("#narracao").value.trim();
  if (narracao) {
    fd.append("narracao", narracao);
    fd.append("narracao_voz", $("#narracao-voz").value);
    fd.append("narracao_velocidade", String($("#narracao-velocidade").value / 100));
    fd.append("narracao_atraso", String($("#narracao-atraso").value / 10));
  }
  const botao = $("#botao-juntar");
  botao.disabled = true;
  try {
    await api("/api/montagens", { method: "POST", body: fd });
    estado.juntar = [];
    $("#musica").value = "";
    $("#narracao").value = "";
    $("#audio-previa").hidden = true;
    $("#duracao-narracao").textContent = "";
    desenharJuntar();
    await atualizarMontagens();
  } catch (e) {
    erro.textContent = e.message;
  } finally {
    botao.disabled = false;
  }
}

const cardsMontagem = new Map();

async function atualizarMontagens() {
  let lista;
  try { lista = await api("/api/montagens"); } catch { return []; }
  $("#painel-montagens").hidden = lista.length === 0;
  const container = $("#montagens");
  const vistos = new Set();
  lista.forEach((m, i) => {
    vistos.add(m.id);
    let card = cardsMontagem.get(m.id);
    const chave = `${m.estado}|${m.erro}`;
    if (!card || card.dataset.chave !== chave) {
      const novo = el("article", { class: "card" },
        el("div", { class: "midia" }, m.video
          ? el("video", { src: m.video, controls: "", playsinline: "", preload: "metadata", poster: m.foto })
          : el("img", { src: m.foto, alt: "", class: "esperando" })),
        el("div", { class: "info" },
          el("div", { class: "linha1" },
            el("span", { class: `selo ${m.estado === "montando" ? "gerando" : m.estado}` },
              m.estado === "montando" ? "Juntando" : m.estado === "pronto" ? "Pronto" : "Erro"),
            el("span", { class: "tempo" }, m.duracao ? `${m.duracao} s` : "")),
          el("p", { class: "detalhes" }, `${m.cenas.length} cena${m.cenas.length === 1 ? "" : "s"}${m.musica ? " · com música" : ""}${m.narracao ? " · com narração" : ""}`),
          el("div", { class: "barra indeterminada", hidden: m.estado === "montando" ? null : "" }, el("div")),
          el("p", { class: "etapa erro" }, m.erro || ""),
          el("div", { class: "acoes" },
            m.video ? el("a", { href: `${m.video}?baixar=1`, download: "" }, "Baixar") : "",
            m.estado !== "montando" ? el("button", { type: "button", class: "perigo", onclick: () => apagarMontagem(m.id) }, "Apagar") : ""),
        ),
      );
      novo.dataset.chave = chave;
      if (card) card.replaceWith(novo);
      card = novo;
      cardsMontagem.set(m.id, card);
    }
    if (container.children[i] !== card) container.insertBefore(card, container.children[i] || null);
  });
  for (const [id, card] of cardsMontagem) {
    if (!vistos.has(id)) { card.remove(); cardsMontagem.delete(id); }
  }
  return lista;
}

async function apagarMontagem(id) {
  if (!confirm("Apagar este vídeo montado deste computador? As cenas continuam.")) return;
  try { await api(`/api/montagens/${id}`, { method: "DELETE" }); } catch (e) { alert(e.message); }
  atualizarMontagens();
}

// ---------- cards das gerações ----------
function preencherCard(card, t) {
  const p = t.parametros;
  const chave = [t.estado, t.etapa, t.progresso, t.erro, t.video, t.tempo_geracao, t.cena].join("|");
  if (card.dataset.chave === chave) return;
  const estadoAnterior = card.dataset.estado;
  card.dataset.chave = chave;
  card.dataset.estado = t.estado;

  const midia = card.querySelector(".midia");
  midia.style.aspectRatio = `${p.largura} / ${p.altura}`;
  if (t.estado === "pronto" && t.video) {
    if (estadoAnterior !== "pronto") {
      // video falado toca com som; os outros ficam mudos (nao tem audio)
      midia.replaceChildren(el("video", { src: t.video, controls: "", loop: t.fala ? null : "", muted: t.fala ? null : "", playsinline: "", preload: "metadata", poster: t.foto }));
    }
  } else if (!midia.querySelector("img")) {
    midia.replaceChildren(el("img", { src: t.foto, alt: "Foto de origem", class: "esperando", loading: "lazy" }));
  }

  const selo = card.querySelector(".selo");
  selo.className = `selo ${t.estado}`;
  selo.textContent = ROTULO_ESTADO[t.estado] || t.estado;
  card.querySelectorAll(".selo-cena").forEach((s) => s.remove());
  if (t.fala) selo.after(el("span", { class: "selo-cena" }, "Falando"));
  if (t.cena > 1) selo.after(el("span", { class: "selo-cena" }, `Cena ${t.cena}`));
  card.querySelector(".tempo").textContent = t.tempo_geracao != null ? formatarTempo(t.tempo_geracao) : "";
  const texto = t.fala ? `Fala: “${t.fala.texto}”` : p.prompt;
  card.querySelector(".texto").textContent = texto;
  card.querySelector(".texto").title = texto;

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
    acoes.append(el("button", { type: "button", class: "destaque", onclick: () => abrirContinuar(card) }, "Continuar cena"));
    acoes.append(el("button", { type: "button", class: "botao-juntar", onclick: () => alternarJuntar(t.id) },
      estado.juntar.includes(t.id) ? "Tirar da junção" : "Juntar"));
    if (t.cena > 1) acoes.append(el("button", { type: "button", onclick: () => juntarSequencia(t.id) }, "Juntar a sequência"));
    if (!t.fala && estado.boca) acoes.append(el("button", { type: "button", onclick: () => abrirFalar(card) }, "Fazer falar"));
  }
  if (ativo) {
    // a fala nao passa pelo motor: nao tem como cancelar no meio
    if (!t.fala) acoes.append(el("button", { type: "button", onclick: () => acao(`/api/trabalhos/${t.id}/cancelar`, "POST") }, "Cancelar"));
  } else {
    if (!t.fala) acoes.append(el("button", { type: "button", onclick: () => acao(`/api/trabalhos/${t.id}/repetir`, "POST") }, "Gerar de novo"));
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
  trabalhos.clear();
  lista.forEach((t, i) => {
    vistos.add(t.id);
    trabalhos.set(t.id, t);
    let card = cards.get(t.id);
    if (!card) { card = montarCard(t); cards.set(t.id, card); }
    preencherCard(card, t);
    if (container.children[i] !== card) container.insertBefore(card, container.children[i] || null);
  });
  for (const [id, card] of cards) {
    if (!vistos.has(id)) { card.remove(); cards.delete(id); }
  }
  desenharJuntar();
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
  const [lista, montagens] = await Promise.all([atualizarLista(), atualizarMontagens()]);
  const ativos = (lista || []).some((t) => ["fila", "gerando", "baixando"].includes(t.estado))
    || (montagens || []).some((m) => m.estado === "montando");
  setTimeout(ciclo, ativos ? 1500 : 5000);
}

// ---------- narração ----------
const virgula = (n, casas) => n.toFixed(casas).replace(".", ",");

async function carregarVozes() {
  const v = await api("/api/vozes");
  const bloco = $("#bloco-narracao");
  if (!v.disponivel) { bloco.hidden = true; return; }
  estado.vozes = v.vozes;
  estado.boca = v.boca;
  for (const voz of v.vozes) $("#narracao-voz").append(el("option", { value: voz.id }, voz.rotulo));
  $("#narracao-voz").value = v.padrao;
}

async function ouvirNarracao() {
  const texto = $("#narracao").value.trim();
  const info = $("#duracao-narracao");
  if (!texto) { info.textContent = "Escreva o que a voz fala."; return; }
  const botao = $("#ouvir-narracao");
  botao.disabled = true;
  botao.textContent = "Gerando…";
  const fd = new FormData();
  fd.append("texto", texto);
  fd.append("voz_id", $("#narracao-voz").value);
  fd.append("velocidade", String($("#narracao-velocidade").value / 100));
  try {
    const r = await api("/api/vozes/previa", { method: "POST", body: fd });
    const audio = $("#audio-previa");
    audio.src = r.audio;
    audio.hidden = false;
    audio.play().catch(() => {});
    const total = estado.juntar.reduce((s, id) => s + (trabalhos.get(id)?.parametros.duracao || 0), 0);
    const inicio = $("#narracao-atraso").value / 10;
    info.textContent = `A fala tem ${virgula(r.duracao, 1)} s` + (total && inicio + r.duracao > total
      ? ` e o vídeo uns ${total} s: encurte o texto ou junte mais cenas.`
      : ".");
  } catch (e) {
    info.textContent = e.message;
  } finally {
    botao.disabled = false;
    botao.textContent = "Ouvir";
  }
}

$("#ouvir-narracao").addEventListener("click", ouvirNarracao);
$("#narracao-velocidade").addEventListener("input", (e) => { $("#velocidade-valor").textContent = `${virgula(e.target.value / 100, 2)}×`; });
$("#narracao-atraso").addEventListener("input", (e) => { $("#atraso-valor").textContent = `${virgula(e.target.value / 10, 1)} s`; });

ligarSoltar();
$("#form").addEventListener("submit", enviar);
$("#botao-juntar").addEventListener("click", juntar);
$("#limpar-juntar").addEventListener("click", () => { estado.juntar = []; desenharJuntar(); });
$("#volume").addEventListener("input", (e) => { $("#volume-valor").textContent = `${e.target.value}%`; });
$("#fade").addEventListener("input", (e) => { $("#fade-valor").textContent = `${e.target.value} s`; });
// vozes antes da lista: os cartoes usam a lista de vozes no "Fazer falar"
Promise.all([
  carregarCatalogo().catch((e) => { $("#erro-form").textContent = e.message; }),
  carregarVozes().catch(() => { $("#bloco-narracao").hidden = true; }),
]).finally(ciclo);
atualizarEstado();
setInterval(atualizarEstado, 10000);
