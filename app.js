// Načte data.json a vykreslí vybraný měsíc
const NEWS_SHOWN = 9;
const $ = (id) => document.getElementById(id);

// Vytvoří element (text se vkládá bezpečně, ne jako HTML)
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function link(text, url) {
  const a = el("a", text);
  if (/^https?:\/\//.test(url)) a.href = url;
  a.target = "_blank";
  a.rel = "noopener";
  return a;
}

// Odkazy na jednotlivé recenze i se známkou
function reviewLinks(item) {
  const box = el("div", undefined, "meta");
  item.reviews.forEach((r, i) => {
    if (i) box.append(" · ");
    box.append(link(`${r.source} ${r.score}/100`, r.link));
  });
  return box;
}

function renderWinner(id, label, ranking) {
  const box = $(id);
  box.replaceChildren(el("div", label, "label"));
  if (!ranking.length) {
    box.append(el("p", "Zatím žádná ohodnocená recenze."));
    return;
  }
  const [first, ...rest] = ranking;
  box.append(el("div", first.name, "winner"), el("div", `${first.points} b.`, "points"), reviewLinks(first));
  const list = el("ol");
  list.start = 2;
  rest.forEach((item) => {
    const row = el("li", `${item.name} – ${item.points} b.`);
    row.append(reviewLinks(item));
    list.append(row);
  });
  box.append(list);
}

function renderNews(news) {
  const cards = news.slice(0, NEWS_SHOWN).map((n) => {
    const card = el("article", undefined, "card");
    const title = el("h3");
    title.append(link(n.title, n.link));
    card.append(title, el("p", n.summary), el("div", `${n.source} · ${n.date}`, "meta"));
    return card;
  });
  $("news").replaceChildren(...(cards.length ? cards : [el("p", "Zatím nic.")]));
}

function monthName(key) {
  const [year, month] = key.split("-");
  return new Date(year, month - 1).toLocaleDateString("cs-CZ", { month: "long", year: "numeric" });
}

function render(month) {
  renderWinner("phones", "📱 Telefon měsíce", month.phones);
  renderWinner("laptops", "💻 Notebook měsíce", month.laptops);
  renderNews(month.news);
}

async function start() {
  try {
    const response = await fetch("data.json", { cache: "no-store" });
    if (!response.ok) throw new Error(response.status);
    const data = await response.json();
    const keys = Object.keys(data.months).sort().reverse();

    keys.forEach((key) => $("month").append(new Option(monthName(key), key)));
    $("month").addEventListener("change", (e) => render(data.months[e.target.value]));
    $("status").textContent = keys.length ? "" : "Data se ještě nestáhla. Spusť aktualizaci podle návodu.";
    render(keys.length ? data.months[keys[0]] : { phones: [], laptops: [], news: [] });
    if (data.updated) $("updated").textContent = `Naposledy aktualizováno: ${data.updated}`;
  } catch (error) {
    $("status").textContent = "Nepodařilo se načíst data.json.";
    console.error(error);
  }
}

start();
