let compatibilityIndex;

function compatibilityLink(url, label) {
  const link = document.createElement("a");
  link.href = url;
  link.textContent = label;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function compatibilitySection(title, data) {
  const section = document.createElement("section");
  section.className = "compatibility-section";
  const heading = document.createElement("h3");
  heading.textContent = title;
  section.append(heading, compatibilityLink(data.source, "メーカー公式資料"));
  return section;
}

function compatibilityTable(title, data, headings, filterText) {
  const section = compatibilitySection(title, data);
  if (title === "メモリQVL") {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = "メーカーのQVLページに初期表示される掲載分です。";
    section.append(note);
  }
  const label = document.createElement("label");
  label.textContent = filterText;
  const search = document.createElement("input");
  search.type = "search";
  label.append(search);

  const wrapper = document.createElement("div");
  wrapper.className = "table-container";
  const table = document.createElement("table");
  table.setAttribute("aria-label", title);
  const header = table.createTHead().insertRow();
  for (const text of headings) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = text;
    header.append(cell);
  }
  const body = table.createTBody();
  wrapper.append(table);

  const status = document.createElement("p");
  status.setAttribute("role", "status");
  const more = document.createElement("button");
  more.type = "button";
  more.textContent = "さらに表示";
  section.append(label, wrapper, status, more);

  const normalize = (value) => value.normalize("NFKC").toLocaleLowerCase("ja").trim();
  let matches = data.rows;
  let shown = 0;

  function addPage() {
    for (const row of matches.slice(shown, shown + 20)) {
      const entry = body.insertRow();
      for (const value of row) entry.insertCell().textContent = value || "—";
    }
    shown = body.rows.length;
    status.textContent = matches.length ? `${shown} / ${matches.length} 件` : "一致する項目がありません。";
    more.hidden = shown >= matches.length;
    wrapper.hidden = !matches.length;
  }

  search.addEventListener("input", () => {
    const terms = normalize(search.value).split(/\s+/).filter(Boolean);
    matches = data.rows.filter((row) => {
      const text = normalize(row.join(" "));
      return terms.every((term) => text.includes(term));
    });
    body.replaceChildren();
    shown = 0;
    addPage();
  });
  more.addEventListener("click", addPage);
  addPage();
  return section;
}

async function addHardwareDetails(part, container) {
  if (part.type === "Computer" && part.source_name === "Lenovo PSREF") {
    const key = new URL(part.source_url).pathname.split("/").pop();
    const link = document.createElement("a");
    link.href = `configurations.html?family=${encodeURIComponent(key)}`;
    link.textContent = "販売型番別のCPU・メモリ・ストレージを探す";
    const paragraph = document.createElement("p");
    paragraph.append(link);
    container.append(paragraph);
    return;
  }
  if (part.type !== "Motherboard" || !["ASUS", "MSI"].includes(part.manufacturer)) return;

  try {
    compatibilityIndex ??= fetchData("./compatibility/index.json").catch((error) => {
      compatibilityIndex = undefined;
      throw error;
    });
    const index = await compatibilityIndex;
    const key = `${part.source_url}\t${part.model}`;
    const shard = index[key];
    if (!/^[a-f0-9]{2}$/.test(shard) || !container.isConnected) return;
    const products = await fetchData(`./compatibility/${shard}.json`);
    const entry = products[key];
    if (!entry || !container.isConnected) return;

    if (entry.cpu) {
      container.append(compatibilityTable("対応CPUとBIOS", entry.cpu,
        ["CPU", "基板リビジョン", "対応開始BIOS"], "CPU・BIOS版で絞り込む"));
    }
    if (entry.qvl) {
      container.append(compatibilityTable("メモリQVL", entry.qvl,
        ["対象CPU", "メーカー", "メモリ型番", "構成", "動作速度", "DIMMサポート", "プロファイル"],
        "メモリ型番・CPU世代・メーカーで絞り込む"));
    }
    if (entry.tech) {
      const section = compatibilitySection("M.2とSATAの排他条件", entry.tech);
      const list = document.createElement("ul");
      for (const note of entry.tech.rows) {
        const item = document.createElement("li");
        item.textContent = note;
        list.append(item);
      }
      section.append(list);
      container.append(section);
    }
  } catch (error) {
    if (!container.isConnected) return;
    const status = document.createElement("p");
    status.textContent = "追加の互換性情報を読み込めませんでした。";
    status.setAttribute("role", "status");
    container.append(status);
    console.error(error);
  }
}
