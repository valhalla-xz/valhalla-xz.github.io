const family = document.querySelector("#configuration-family");
const query = document.querySelector("#configuration-query");
const statusMessage = document.querySelector("#configuration-status");
const table = document.querySelector("#configuration-table");
const results = document.querySelector("#configuration-results");
const pagination = document.querySelector("#configuration-pagination");
const previous = document.querySelector("#configuration-previous");
const next = document.querySelector("#configuration-next");
const pageLabel = document.querySelector("#configuration-page");
const pageSize = 30;
const number = new Intl.NumberFormat("ja");
const shardCache = new Map();

let catalogue;
let families;
let matches = [];
let page = 1;
let request = 0;

async function readConfigurationFile(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`HTTP ${response.status}: ${path}`);
  return response.json();
}

function loadFamily(key) {
  if (!shardCache.has(key)) {
    shardCache.set(key, readConfigurationFile(`configurations/${key}.json`).then((rows) => {
      if (!Array.isArray(rows) || rows.length !== families.get(key).count) {
        throw new Error(`構成の件数が一致しません: ${key}`);
      }
      return rows;
    }).catch((error) => {
      shardCache.delete(key);
      throw error;
    }));
  }
  return shardCache.get(key);
}

function draw() {
  results.replaceChildren();
  const pageCount = Math.ceil(matches.length / pageSize);
  table.hidden = !pageCount;
  pagination.hidden = pageCount <= 1;
  previous.disabled = page <= 1;
  next.disabled = page >= pageCount;
  pageLabel.textContent = `${page} / ${pageCount} ページ`;
  const start = (page - 1) * pageSize;
  for (const [key, [model, processor, memory, storage, market]] of matches.slice(start, start + pageSize)) {
    const row = results.insertRow();
    const link = document.createElement("a");
    link.href = `https://psref.lenovo.com/Detail/${key}?M=${encodeURIComponent(model)}`;
    link.textContent = model;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    row.insertCell().append(link);
    for (const value of [families.get(key).name, processor, memory, storage, market]) {
      row.insertCell().textContent = value || "—";
    }
  }
}

function normalized(value) {
  return value.normalize("NFKC").trim().toUpperCase();
}

async function search() {
  if (!catalogue) return;
  const current = ++request;
  const group = family.value;
  const term = normalized(query.value);
  const model = term.replace(/\s+/g, "");
  const isGlobalPattern = /^[A-Z0-9]{4,10}$/.test(model);
  matches = [];
  page = 1;
  draw();
  if (!group && !isGlobalPattern) {
    statusMessage.textContent = "製品ファミリーを選ぶか、販売型番の先頭4文字以上を入力してください。";
    return;
  }

  const keys = group ? [group] : catalogue.prefixes[model.slice(0, 4)] || [];
  statusMessage.textContent = "構成を検索中…";
  try {
    const loaded = await Promise.all(keys.map(loadFamily));
    if (current !== request) return;
    matches = loaded.flatMap((rows, index) => rows.filter((row) =>
      group ? normalized(row.join(" ")).includes(term) : row[0].startsWith(model)
    ).map((row) => [keys[index], row]));
    statusMessage.textContent = matches.length ? `${number.format(matches.length)} 件` : "一致する構成がありません。";
    draw();
  } catch (error) {
    if (current !== request) return;
    statusMessage.textContent = "構成を読み込めませんでした。検索をやり直してください。";
    console.error(error);
  }
}

async function initialize() {
  try {
    catalogue = await readConfigurationFile("./configurations/index.json");
    families = new Map(catalogue.families.filter((item) => /^[A-Za-z0-9_]+$/.test(item.key))
      .map((item) => [item.key, item]));
    for (const item of families.values()) family.add(new Option(item.name, item.key));
    document.querySelector("#configuration-total").textContent = `${number.format(catalogue.count)} 件の販売型番`;
    const params = new URLSearchParams(window.location.search);
    const requestedFamily = params.get("family");
    if (families.has(requestedFamily)) family.value = requestedFamily;
    query.value = params.get("q") || "";
    setQueryLabel();
    if (requestedFamily && !family.value && !query.value) {
      statusMessage.textContent = "この製品ファミリーの販売型番は未収録です。";
    } else {
      await search();
    }
  } catch (error) {
    catalogue = undefined;
    statusMessage.textContent = "構成カタログの目録を読み込めませんでした。";
    console.error(error);
  }
}

function setQueryLabel() {
  document.querySelector("#configuration-query-label").textContent = family.value
    ? "販売型番・CPU・容量・販売地域" : "販売型番の先頭4文字以上";
}

document.querySelector("#configuration-form").addEventListener("submit", (event) => {
  event.preventDefault();
  search();
});
family.addEventListener("change", () => {
  setQueryLabel();
  search();
});
previous.addEventListener("click", () => {
  page -= 1;
  draw();
});
next.addEventListener("click", () => {
  page += 1;
  draw();
});
initialize();
