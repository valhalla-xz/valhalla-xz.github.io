
const $ = (selector) => document.querySelector(selector);

const results = $("#results");
const search = $("#search");
const category = $("#category");
const sort = $("#sort");
const count = $("#count");
const dialog = $("#details");
const pagination = $("#pagination");
const previousPage = $("#previous-page");
const nextPage = $("#next-page");
const pageNumber = $("#page-number");

const pageSize = 50;
let database = [];
let filtered = [];
let page = 1;

const categoryNames = {
  CPU: "CPU",
  GPU: "GPU",
  Motherboard: "マザーボード",
  Monitor: "モニター"
};

async function loadDatabase() {
  try {
    const response = await fetch("./data.json");

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const data = await response.json();

    if (!Array.isArray(data)) {
      throw new Error("JSONのルートは配列である必要がある");
    }

    database = data.map((part) => ({
      part,
      searchText: JSON.stringify(part).toLocaleLowerCase("ja")
    }));
    updateResults();
  } catch (error) {
    console.error(error);
    count.textContent = "データの読み込みに失敗";
    results.replaceChildren();

    const row = document.createElement("tr");
    const cell = document.createElement("td");

    cell.colSpan = 6;
    cell.textContent =
      "data.jsonを読み込めない。JSONの構文とファイルの配置を確認すること。";

    row.append(cell);
    results.append(row);
  }
}

function comparePower(a, b, direction) {
  const aHasPower = Number.isFinite(a.power_w);
  const bHasPower = Number.isFinite(b.power_w);

  if (!aHasPower || !bHasPower) {
    return Number(bHasPower) - Number(aHasPower);
  }

  return (a.power_w - b.power_w) * direction;
}

function getSpecs(part) {
  if (part.type === "CPU") {
    return [
      part.cores && `${part.cores}コア`,
      part.threads && `${part.threads}スレッド`,
      Number.isFinite(part.power_w) && `${part.power_w} W (${part.power_type || "定義不明"})`
    ].filter(Boolean).join(" / ") || "仕様未登録";
  }

  if (part.type === "GPU") {
    const connection = part.pcie || (part.pci_device_ids?.length
      ? `PCI ID ${part.pci_device_ids.join("、")}`
      : "");

    return [
      part.gpu_chip,
      part.vram_gb && `${part.vram_gb} GB ${part.vram_type || ""}`.trim(),
      connection,
      part.xe_cores && `${part.xe_cores} Xeコア`,
      Number.isFinite(part.power_w) && `${part.power_w} W`
    ].filter(Boolean).join(" / ") || "仕様未登録";
  }

  if (part.type === "Monitor") {
    return [
      part.screen_size_in && `${part.screen_size_in}型`,
      part.resolution,
      part.panel_type,
      part.certified_refresh_hz && `${part.certified_refresh_hz} Hz`,
      Number.isFinite(part.power_w) && `${part.power_w} W`
    ].filter(Boolean).join(" / ");
  }

  const slots = Array.isArray(part.pcie_slots)
    ? part.pcie_slots.reduce(
        (sum, slot) => sum + (slot.count || 1),
        0
      )
    : null;

  return [
    part.chipset,
    part.form_factor,
    part.memory_type || part.memory_types?.join(" / "),
    part.ram_slots == null ? null : `${part.ram_slots} RAMスロット`,
    slots === null ? null : `PCIeスロット ${slots}`
  ].filter(Boolean).join(" / ");
}

function updateResults() {
  const keyword = search.value.trim().toLocaleLowerCase("ja");
  const selectedCategory = category.value;

  filtered = database
    .filter(({ part, searchText }) =>
      (selectedCategory === "all" || part.type === selectedCategory) &&
      searchText.includes(keyword)
    )
    .map(({ part }) => part);

  if (sort.value === "power-asc") {
    filtered.sort((a, b) => comparePower(a, b, 1));
  } else if (sort.value === "power-desc") {
    filtered.sort((a, b) => comparePower(a, b, -1));
  } else {
    filtered.sort((a, b) =>
      a.model.localeCompare(b.model, "ja")
    );
  }

  count.textContent = `${filtered.length} 件 / 全 ${database.length} 件`;
  page = 1;
  renderPage();
}

function renderPage() {
  const pageCount = Math.ceil(filtered.length / pageSize);
  const start = (page - 1) * pageSize;

  pagination.hidden = pageCount <= 1;
  pageNumber.textContent = `${page} / ${pageCount} ページ`;
  previousPage.disabled = page <= 1;
  nextPage.disabled = page >= pageCount;

  results.replaceChildren();

  if (filtered.length === 0) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");

    cell.colSpan = 6;
    cell.textContent = "該当する製品はない。";

    row.append(cell);
    results.append(row);
    return;
  }

  for (const part of filtered.slice(start, start + pageSize)) {
    const row = document.createElement("tr");

    addCell(row, categoryNames[part.type] || part.type);
    addCell(row, part.model || "名称未登録");
    addCell(row, part.manufacturer || "不明");
    addCell(row, part.socket || part.pcie || part.display_interfaces?.join(" / ") || "—");
    addCell(row, getSpecs(part));

    const actionCell = document.createElement("td");
    const button = document.createElement("button");

    button.type = "button";
    button.textContent = "詳細";
    button.addEventListener("click", () => showDetails(part));

    actionCell.append(button);
    row.append(actionCell);
    results.append(row);
  }
}

