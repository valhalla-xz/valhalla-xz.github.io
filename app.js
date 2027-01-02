
const $ = (selector) => document.querySelector(selector);

const results = $("#results");
const search = $("#search");
const category = $("#category");
const sourceFilter = $("#source");
const sort = $("#sort");
const count = $("#count");
const loadStatus = $("#load-status");
const dialog = $("#details");
const pagination = $("#pagination");
const previousPage = $("#previous-page");
const nextPage = $("#next-page");
const pageNumber = $("#page-number");

const pageSize = 50;
const collator = new Intl.Collator("ja");
let database = [];
let filtered = [];
let page = 1;

const categoryNames = {
  CPU: "CPU",
  GPU: "GPU",
  Motherboard: "マザーボード",
  Monitor: "モニター",
  Memory: "メモリ",
  Storage: "SSD",
  PowerSupply: "電源",
  Case: "PCケース",
  CPUCooler: "CPUクーラー",
  CaseFan: "ケースファン",
  Keyboard: "キーボード",
  Mouse: "マウス",
  Headphones: "ヘッドホン・ヘッドセット",
  Computer: "PC本体",
  Tablet: "タブレットPC",
  HandheldPC: "ハンドヘルドPC",
  Server: "サーバー",
  Mobile: "スマートフォン・携帯端末",
  MobileSoC: "モバイルSoC",
  Networking: "ルーター・ネットワーク機器",
  WiFiDevice: "Wi-Fi認証機器",
  USBDevice: "USB機器",
  Cable: "ケーブル・コネクター",
  Hub: "ハブ・ドック",
  Printer: "プリンター",
  Scanner: "スキャナー",
  Camera: "カメラ",
  AV: "テレビ・映像機器",
  AudioDevice: "オーディオ機器",
  SmartHome: "スマートホーム機器",
  Wearable: "ウェアラブル機器",
  Accessory: "PC・モバイルアクセサリー",
  ExternalStorage: "外付けストレージ",
  HardDrive: "HDD",
  FanController: "ファンコントローラー",
  OpticalDrive: "光学ドライブ",
  SoundCard: "サウンドカード",
  Speakers: "スピーカー",
  ThermalPaste: "熱伝導グリス",
  UPS: "UPS",
  Webcam: "ウェブカメラ",
  NetworkCard: "ネットワークカード",
  PCIDevice: "PCI機器・コントローラー",
  CaptureCard: "キャプチャーカード"
};

async function fetchData(path) {
  const response = await fetch(path);
  if (!response.ok) {
    throw new Error(`${path}: HTTP ${response.status}`);
  }
  return response.json();
}

async function loadOfficialData() {
  const entries = await fetchData("./data.json");
  if (!Array.isArray(entries)) {
    throw new Error("data.json: 製品リストがありません");
  }
  return entries;
}

async function loadReferenceData() {
  const data = await fetchData("./reference-data.json");
  const root = new URL(data.source_root);
  if (root.protocol !== "https:" || !Array.isArray(data.groups)) {
    throw new Error("reference-data.json: 出典または製品リストが無効です");
  }

  return data.groups.flatMap(({ type, source_file, products }) => {
    const source = new URL(source_file, root);
    if (source.origin !== root.origin || !Array.isArray(products)) {
      throw new Error("reference-data.json: カテゴリの形式が無効です");
    }
    return products.map(({ source_line, ...part }) => ({
      ...part,
      type,
      source_line,
      source_kind: "reference",
      source_url: `${source.href}#L${source_line}`
    }));
  });
}

async function loadExtensionData() {
  const sources = await fetchData("./catalog/index.json");
  if (!Array.isArray(sources)) {
    throw new Error("追加カタログの目録が無効です");
  }
  const loaded = await Promise.allSettled(sources.map(async (source) => {
    if (!/^[a-z-]+\.json$/.test(source.file) || !["official", "reference"].includes(source.kind)) {
      throw new Error("追加カタログの出典が無効です");
    }
    const entries = await fetchData(`./catalog/${source.file}`);
    if (!Array.isArray(entries) || entries.length !== source.count) {
      throw new Error(`${source.file}: 目録の件数と一致しません`);
    }
    for (const part of entries) {
      part.source_kind = source.kind;
      part.source_name = source.name;
    }
    return entries;
  }));
  return { sources: sources.map((source) => source.name), loaded };
}

