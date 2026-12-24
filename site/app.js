// resmi-gazete-cli tanıtım sitesi: tema, sekmeler, kopyalama, fihrist görünümleri, komut oluşturucu.

function initTheme() {
  const button = document.querySelector(".theme-toggle");
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (!button) return;
  const system = matchMedia("(prefers-color-scheme: dark)");
  const current = () =>
    meta.content === "light dark" ? (system.matches ? "dark" : "light") : meta.content;
  const label = () => {
    button.textContent = current() === "dark" ? "Açık tema" : "Koyu tema";
  };

  button.addEventListener("click", () => {
    const next = current() === "dark" ? "light" : "dark";
    const followsSystem = next === (system.matches ? "dark" : "light");
    meta.content = followsSystem ? "light dark" : next;
    try {
      if (followsSystem) localStorage.removeItem("color-scheme");
      else localStorage.setItem("color-scheme", next);
    } catch (e) {
      // Depolama kapalıysa seçim yalnızca bu sayfada geçerli olur.
    }
    label();
  });
  system.addEventListener("change", label);
  button.hidden = false;
  label();
}

function initTabs() {
  document.querySelectorAll('[role="tablist"]').forEach((list) => {
    const tabs = [...list.querySelectorAll('[role="tab"]')];
    const select = (chosen) => {
      tabs.forEach((tab) => {
        const active = tab === chosen;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
        document.getElementById(tab.getAttribute("aria-controls")).hidden = !active;
      });
    };
    list.addEventListener("click", (event) => {
      const tab = event.target.closest('[role="tab"]');
      if (tab) select(tab);
    });
    list.addEventListener("keydown", (event) => {
      const index = tabs.indexOf(document.activeElement);
      const target = {
        ArrowRight: tabs[(index + 1) % tabs.length],
        ArrowLeft: tabs[(index - 1 + tabs.length) % tabs.length],
        Home: tabs[0],
        End: tabs[tabs.length - 1],
      }[event.key];
      if (!target) return;
      event.preventDefault();
      target.focus();
      select(target);
    });
  });
}

function addCopyButton(host, source) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy";
  button.textContent = "Kopyala";
  button.setAttribute("aria-live", "polite");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(source.textContent.trim());
      button.textContent = "Kopyalandı";
    } catch (e) {
      getSelection().selectAllChildren(source);
      button.textContent = "Seçildi, elle kopyalayın";
    }
    setTimeout(() => {
      button.textContent = "Kopyala";
    }, 2000);
  });
  host.append(button);
}

function initCopy() {
  document.querySelectorAll("pre > code").forEach((code) => {
    const box = document.createElement("div");
    box.className = "code-box";
    code.parentElement.replaceWith(box);
    box.append(code.parentElement);
    addCopyButton(box, code);
  });
}

function shellQuote(value) {
  return `"${value.replace(/[\\"$`]/g, "\\$&")}"`;
}

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

// CLI'daki tr_lower ile aynı eşleme: İ -> i, I -> ı
const trLower = (text) => text.toLocaleLowerCase("tr");