function addCell(row, value) {
  const cell = document.createElement("td");
  cell.textContent = String(value);
  row.append(cell);
}

function showDetails(part) {
  $("#detail-title").textContent = part.model || "製品詳細";

  const container = $("#detail-content");
  container.replaceChildren();

  const list = document.createElement("dl");
  list.className = "detail-list";

  const excluded = new Set([
    "type",
    "model",
    "manufacturer",
    "source_url"
  ]);

  const labels = {
    architecture: "アーキテクチャ",
    market_segment: "製品区分",
    gpu_chip: "GPUチップ",
    pci_device_ids: "PCIデバイスID",
    part_number: "メーカー型番",
    recommended_psu_w: "推奨電源容量 (W)",
    cache: "キャッシュ",
    integrated_graphics: "内蔵グラフィックス",
    launch_period: "発売時期",
    xe_cores: "Xeコア数",
    memory_bandwidth: "メモリ帯域幅",
    supported_processors: "対応プロセッサ",
    memory_capacity_spec: "メモリ容量の仕様",
    memory_speed_spec: "メモリ速度の仕様",
    screen_size_in: "画面サイズ (インチ)",
    resolution: "ネイティブ解像度",
    panel_type: "パネル方式",
    certified_refresh_hz: "認証上の最大リフレッシュレート (Hz)",
    display_interfaces: "映像入力・接続",
    certification: "認証規格",
    certified_date: "認証日",
    chipset: "チップセット",
    socket: "ソケット",
    form_factor: "フォームファクタ",
    cores: "コア数",
    threads: "スレッド数",
    p_cores: "Pコア数",
    e_cores: "Eコア数",
    base_clock_ghz: "基本クロック (GHz)",
    boost_clock_ghz: "最大ブーストクロック (GHz)",
    power_w: "電力値 (W)",
    power_type: "電力値の定義",
    max_turbo_power_w: "最大ターボ電力 (W)",
    memory_types: "対応メモリ規格",
    memory_type: "メモリ規格",
    max_memory_gb: "最大メモリ容量 (GB)",
    pcie: "PCIe接続",
    vram_gb: "VRAM容量 (GB)",
    vram_type: "VRAM規格",
    ram_slots: "RAMスロット数",
    pcie_slots: "PCIeスロット構成",
    wifi: "Wi-Fi",
    wifi_standard: "Wi-Fi規格",
    bluetooth: "Bluetooth",
    wired_lan: "有線LAN",
    m2_slots: "M.2スロット数",
    sata_ports: "SATAポート数",
    power_connectors: "電源コネクタ"
  };

  for (const [key, value] of Object.entries(part)) {
    if (
      excluded.has(key) ||
      value === null ||
      value === undefined ||
      value === ""
    ) {
      continue;
    }

    const dt = document.createElement("dt");
    const dd = document.createElement("dd");

    dt.textContent = labels[key] || key;

    if (key === "pcie_slots" && Array.isArray(value)) {
      dd.textContent = value.map((slot) => {
        return [
          `${slot.count ?? 1} × ${slot.physical}`,
          slot.generation,
          `電気的接続: ${slot.electrical_lanes}`
        ].filter(Boolean).join(" / ");
      }).join("\n");
    } else if (Array.isArray(value)) {
      dd.textContent = value.join("、");
    } else if (typeof value === "boolean") {
      dd.textContent = value ? "対応" : "非対応";
    } else if (typeof value === "object") {
      dd.textContent = JSON.stringify(value);
    } else {
      dd.textContent = String(value);
    }

    list.append(dt, dd);
  }

  container.append(list);

  if (part.source_url) {
    const paragraph = document.createElement("p");
    const link = document.createElement("a");

    link.href = part.source_url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.className = "source-link";
    link.textContent = "メーカー・認証機関の公式出典";

    paragraph.append(link);
    container.append(paragraph);
  }

  if (typeof dialog.showModal === "function") {
    dialog.showModal();
  }
}

search.addEventListener("input", updateResults);
category.addEventListener("change", updateResults);
sort.addEventListener("change", updateResults);

previousPage.addEventListener("click", () => {
  page -= 1;
  renderPage();
});

nextPage.addEventListener("click", () => {
  page += 1;
  renderPage();
});

$("#close").addEventListener("click", () => {
  dialog.close();
});

dialog.addEventListener("click", (event) => {
  if (event.target === dialog) {
    dialog.close();
  }
});

loadDatabase();