function addLoadedSources(sources, loaded, failed) {
  for (const [index, result] of loaded.entries()) {
    if (result.status === "rejected") {
      console.error(result.reason);
      failed.push(sources[index]);
      continue;
    }
    for (const part of result.value) {
      database.push({
        part,
        searchText: JSON.stringify(part).normalize("NFKC").toLocaleLowerCase("ja")
      });
    }
  }

  database.sort((a, b) => collator.compare(a.part.model, b.part.model));
  updateResults(false);
}

async function loadDatabase() {
  const extension = Promise.allSettled([loadExtensionData()]);
  const baseline = await Promise.allSettled([loadOfficialData(), loadReferenceData()]);
  const failed = [];
  addLoadedSources(["公式資料", "参考データ"], baseline, failed);
  loadStatus.textContent = "追加カタログを読み込み中…";
  loadStatus.hidden = false;

  const [result] = await extension;
  if (result.status === "fulfilled") {
    addLoadedSources(result.value.sources, result.value.loaded, failed);
  } else {
    console.error(result.reason);
    failed.push("追加カタログ");
  }

  loadStatus.textContent = failed.length ? `${failed.join("・")}を読み込めませんでした。` : "";
  loadStatus.hidden = !failed.length;
}

async function showSiteCatalogCount() {
  try {
    const index = await fetchData("./identifiers/index.json");
    if (!Number.isSafeInteger(index.base_count) || !Number.isSafeInteger(index.count)) return;
    const summary = $("#site-catalog-count");
    const configurations = (index.configuration_count ?? 0) + (index.oem_configuration_count ?? 0);
    const counts = { cards: index.base_count, configurations, identifiers: index.count };
    const format = new Intl.NumberFormat("ja");
    const total = format.format(index.base_count + index.count + configurations);
    summary.textContent = `サイト全体 ${total} 件`;
    summary.hidden = false;
    for (const node of document.querySelectorAll("[data-catalog-count]")) {
      node.textContent = `${format.format(counts[node.dataset.catalogCount])} 件`;
    }
    $("#catalog-counts").hidden = false;
  } catch (error) {
    console.error(error);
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
  if (referenceSpecs[part.type]) {
    return referenceSpecs[part.type](part).filter(Boolean).join(" / ") || "仕様未登録";
  }
  if (part.type === "CPU") {
    return [
      !part.cores && part.base_clock_ghz && `${part.base_clock_ghz} GHz`,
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
      part.resolution || part.reported_resolution,
      part.panel_type,
      (part.certified_refresh_hz || part.refresh_rate_hz) &&
        `${part.certified_refresh_hz || part.refresh_rate_hz} Hz`,
      part.device_type,
      Number.isFinite(part.power_w) && `${part.power_w} W`
    ].filter(Boolean).join(" / ");
  }

  if (part.type !== "Motherboard") {
    return [
      part.device_type,
      part.processor,
      part.system_memory_gb && `${part.system_memory_gb} GB RAM`,
      part.storage_options?.join(" / "),
      part.capacity_gb && `${part.capacity_gb} GB`,
      part.reported_capacity_gb && `${part.reported_capacity_gb} GB（実機報告）`,
      part.wifi_standards?.filter(Boolean).map((standard) => `Wi-Fi ${standard}`).join("、"),
      part.frequency_bands,
      part.usb_speed,
      part.rated_output_va && `${part.rated_output_va} VA`,
      part.weight_g && `${part.weight_g} g`,
      part.video_modes?.join(" / "),
      part.channels && `${part.channels} ch`,
      part.os,
      part.certification_id
    ].filter(Boolean).join(" / ") || "仕様未登録";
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
    slots === null ? null : `PCIeスロット ${slots}`,
    part.pcie_slot_layout?.length && `PCIe: ${part.pcie_slot_layout.join(" / ")}`
  ].filter(Boolean).join(" / ");
}

const referenceSpecs = {
  Memory: (part) => [
    [part.memory_type, part.transfer_rate_mt_s].filter(Boolean).join("-"),
    part.capacity_gb && `${part.capacity_gb} GB${part.module_count && part.module_capacity_gb
      ? ` (${part.module_count} × ${part.module_capacity_gb} GB)` : ""}`,
    part.cas_latency && `CL${part.cas_latency}`
  ],
  Storage: (part) => [part.capacity_gb && `${part.capacity_gb} GB`,
    part.reported_capacity_gb && `${part.reported_capacity_gb} GB（実機報告）`,
    part.form_factor, part.storage_interface],
  PowerSupply: (part) => [part.rated_output_w && `定格 ${part.rated_output_w} W`, part.form_factor, part.efficiency_rating],
  Case: (part) => [part.form_factor, part.side_panel, part.volume_l && `${part.volume_l} L`],
  CPUCooler: (part) => [part.radiator_mm && `${part.radiator_mm} mm ラジエーター`,
    part.fan_rpm && `${[].concat(part.fan_rpm).join("–")} RPM`],
  CaseFan: (part) => [part.fan_size_mm && `${part.fan_size_mm} mm`, part.pwm && "PWM",
    part.fan_rpm && `${[].concat(part.fan_rpm).join("–")} RPM`],
  Keyboard: (part) => [part.keyboard_style, part.switches, part.backlight, part.tenkeyless && "テンキーレス"],
  Mouse: (part) => [part.tracking_method, part.max_dpi && `${part.max_dpi} DPI`],
  Headphones: (part) => [part.headphone_style, part.enclosure_type, part.microphone && "マイク付き",
    part.wireless ? "無線" : part.wireless === false && "有線"]
};

function updateResults(resetPage = true) {
  const keyword = search.value.trim().normalize("NFKC").toLocaleLowerCase("ja");
  const identifierSearch = new URLSearchParams({ q: search.value.trim() });
  $("#identifier-search-link").href = keyword ? `identifiers.html?${identifierSearch}` : "identifiers.html";
  const configurationLink = $("#configuration-search-link");
  configurationLink.href = `configurations.html?${identifierSearch}`;
  configurationLink.hidden = !/^(?=.*[a-z])(?=.*\d)[a-z0-9.#/_-]{5,38}$/.test(keyword);
  const selectedCategory = category.value;
  const selectedSource = sourceFilter.value;

  filtered = database
    .filter(({ part, searchText }) =>
      (selectedCategory === "all" || part.type === selectedCategory) &&
      (selectedSource === "all" || (part.source_kind || "official") === selectedSource) &&
      searchText.includes(keyword)
    )
    .map(({ part }) => part);

  if (sort.value === "power-asc") {
    filtered.sort((a, b) => comparePower(a, b, 1));
  } else if (sort.value === "power-desc") {
    filtered.sort((a, b) => comparePower(a, b, -1));
  }

  count.textContent = `${filtered.length} 件 / 全 ${database.length} 件`;
  page = resetPage ? 1 : Math.min(page, Math.max(1, Math.ceil(filtered.length / pageSize)));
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

    const categoryCell = addCell(row, categoryNames[part.type] || part.type);
    if (part.source_kind === "reference") {
      const marker = document.createElement("small");
      marker.className = "source-marker";
      marker.textContent = "参考データ";
      categoryCell.append(marker);
    }
    addCell(row, part.model || "名称未登録");
    addCell(row, part.manufacturer || "不明");
    addCell(row, part.socket || part.pcie || part.storage_interface || part.connection_type ||
      [].concat(part.display_interfaces || []).join(" / ") || "—");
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
  return cell;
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
    "source_url",
    "source_kind",
    "source_line",
    "source_name"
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
    edid_code: "EDID 製品コード",
    reported_resolution: "EDID 報告解像度",
    panel_type: "パネル方式",
    certified_refresh_hz: "認証上の最大リフレッシュレート (Hz)",
    display_interfaces: "映像入力・接続",
    certification: "認証規格",
    certified_date: "認証・登録日",
    certification_status: "出典での登録状況",
    certification_tier: "EPEAT登録等級",
    registered_markets: "同型番の登録掲載地域",
    transfer_rate_mt_s: "転送速度 (MT/s)",
    module_count: "モジュール枚数",
    module_capacity_gb: "1枚あたりの容量 (GB)",
    capacity_gb: "容量 (GB)",
    storage_options: "内蔵ストレージ構成",
    memory_options: "搭載メモリ構成",
    processor_options: "CPU構成",
    system_model: "システムモデル",
    operating_system: "出荷時OS",
    manufacturer_spec_url: "メーカー仕様",
    reported_model: "実機報告のモデル名",
    model_connectivity: "通信構成",
    cas_latency: "CASレイテンシ",
    storage_interface: "ストレージ接続",
    rated_output_w: "定格出力 (W)",
    efficiency_rating: "効率等級",
    modular: "モジュラーケーブル",
    side_panel: "サイドパネル",
    included_psu_w: "付属電源の定格出力 (W)",
    volume_l: "外形容積 (L)",
    bays_35: "3.5インチ内部ベイ",
    fan_rpm: "ファン回転数 (RPM)",
    noise_db: "騒音値 (dB)",
    radiator_mm: "ラジエーターサイズ (mm)",
    fan_size_mm: "ファンサイズ (mm)",
    airflow_cfm: "風量 (CFM)",
    pwm: "PWM制御",
    keyboard_style: "キーボードの種類",
    switches: "スイッチ",
    backlight: "バックライト",
    tenkeyless: "テンキーレス",
    connection_type: "接続方式",
    tracking_method: "読み取り方式",
    max_dpi: "最大 DPI",
    hand_orientation: "利き手",
    headphone_style: "装着方式",
    enclosure_type: "ハウジング方式",
    microphone: "マイク",
    wireless: "無線接続",
    device_type: "製品区分",
    product_name: "製品名",
    certification_id: "登録・認証番号",
    certificate_date: "認証日",
    wifi_standards: "Wi-Fi認証規格",
    frequency_bands: "対応周波数帯",
    usb_speed: "USB速度区分",
    processor: "プロセッサ",
    system_memory_gb: "搭載メモリ (GB)",
    os: "認証資料のOS",
    retailer_sku: "販売店のSKU",
    refresh_rate_hz: "リフレッシュレート (Hz)",
    length_mm: "長さ (mm)",
    drive_rpm: "ドライブ回転数 (RPM)",
    channels: "チャンネル数",
    channel_output_w: "チャンネルあたりの出力 (W)",
    bd_read_speed: "BD読み取り (倍速)",
    dvd_read_speed: "DVD読み取り (倍速)",
    cd_read_speed: "CD読み取り (倍速)",
    audio_bits: "音声ビット深度",
    speaker_configuration: "スピーカー構成",
    weight_g: "重量 (g)",
    rated_output_va: "定格容量 (VA)",
    video_modes: "対応映像モード",
    focus_type: "フォーカス方式",
    view_angle_deg: "画角 (度)",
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
    pcie_slot_layout: "PCIeスロット構成（参考）",
    m2_interfaces: "M.2接続規格",
    slot_width: "占有スロット幅",
    max_gpu_length_mm: "GPU搭載可能長 (mm)",
    max_cpu_cooler_height_mm: "CPUクーラー搭載可能高 (mm)",
    supported_board_sizes: "対応マザーボード規格",
    supported_psu_sizes: "対応電源規格",
    supported_sockets: "対応ソケット",
    height_mm: "高さ (mm)",
    adaptive_sync: "可変リフレッシュレート方式",
    keyboard_layout: "キーボード配列",
    product_series: "製品シリーズ",
    system_id: "DellシステムID",
    reported_capacity_gb: "実機報告の容量 (GB)",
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

    if (key === "manufacturer_spec_url" && typeof value === "string" && /^https:\/\/support\.apple\.com\//.test(value)) {
      dd.append(compatibilityLink(value, "技術仕様を開く"));
    } else if (key === "pcie_slots" && Array.isArray(value)) {
      dd.textContent = value.map((slot) => {
        return [
          `${slot.count ?? 1} × ${slot.physical}`,
          slot.generation,
          `電気的接続: ${slot.electrical_lanes}`
        ].filter(Boolean).join(" / ");
      }).join("\n");
    } else if (["fan_rpm", "noise_db", "airflow_cfm"].includes(key) && Array.isArray(value)) {
      dd.textContent = value.join("–");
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
    link.textContent = part.source_name
      ? `${part.source_name}（${part.source_kind === "reference" ? "参考データ" : "公式資料"}）`
      : part.source_kind === "reference"
      ? `参考データの元レコード（PC Part Dataset・${part.source_line}行目）`
      : "メーカー・認証機関の公式出典";

    paragraph.append(link);
    container.append(paragraph);
  }

  const extra = document.createElement("div");
  container.append(extra);
  addHardwareDetails(part, extra);

  if (typeof dialog.showModal === "function") {
    dialog.showModal();
  }
}

search.addEventListener("input", updateResults);
category.addEventListener("change", updateResults);
sourceFilter.addEventListener("change", updateResults);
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
showSiteCatalogCount();