function initIssue() {
  const root = document.getElementById("issue");
  if (!root) return;
  const sheet = document.getElementById("view-sheet");
  const output = document.getElementById("view-output");
  const command = document.getElementById("issue-command");
  const filter = document.getElementById("issue-filter");
  const rows = [...sheet.querySelectorAll("li")].map((node) => {
    const [bolum, alt = null] = node.dataset.kategori.split(" / ");
    const link = node.querySelector("a");
    return { node, bolum, alt, kategori: node.dataset.kategori, baslik: link.textContent, link: link.href };
  });
  const tarih = "24 Aralık 2026";
  const sayi = "33470";

  const renderers = {
    table(items) {
      const table = document.createElement("table");
      const head = table.createTHead().insertRow();
      ["#", "Bölüm / Kategori", "Başlık"].forEach((text) => {
        const cell = element("th", text);
        cell.scope = "col";
        head.append(cell);
      });
      const body = table.createTBody();
      items.forEach((item, index) => {
        const row = body.insertRow();
        [String(index + 1), item.kategori, item.baslik].forEach((text) => row.append(element("td", text)));
      });
      return [
        element("p", `${tarih} Tarihli ve ${sayi} Sayılı Resmî Gazete\nListelenen Karar ve İlan Sayısı: ${items.length}`),
        table,
      ];
    },
    json(items) {
      const payload = {
        tarih,
        sayi,
        mukerrer: false,
        mukerrer_no: null,
        status: "SUCCESS",
        total_count: items.length,
        items: items.map((item) => ({
          tarih,
          sayi,
          bolum: item.bolum,
          alt_kategori: item.alt,
          kategori: item.kategori,
          baslik: item.baslik,
          link: item.link,
        })),
      };
      return [element("pre", JSON.stringify(payload, null, 2))];
    },
    mcp(items) {
      const lines = items.map((item, i) => `${i + 1}. [${item.kategori}] ${item.baslik} (Link: ${item.link})`);
      return [element("pre", [`# ${tarih} Tarihli ve ${sayi} Sayılı Resmî Gazete`, "", ...lines].join("\n"))];
    },
  };

  function update() {
    const view = root.querySelector('input[name="view"]:checked').value;
    // MCP aracında kategori süzgeci yok; bütün maddeler döner.
    filter.disabled = view === "mcp";
    const query = view === "mcp" ? "" : filter.value;
    const needle = trLower(query);
    const matches = rows.filter((row) => trLower(row.kategori).includes(needle) || trLower(row.baslik).includes(needle));

    const parts = ["rgazete daily -d 24.12.2026"];
    if (query) parts.push(`-c ${shellQuote(query)}`);
    if (view === "json") parts.push("-j");
    command.textContent = view === "mcp" ? 'get_gazette_by_date(tarih="24.12.2026")' : parts.join(" ");

    sheet.hidden = view !== "sheet";
    output.hidden = view === "sheet";
    if (view === "sheet") {
      rows.forEach((row) => {
        row.node.hidden = !matches.includes(row);
      });
      sheet.querySelectorAll("ul").forEach((list) => {
        list.hidden = !list.querySelector("li:not([hidden])");
        const title = list.previousElementSibling;
        if (title.tagName === "H4") title.hidden = list.hidden;
      });
      sheet.querySelectorAll("h3").forEach((title) => {
        let next = title.nextElementSibling;
        let visible = false;
        while (next && next.tagName !== "H3") {
          visible = visible || !next.hidden;
          next = next.nextElementSibling;
        }
        title.hidden = !visible;
      });
      sheet.scrollTop = 0;
    } else {
      output.replaceChildren(...renderers[view](matches));
      output.scrollTop = 0;
    }
  }

  root.querySelector(".issue-controls").hidden = false;
  root.querySelector(".issue-command").hidden = false;
  addCopyButton(root.querySelector(".issue-command"), command);
  root.addEventListener("change", update);
  update();
}

function initBuilder() {
  const form = document.getElementById("builder");
  if (!form) return;
  const target = document.getElementById("builder-command");
  const error = document.getElementById("builder-error");

  function update() {
    const value = (name) => form.elements[name].value.trim();
    const parts = ["rgazete search"];
    if (value("kelime")) parts.push(`-k ${shellQuote(value("kelime"))}`);
    if (value("tur")) parts.push(`-t ${value("tur")}`);
    if (value("baslangic")) parts.push(`-b ${value("baslangic")}`);
    if (value("bitis")) parts.push(`-e ${value("bitis")}`);
    if (value("format")) parts.push(`-f ${value("format")}`);
    target.textContent = parts.join(" ");
    error.hidden = !(value("baslangic") && value("bitis") && value("baslangic") > value("bitis"));
  }

  form.addEventListener("input", update);
  form.addEventListener("submit", (event) => event.preventDefault());
  update();
}

// Dar ekranda sayfa listesi kapalı başlar.
function initDocNav() {
  const details = document.querySelector(".doc-nav details");
  if (details && matchMedia("(max-width: 60rem)").matches) details.open = false;
}

initTheme();
initTabs();
initCopy();
initIssue();
initBuilder();
initDocNav();
