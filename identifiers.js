"use strict";

const byId = (id) => document.getElementById(id);
const searchForm = byId("identifier-search");
const query = byId("identifier-query");
const categorySelect = byId("identifier-category");
const status = byId("identifier-count");
const body = byId("identifier-results");
const pagination = byId("identifier-pages");
const previous = byId("identifier-previous");
const next = byId("identifier-next");
const pageInput = byId("identifier-page");
const detail = byId("identifier-detail");

const pageSize = 50;
const number = new Intl.NumberFormat("ja");
const cache = new Map();
let catalogue;
let allowedPartitions;
let selectedGroup;
let matches;
let page = 1;
let request = 0;

async function readJson(path) {
  const response = await fetch(`./identifiers/${path}`);
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  return response.json();
}

function cachedJson(path) {
  if (!cache.has(path)) {
    const pending = readJson(path).catch((error) => {
      if (cache.get(path) === pending) cache.delete(path);
      throw error;
    });
    cache.set(path, pending);
    if (cache.size > 12) cache.delete(cache.keys().next().value);
  }
  return cache.get(path);
}

function partitionKey(word) {
  return Array.from(word).slice(0, 2).map((char) => char.codePointAt(0).toString(16)).join("-");
}

async function findWord(word) {
  const key = partitionKey(word);
  if (!allowedPartitions.has(key)) return new Set();
  const index = await cachedJson(`lookup/${key}.json`);
  const results = new Set();
  for (const [token, ids] of Object.entries(index)) {
    if (token.startsWith(word)) {
      for (const id of ids) {
        if (id >= selectedGroup.start && id < selectedGroup.start + selectedGroup.count) {
          results.add(id);
        }
      }
    }
  }
  return results;
}

async function search() {
  const current = ++request;
  selectedGroup = catalogue.groups.find((group) => group.key === categorySelect.value) ||
    { start: 0, count: catalogue.count };
  const terms = [...new Set(query.value.normalize("NFKC").toLowerCase().match(/[\p{L}\p{N}]+/gu) || [])];
  if (query.value.trim() && (!terms.length || terms.some((term) => Array.from(term).length < 2))) {
    status.textContent = "検索語は2文字以上で入力してください。";
    body.replaceChildren();
    pagination.hidden = true;
    return;
  }

  try {
    matches = null;
    page = 1;
    if (terms.length) {
      status.textContent = "検索中…";
      pagination.hidden = true;
      const sets = await Promise.all(terms.map(findWord));
      if (current !== request) return;
      sets.sort((a, b) => a.size - b.size);
      const [first, ...rest] = sets;
      matches = [...first].filter((id) => rest.every((set) => set.has(id)))
        .sort((a, b) => a - b);
    }
    await renderPage(current);
  } catch (error) {
    showError(error, current);
  }
}

async function renderPage(current) {
  const total = matches?.length ?? selectedGroup.count;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  page = Math.max(1, Math.min(page, pages));
  const start = (page - 1) * pageSize;
  const length = Math.min(pageSize, Math.max(0, total - start));
  const ids = matches?.slice(start, start + length) ??
    Array.from({ length }, (_, offset) => selectedGroup.start + start + offset);
  const blockNumbers = [...new Set(ids.map((id) => Math.floor(id / catalogue.block_size)))];
  const blocks = await Promise.all(blockNumbers.map(async (block) =>
    [block, await cachedJson(`records/${block}.json`)]
  ));
  if (current !== request) return;

  const records = new Map(blocks);
  const fragment = document.createDocumentFragment();
  for (const id of ids) {
    const group = catalogue.groups.find(({ start, count }) => id >= start && id < start + count);
    const part = records.get(Math.floor(id / catalogue.block_size))[id % catalogue.block_size];
    fragment.append(resultRow(group.label, part));
  }
  body.replaceChildren(fragment);
  status.textContent = total
    ? `${number.format(total)} 件 / 全 ${number.format(catalogue.count)} 件`
    : "該当する製品はありません。";
  pagination.hidden = pages <= 1;
  previous.disabled = page <= 1;
  next.disabled = page >= pages;
  pageInput.max = String(pages);
  pageInput.value = String(page);
  byId("identifier-page-count").textContent = `/ ${number.format(pages)}`;
}

function resultRow(category, part) {
  const [brand, model, gtin] = part;
  const row = document.createElement("tr");
  for (const value of [category, brand, model, gtin]) {
    const cell = document.createElement("td");
    cell.textContent = value || "—";
    row.append(cell);
  }
  const action = document.createElement("td");
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "詳細";
  button.addEventListener("click", () => showDetail(category, part));
  action.append(button);
  row.append(action);
  return row;
}

function showDetail(category, [brand, model, gtin, source, id, citation]) {
  const warehouse = source === "wdc";
  byId("identifier-detail-title").textContent = [brand, model || gtin].filter(Boolean).join(" ");
  const facts = document.createElement("dl");
  facts.className = "detail-list";
  const fields = [
    ["カテゴリ", category],
    ["メーカー", brand],
    ["型番", model],
    ["GTIN", gtin],
    [warehouse ? "WDCクラスタID" : "Amazon ASIN", id],
    ["WDCオファーID", warehouse ? citation : ""]
  ];
  for (const [label, value] of fields) {
    if (!value) continue;
    const name = document.createElement("dt");
    const answer = document.createElement("dd");
    name.textContent = label;
    answer.textContent = value;
    facts.append(name, answer);
  }

  const link = document.createElement("a");
  link.href = warehouse
    ? "https://webdatacommons.org/largescaleproductcorpus/v2/"
    : `https://www.amazon.com/dp/${encodeURIComponent(id)}`;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = warehouse ? "Web Data Commonsの出典" : "Amazonの商品識別ページ";
  const paragraph = document.createElement("p");
  paragraph.append(link);
  byId("identifier-detail-content").replaceChildren(facts, paragraph);
  detail.showModal();
}

function showError(error, current) {
  if (current !== request) return;
  console.error(error);
  status.textContent = "製品識別データを読み込めませんでした。";
  body.replaceChildren();
  pagination.hidden = true;
}

function changePage(newPage) {
  const current = ++request;
  page = newPage;
  renderPage(current).catch((error) => showError(error, current));
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  search();
});
categorySelect.addEventListener("change", search);
previous.addEventListener("click", () => changePage(page - 1));
next.addEventListener("click", () => changePage(page + 1));
byId("identifier-jump").addEventListener("submit", (event) => {
  event.preventDefault();
  changePage(Number(pageInput.value) || 1);
});
detail.addEventListener("click", (event) => {
  if (event.target === detail) detail.close();
});

async function start() {
  try {
    catalogue = await readJson("index.json");
    if (catalogue.schema !== 1 || !Number.isSafeInteger(catalogue.count) ||
        !Array.isArray(catalogue.groups) || !Array.isArray(catalogue.partitions)) {
      throw new Error("製品識別カタログの目録が無効です");
    }
    allowedPartitions = new Set(catalogue.partitions);
    for (const group of catalogue.groups) {
      const option = document.createElement("option");
      option.value = group.key;
      option.textContent = group.label;
      categorySelect.append(option);
    }
    const total = byId("identifier-total");
    total.textContent = `サイト全体 ${number.format(catalogue.base_count + catalogue.count + (catalogue.configuration_count ?? 0) + (catalogue.oem_configuration_count ?? 0))} 件`;
    total.hidden = false;
    query.value = new URLSearchParams(location.search).get("q")?.slice(0, 120) || "";
    categorySelect.disabled = false;
    byId("identifier-submit").disabled = false;
    await search();
  } catch (error) {
    showError(error, request);
  }
}
start();
