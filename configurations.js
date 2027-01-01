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
let oemCatalogue;
let matches = [];
let page = 1;
let request = 0;

async function readConfigurationFile(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`HTTP ${response.status}: ${path}`);
  return response.json();
}

function unpackConfigurations(data) {
  if (Array.isArray(data)) return data;
  if (!Array.isArray(data.records) || !Array.isArray(data.specs) || !Array.isArray(data.markets)) {
    throw new Error("構成ファイルの形式が無効です。");
  }
  return data.records.map(([model, spec, market]) => [model, ...data.specs[spec], data.markets[market]]);
}

function loadFamily(key) {
  if (!shardCache.has(key)) {
    shardCache.set(key, readConfigurationFile(`configurations/${key}.json`).then(unpackConfigurations).then((rows) => {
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
  for (const [key, [model, processor, memory, storage, market, source, productName]] of matches.slice(start, start + pageSize)) {
    const row = results.insertRow();
    const link = document.createElement("a");
    link.href = source || `https://psref.lenovo.com/Detail/${key}?M=${encodeURIComponent(model)}`;
    link.textContent = model;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    row.insertCell().append(link);
    const product = families.get(key);
    const description = productName ? `${product.name} · ${productName}` : product.name;
    for (const value of [description, processor, memory, storage, market]) {
      row.insertCell().textContent = value || "—";
    }
  }
}

function normalized(value) {
  return value.normalize("NFKC").trim().toUpperCase();
}

function modelCode(value) {
  return normalized(value).replace(/[\s.#/_-]/g, "");
}

async function search() {
  if (!catalogue) return;
  const current = ++request;
  const group = family.value;
  const term = normalized(query.value);
  const model = modelCode(term);
  const isGlobalPattern = /^[A-Z0-9]{4,40}$/.test(model);
  matches = [];
  page = 1;
  draw();
  if (!group && !isGlobalPattern) {
    statusMessage.textContent = "メーカーか製品ファミリーを選ぶか、販売型番の先頭4文字以上を入力してください。";
    return;
  }

  const prefix = model.slice(0, 4);
  const keys = group ? [group] : [
    ...(catalogue.prefixes[prefix] || []),
    ...(oemCatalogue.prefixes[prefix] || []),
  ];
  statusMessage.textContent = "構成を検索中…";
  try {
    const loaded = await Promise.all(keys.map(loadFamily));
    if (current !== request) return;
    matches = loaded.flatMap((rows, index) => rows.filter((row) =>
      group ? normalized(row.filter((_, i) => i !== 5).join(" ")).includes(term) : modelCode(row[0]).startsWith(model)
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
    const loaded = await Promise.allSettled([
      readConfigurationFile("./configurations/index.json"),
      readConfigurationFile("./configurations/oem-index.json"),
    ]);
    if (loaded.every((item) => item.status === "rejected")) throw loaded[0].reason;
    [catalogue, oemCatalogue] = loaded.map((item) => item.status === "fulfilled"
      ? item.value : { count: 0, families: [], prefixes: {} });
    if (loaded.some((item) => item.status === "rejected")) {
      const warning = document.querySelector("#configuration-load-warning");
      warning.textContent = "一部のメーカーの構成カタログを読み込めませんでした。";
      warning.hidden = false;
    }
    families = new Map();
    const manufacturerGroups = new Map([["メーカー", oemCatalogue.families]]);
    for (const entry of catalogue.families) {
      const group = entry.line ? `Lenovo · ${entry.line}` : "Lenovoの製品ファミリー";
      if (!manufacturerGroups.has(group)) manufacturerGroups.set(group, []);
      manufacturerGroups.get(group).push(entry);
    }
    for (const [label, items] of manufacturerGroups) {
      const group = document.createElement("optgroup");
      group.label = label;
      for (const item of items) {
        if (!/^[A-Za-z0-9_]+$/.test(item.key)) continue;
        families.set(item.key, item);
        group.append(new Option(item.name, item.key));
      }
      family.append(group);
    }
    document.querySelector("#configuration-total").textContent =
      `${number.format(catalogue.count + oemCatalogue.count)} 件の販売型番`;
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
