"use strict";

(() => {
  const TOKEN = "ba_panel_token_v1";
  const PAGES = ["start", "skills", "projects", "setup"];
  const TABS = { status: "Tình trạng", tools: "Công cụ và quyền", tokens: "Khóa truy cập", files: "Vị trí file", launcher: "Biểu tượng mở nhanh" };
  const APP = matchMedia("(display-mode: standalone)").matches;
  const NARROW = matchMedia("(max-width: 880px)");
  const SOURCES = {
    kit: "Thuộc bộ cài", company: "Thuộc bộ cài của công ty",
    habit: "Bạn tạo từ việc hay lặp lại", external: "Không do bộ cài quản lý"
  };
  const CONDITIONS = {
    ok: ["Nguyên vẹn", "ok"], modified: ["Đã bị sửa", "warn"], missing: ["Thiếu file", "error"], unknown: ["Chưa kiểm tra được", "warn"],
    accepted: ["Bạn tự sửa", ""], linked: ["Liên kết", ""], broken: ["Liên kết hỏng", "error"]
  };
  const ICONS = {
    error: "M12 8v5M12 16.5v.01M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z",
    warn: "M12 9v4M12 16.5v.01M10.3 4.2 2.6 17.6A2 2 0 0 0 4.3 20.5h15.4a2 2 0 0 0 1.7-2.9L13.7 4.2a2 2 0 0 0-3.4 0Z",
    info: "M12 11v5M12 7.5v.01M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z",
    fine: "m8 12.5 2.7 2.7L16 9.5M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z",
    down: "m6 9 6 6 6-6",
    copy: "M9 9h10v11H9zM15 9V4H5v11h4",
    folder: "M3 6.5h6l2 2.5h10v10H3z",
    open: "M13 5h6v6M19 5l-8 8M16 14v5H5V8h5"
  };
  const state = { token: null, data: null, projects: [], query: "", task: null, folder: null, typed: "", report: null, note: "", forms: {}, folded: { start: new Set(), skills: new Set() }, last: null, skill: null, all: false, find: "", ended: false };
  const $ = (id) => document.getElementById(id);
  const main = $("main");

  // Mọi chữ đi qua textContent, vì tên và mô tả skill lấy từ file bất kỳ trên máy.
  function h(tag, attrs, ...children) {
    const [name, ...classes] = tag.split(".");
    const node = document.createElement(name || "div");
    if (classes.length) node.className = classes.join(" ");
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "value") node.value = value;
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat(3)) {
      if (child !== null && child !== undefined && child !== false) node.append(child);
    }
    return node;
  }

  function icon(name, cls) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" })) svg.setAttribute(k, v);
    if (cls) svg.setAttribute("class", cls);
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", ICONS[name]);
    svg.append(path);
    return svg;
  }

  const fold = (text) => String(text).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
  const tag = (label, kind) => h("span.tag" + (kind ? "." + kind : ""), null, label);
  const button = (label, onclick, cls, mark) => h("button" + (cls ? "." + cls : ""), { type: "button", onclick }, mark && icon(mark), label);

  function when(iso) {
    const date = iso ? new Date(iso) : null;
    if (!date || Number.isNaN(date.getTime())) return "Chưa rõ";
    return date.toLocaleString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  let toastTimer = 0;
  function toast(message) {
    $("toast").textContent = message;
    $("toast").classList.add("on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => $("toast").classList.remove("on"), 4200);
  }

  async function copy(text, message) {
    try {
      await navigator.clipboard.writeText(text);
      if (message !== null) toast(message || "Đã sao chép.");
      return true;
    } catch (_err) {
      if (message !== null) toast("Trình duyệt không cho sao chép. Hãy bôi đen rồi chép tay.");
      return false;
    }
  }

  // ---------- kết nối ----------

  async function api(path, body) {
    let response;
    try {
      response = await fetch(path, {
        method: body ? "POST" : "GET", cache: "no-store",
        headers: Object.assign({ "X-Panel-Token": state.token || "" }, body ? { "Content-Type": "application/json" } : {}),
        body: body ? JSON.stringify(body) : undefined
      });
    } catch (_err) {
      stop("Bảng điều khiển đã tắt", "Trang tự tắt khi không dùng một lúc. Dữ liệu của bạn vẫn còn nguyên.");
      throw new Error("Bảng điều khiển đã tắt.");
    }
    const data = await response.json().catch(() => ({}));
    if (response.status === 403) stop("Cần mở lại bảng điều khiển", "Mỗi lần mở có một mã riêng, và mã của trang này không còn dùng được.");
    if (!response.ok) throw new Error(data.error || "Có lỗi xảy ra. Hãy thử lại.");
    return data;
  }

  function stop(title, text) {
    state.ended = true;
    document.querySelectorAll(".rail nav, .rail-projects, .rail-foot").forEach((n) => { n.hidden = true; });
    main.removeAttribute("aria-busy");
    if ($("consent").open) $("consent").close();
    main.replaceChildren(h("div.stop", null, h("h2", null, title), h("p", null, text),
      h("p", null, "Mở lại bằng biểu tượng “Bảng điều khiển BA”, hoặc nhắn agent: “Mở bảng điều khiển.”")));
    main.focus();
  }

  const sign = (node) => (node && main.contains(node) && node !== main ? node.tagName + (node.getAttribute("aria-label") || node.id || node.textContent) : null);

  // Chạy một việc: khóa nút trong lúc chờ và báo lỗi bằng lời.
  async function act(event, job) {
    const target = event && event.currentTarget;
    state.last = sign(target);
    if (target) target.disabled = true;
    try {
      return await job();
    } catch (err) {
      if (!state.ended) toast(err.message);
      return undefined;
    } finally {
      if (target) target.disabled = false;
    }
  }

  // ---------- phần dùng chung ----------

  function placeActions(place) {
    return h("div.actions", null,
      button("Sao chép đường dẫn", () => copy(place.full, "Đã sao chép đường dẫn."), "quiet", "copy"),
      place.openable && button("Mở thư mục", (e) => act(e, () => api("/api/open-folder", { id: place.id })), "quiet", "folder"));
  }

  function sampleBox(text) {
    return h("div.compose", null, h("p.compose-title", null, "Nhắn agent câu này"), h("p.sample", null, text),
      button("Sao chép câu mẫu", () => copy(text, "Đã sao chép. Dán vào agent đang mở ở thư mục dự án của bạn."), "primary", "copy"));
  }

  // Đổi trạng thái tại chỗ, không vẽ lại, để CSS chạy được hiệu ứng mở và gập.
  function foldButton(title, expanded, folded) {
    return h("button.fold-title", { type: "button", "aria-expanded": String(expanded), onclick: (e) => {
      const next = e.currentTarget.getAttribute("aria-expanded") !== "true";
      e.currentTarget.setAttribute("aria-expanded", String(next));
      if (next) folded.delete(title); else folded.add(title);
    } }, icon("down", "chevron"), title);
  }

  // Danh sách bên trái, chi tiết bên phải. Cửa sổ hẹp thì chi tiết nằm ngay dưới dòng đang chọn.
  function master(cls, label, groups, line, detail, pick) {
    const page = pageName(); const folded = state.folded[page];
    const list = h("div.picker", { role: "group", "aria-label": label });
    const pane = h("div.pane");
    const root = h("div.split" + cls, null, list, pane);
    let groupsNow = []; let current = null;
    const open = (title) => !title || Boolean((page === "start" ? state.query : state.find).trim()) || !folded.has(title);
    const select = (row, focus) => {
      const top = list.scrollTop;
      pick(row);
      draw(row);
      list.scrollTop = top;
      const active = list.querySelector("[aria-current]");
      if (focus) active.focus({ preventScroll: NARROW.matches });
      active.scrollIntoView({ block: "nearest" });
    };
    const step = (event, focus) => {
      const move = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      const rows = groupsNow.flatMap(([title, items]) => (open(title) ? items : []));
      if (!move || !rows.length) return;
      event.preventDefault();
      select(rows[Math.min(rows.length - 1, Math.max(0, rows.indexOf(current) + move))], focus);
    };
    list.addEventListener("keydown", (e) => { if (e.target.matches(".pick")) step(e, true); });
    const draw = (row) => {
      const shown = groupsNow = groups();
      const rows = shown.flatMap(([, items]) => items);
      current = rows.includes(row) ? row : rows[0] || null;
      pane.replaceChildren(detail(current));
      list.replaceChildren(...shown.map(([title, items]) => h("section.group", null, title && h("h3", null, foldButton(title, open(title), folded)), h("div.fold-body", null, h("ul", null, items.map((item) => h("li", null,
        h("button.pick", { type: "button", "aria-current": item === current ? "true" : null, onclick: () => select(item, true) }, line(item)),
        item === current && NARROW.matches && pane)))))));
      if (!NARROW.matches || !current) root.append(pane);
    };
    // Từ trang khác chuyển tới thì mở nhóm chứa mục được chọn.
    const reveal = (row) => { const group = groups().find(([, items]) => items.includes(row)); if (group) folded.delete(group[0]); draw(row); };
    return { root, draw, step, reveal };
  }

  function grouped(rows, guide) {
    const groups = new Map();
    for (const row of rows) {
      const name = (guide(row) || {}).group || "Khác";
      groups.set(name, [...(groups.get(name) || []), row]);
    }
    return [...groups];
  }

  function openProject(event, project) {
    // Mở thẻ ngay trong cú bấm để trình duyệt không coi là cửa sổ quảng cáo.
    const tab = window.open("about:blank", "_blank");
    if (!tab) return toast("Trình duyệt đang chặn thẻ mới. Hãy cho phép trang này mở thẻ rồi thử lại.");
    act(event, async () => {
      try {
        const { url } = await api("/api/projects/open", { id: project.id });
        tab.opener = null;
        tab.location.replace(url);
      } catch (err) {
        tab.close();
        throw err;
      }
    });
  }

  function skillButton(name) {
    const guide = state.data.catalog[name];
    return button(guide ? guide.task : name, () => { state.skill = name; state.find = ""; go("skills"); }, "link");
  }

  // ---------- Bắt đầu ----------

  function matches(query) {
    const words = fold(query).split(/\s+/).filter(Boolean);
    const rows = state.tasks;
    if (!words.length) return rows;
    return rows.map(([name, g]) => {
      const strong = fold(g.title + " " + g.task + " " + g.keywords + " " + name);
      const weak = fold(g.when + " " + g.gives + " " + g.sample);
      let hits = 0; let score = 0;
      for (const w of words) {
        const s = new RegExp("(^|[^a-z0-9])" + w.replace(/[^a-z0-9]/g, "\\$&")).test(strong);
        const k = weak.includes(w);
        if (s || k) hits += 1;
        score += s ? 3 : k ? 1 : 0;
      }
      return { row: [name, g], hits, score };
    }).filter((m) => m.hits * 2 >= words.length && (m.score > 1 || m.hits === words.length)).sort((a, b) => b.score - a.score).map((m) => m.row);
  }

  // Ghép câu từ chỗ đã điền; chỗ bỏ trống dùng câu chữ thay thế để câu vẫn gửi được.
  function sentence(form, values) {
    const expand = (text) => text.split(/(\{\w+\})/).map((part) => {
      const field = form.fields.find((f) => part === `{${f.name}}`);
      if (!field) return { text: part };
      if (field.options) return expand((field.options[values[field.name] || 0] || field.options[0])[1]);
      let typed = (values[field.name] || "").trim();
      if (typed && field.blank.endsWith(".") && !/[.!?…]$/.test(typed)) typed += ".";
      return typed ? [{ text: field.lead || "" }, { text: typed, typed: true }] : { text: field.blank, blank: true };
    }).flat().filter((p) => p.text);
    return expand(form.text);
  }

  function agentNames() {
    const names = state.data.agents.filter((a) => a.installed).map((a) => a.name);
    return names.length > 1 ? names.slice(0, -1).join(", ") + " hoặc " + names.at(-1) : names[0] || "agent của bạn";
  }

  function howToOpen() {
    const commands = state.data.agents.filter((a) => a.installed).map((a) => ({ "Claude Code": "claude", Antigravity: "agy", Codex: "codex" }[a.name])).filter(Boolean);
    return h("details", null, h("summary", null, h("span.more", null, "Chưa biết cách mở?")),
      h("ul.how", null, h("li", null, h("b", null, "Dùng ứng dụng: "), "mở ứng dụng, chọn mở thư mục dự án, rồi bắt đầu một cuộc chat mới."),
        commands.length > 0 && h("li", null, h("b", null, "Dùng terminal: "), "mở terminal ngay trong thư mục dự án, gõ ", list(commands.map((c) => h("code", null, c)), " hoặc "), " rồi nhấn Enter.")));
  }

  // Chọn thư mục dự án rồi mở agent. Câu luôn được chép trước, để agent không điền sẵn được thì dán tay.
  function launchBox(ready, plain, next) {
    const known = state.projects.filter((p) => p.state === "ok");
    const status = h("p.sent", { role: "status" });
    const error = h("p.error-text", { role: "alert" });
    const typed = h("input", { type: "text", id: "folder", value: state.typed, placeholder: "Dán đường dẫn thư mục dự án", autocomplete: "off", spellcheck: "false", "aria-label": "Đường dẫn thư mục dự án", oninput: (e) => { state.typed = e.target.value; error.textContent = ""; } });
    if (state.folder === null || (state.folder && !known.some((p) => p.id === state.folder))) state.folder = known.length ? known[0].id : "";
    const pick = known.length > 0 && h("select", { id: "project", onchange: (e) => { state.folder = e.target.value; typed.hidden = Boolean(state.folder); error.textContent = ""; if (!state.folder) typed.focus(); } },
      known.map((p) => h("option", { value: p.id, selected: p.id === state.folder }, known.some((q) => q !== p && q.name === p.name) ? `${p.name} (${p.path})` : p.name)),
      h("option", { value: "", selected: !state.folder }, "Thư mục khác…"));
    typed.hidden = Boolean(state.folder);
    const open = (event, a) => {
      const text = plain();
      status.textContent = error.textContent = "";
      if (!state.folder && !state.typed.trim()) { error.textContent = "Hãy dán đường dẫn thư mục dự án trước."; typed.focus(); return; }
      act(event, async () => {
        const copied = await copy(text, null);
        try {
          const way = await api("/api/agents/open", { agent: a.id, text, ...(state.folder ? { id: state.folder } : { folder: state.typed }) });
          const place = way.place === "app" ? "ứng dụng" : "cửa sổ lệnh";
          status.textContent = way.fills ? `Đang mở ${a.name} (${place}). Câu được điền sẵn trong ô chat: xem lại rồi nhấn Enter để gửi. Nếu agent hỏi có tin thư mục này không thì kiểm tra đường dẫn rồi đồng ý.`
            : copied ? `Đang mở ${a.name} (${place}). Câu đã được chép: dán vào bằng ${/Windows/.test(navigator.userAgent) ? "Ctrl+V" : "Ctrl+Shift+V"} rồi nhấn Enter.`
              : `Đang mở ${a.name} (${place}). Trình duyệt không cho chép, hãy bôi đen câu ở bước 2 rồi chép tay.`;
          next();
        } catch (err) {
          if (!state.ended) error.textContent = err.message;
        }
      });
    };
    return [h("div.field", null, h("label", { for: known.length ? "project" : "folder" }, "Thư mục dự án"), pick, typed),
      h("div.actions.open", null, ready.map((a) => button("Mở " + a.name, (e) => open(e, a), ready.length === 1 ? "primary" : "", "open"))), error, status];
  }

  const list = (nodes, separator) => nodes.flatMap((node, i) => (i ? [separator, node] : [node]));

  function taskDetail(row) {
    if (!row) {
      return h("div.empty", null, state.query
        ? h("p", null, "Chưa có việc nào khớp. Bạn vẫn có thể nói thẳng việc cần làm với agent, hoặc thử từ khác như “họp”, “đặc tả”, “báo cáo”.")
        : h("p", null, "Chưa thấy skill nào của bộ này trên máy. ", button("Xem cách cài", () => go("setup"), "link")));
    }
    const [name, g] = row;
    const form = g.form;
    const values = state.forms[name] = state.forms[name] || {};
    const preview = h("p.sample");
    const send = h("li");
    const attach = h("p", null, "Câu này nhắc tới file gửi kèm: kéo file vào ô chat trước khi gửi.");
    const draw = () => {
      const parts = sentence(form, values);
      attach.hidden = !parts.some((p) => p.blank && p.text.includes("gửi kèm"));
      preview.replaceChildren(...parts.map((p) => (p.typed ? h("b", null, p.text) : p.blank ? h("span.blank", null, p.text) : p.text)));
      send.classList.remove("next");
    };
    const plain = () => sentence(form, values).map((p) => p.text).join("").trim();
    const next = () => { send.classList.add("next"); send.scrollIntoView({ block: "nearest" }); };
    const field = (f) => {
      const id = "f-" + f.name;
      if (f.options) {
        return h("fieldset", null, h("legend", null, f.label), h("div.choices", null, f.options.map(([label], i) => h("label", null,
          h("input", { type: "radio", name: id, checked: (values[f.name] || 0) === i, onchange: () => { values[f.name] = i; draw(); } }), h("span", null, label)))));
      }
      return h("div.field", null, h("label", { for: id }, f.label),
        h("input", { type: "text", id, value: values[f.name] || "", placeholder: "Ví dụ: " + f.hint, autocomplete: "off", spellcheck: "false", oninput: (e) => { values[f.name] = e.target.value; draw(); } }));
    };
    // Chỉ hiện agent vừa có skill này vừa mở được trên máy.
    const ready = state.data.agents.filter((a) => state.data.openers[a.id] && state.data.skills.some((s) => s.name === name && s.places.some((p) => p.agents.includes(a.name))));
    if (ready.length) send.append(h("h4", null, "Mở agent và gửi"), ...launchBox(ready, plain, next), attach);
    else send.append(h("h4", null, "Dán vào agent"), h("p", null, `Mở thư mục dự án trong ${agentNames()}, dán câu vừa chép vào ô chat rồi gửi.`), attach, howToOpen());
    draw();
    return h("article.detail", null, h("header", null, h("h3", null, g.task), h("p", null, "Dùng khi " + g.when[0].toLowerCase() + g.when.slice(1))),
      h("ol.steps", null,
        form.fields.length > 0 && h("li", null, h("h4", null, "Điền thông tin"), h("p.muted", null, (form.fields.some((f) => f.name === "file") ? "File nằm trong thư mục dự án thì chỉ cần ghi tên. " : "") + "Ô nào chưa biết thì bỏ trống."), form.fields.map(field)),
        h("li", null, h("h4", null, ready.length ? "Xem lại câu" : "Chép câu này"), h("div.compose", null, preview,
          button("Sao chép", () => copy(plain(), "Đã chép. Giờ mở agent và dán vào.").then((done) => { if (done) next(); }), ready.length ? "" : "primary", "copy"))),
        send),
      h("dl.facts", null, h("dt", null, "Bạn nhận được"), h("dd", null, g.gives)),
      button("Xem chi tiết skill", () => { state.skill = name; state.find = ""; go("skills"); }, "link"));
  }

  const urgent = () => state.data.attention.filter((i) => i.level !== "info");

  function attention(items) {
    return h("ul.todo", null, items.map((i) => h("li." + i.level, null, icon(i.level), h("div", null, h("p", null, i.text), i.step && h("p", null, i.step),
      i.files && h("details", null, h("summary", null, h("span.more", null, "Xem file nào")), h("ul.files", null, i.files.map((f) => h("li.path", null, "~/" + f)))),
      h("div.actions", null, /"[^"]+"/.test(i.step) && button("Sao chép câu nhắn", () => copy(i.step.match(/"([^"]+)"/)[1], "Đã chép. Giờ mở agent và dán vào."), "quiet", "copy"),
        i.accept && button("Tôi tự sửa, bỏ qua", (e) => accept(e, i.accept, true), "quiet", "fine"),
        i.page.includes("/") && location.hash !== "#" + i.page && button("Xem vị trí file", () => go(i.page), "quiet", "folder"))))));
  }

  function accept(event, part, on) {
    act(event, async () => {
      state.data = Object.assign(state.data, await api("/api/accept", { part, on }));
      render();
      toast(on ? "Đã bỏ qua. File đổi tiếp thì bảng sẽ nhắc lại." : "Đã bật lại cảnh báo cho các file này.");
    });
  }

  function notice() {
    const items = urgent();
    if (!items.length) return null;
    const error = items.some((i) => i.level === "error");
    return h("details.notice" + (error ? ".error" : ""), { open: error },
      h("summary", null, icon(error ? "error" : "warn"), h("b", null, `${items.length} mục cần xem lại`), h("span", null, items[0].text), icon("down", "chevron")),
      attention(items), button("Mở trang Bộ cài", () => go("setup"), "link"));
  }

  function launcherOffer() {
    const l = state.data.launcher;
    if (l.created || !l.supported) return null;
    return h("section.offer", null, h("div", null, h("h3", null, "Lần sau mở nhanh hơn"),
      h("p.muted", null, l.desktop ? "Đặt biểu tượng ngoài màn hình và trong Start Menu." : l.dock ? "Ghim biểu tượng lên dock và thêm vào danh sách ứng dụng." : "Thêm biểu tượng vào danh sách ứng dụng của máy.")),
    button("Tạo biểu tượng", (e) => changeLauncher(e, "create")));
  }

  function changeLauncher(event, action) {
    act(event, async () => {
      state.data.launcher = await api("/api/launcher", { action });
      render();
      toast(action === "remove" ? "Đã gỡ biểu tượng." : state.data.launcher.partial ? "Mới tạo được một phần. Xem chi tiết ở trang Bộ cài, mục Biểu tượng mở nhanh." : state.data.launcher.desktop
        ? "Đã tạo. Hãy nhìn ra màn hình xem có biểu tượng “Bảng điều khiển BA” chưa."
        : state.data.launcher.dock ? "Đã ghim “Bảng điều khiển BA” lên dock."
        : "Đã tạo. Tìm “Bảng điều khiển BA” trong danh sách ứng dụng.");
    });
  }

  function startPage() {
    const view = master(".tasks", "Việc bạn có thể nhờ", () => {
      const rows = matches(state.query);
      return state.query.trim() ? (rows.length ? [["", rows]] : []) : grouped(rows, ([, g]) => g);
    }, ([, g]) => h("strong", null, g.task), taskDetail, (row) => { state.task = row[0]; });
    view.reveal(state.tasks.find(([name]) => name === state.task));
    const input = h("input", { type: "search", id: "ask", value: state.query, placeholder: "Tìm việc, ví dụ: biên bản họp", autocomplete: "off",
      onkeydown: (e) => view.step(e, false), oninput: (e) => { state.query = e.target.value; state.task = null; view.draw(); } });
    return h("div", null, notice(),
      h("div.ask", null, h("h2", null, h("label", { for: "ask" }, "Bạn muốn nhờ AI làm gì?")),
        h("p", null, `Chọn một việc, điền vài chỗ rồi gửi câu có sẵn cho ${agentNames()}. Không cần nhớ câu lệnh.`), input), view.root, launcherOffer());
  }

  // ---------- Skill ----------

  const kitSkill = (s) => s.source === "kit" || s.source === "company" || Boolean(s.guide);

  function toolLine(name) {
    const pack = state.data.packs.find((p) => p.name === name);
    const known = pack ? pack.title : name;
    const tokens = state.data.tokens.filter((t) => t.used_by.includes(name));
    return [h("dt", null, known), h("dd", null, h("span.path", null, name),
      pack ? [" · có ở ", pack.agents.join(", ")] : [" · ", tag("Chưa cài", "warn"), " Skill vẫn chạy và trả kết quả dạng văn bản."],
      tokens.length > 0 && [" · dùng ", tokens.map((t) => t.label).join(", ")])];
  }

  function skillDetail(skill) {
    if (!skill) return h("div.empty", null, h("p", null, "Không có skill nào khớp. Thử từ khác, hoặc xem tất cả skill trong thư mục cá nhân."));
    const g = skill.guide;
    const packs = g ? g.packs : [];
    return h("article.detail", null,
      h("header", null, h("h3", null, g ? g.task : skill.name), h("p.muted", null, h("span.path", null, skill.name), " · ", SOURCES[skill.source])),
      g ? [h("dl.facts", null, h("dt", null, "Dùng khi"), h("dd", null, g.when), h("dt", null, "Bạn nhận được"), h("dd", null, g.gives)), button("Dùng skill này", () => { state.task = skill.name; state.query = ""; go("start"); }, "primary")]
        : h("p", null, skill.description || "Không đọc được mô tả của skill này."),
      packs.length > 0 && h("section", null, h("h4", null, "Công cụ skill này dùng"), h("dl.facts", null, packs.map(toolLine))),
      h("section", null, h("h4", null, "Nằm ở đâu"),
        h("ul.places", null, skill.places.map((p) => h("li", null, h("div", null,
          h("p", null, h("b", null, p.agents.join(", ")), " ", p.condition && tag(...CONDITIONS[p.condition])),
          h("p.path", null, p.path), p.link && h("p.path", null, "Trỏ tới ", p.link)), placeActions(p))))),
      g && skill.description && h("details", null, h("summary", null, h("span.more", null, "Xem mô tả gốc dành cho AI")), h("p.small", null, skill.description)));
  }

  function skillsPage() {
    const own = state.data.skills.filter(kitSkill);
    const current = state.data.skills.find((s) => s.name === state.skill);
    if (current && !kitSkill(current)) state.all = true;
    const shown = () => {
      const rows = (state.all ? state.data.skills : own).filter((s) =>
        fold([s.name, s.guide && s.guide.task, s.guide && s.guide.title, s.guide && s.guide.keywords, s.description].join(" ")).includes(fold(state.find.trim())));
      const other = rows.filter((s) => !kitSkill(s));
      return [...grouped(rows.filter(kitSkill), (s) => s.guide), ...(other.length ? [["Ngoài bộ cài", other]] : [])];
    };
    const view = master(state.all ? ".long" : "", "Danh sách skill", shown, (s) => [h("strong", null, s.guide ? s.guide.task : s.name), s.guide && h("span.path", null, s.name)],
      skillDetail, (s) => { state.skill = s.name; });
    view.reveal(current);
    const mode = (all, label) => h("button", { type: "button", "aria-pressed": String(state.all === all), onclick: () => { state.all = all; state.skill = null; render(); } }, label);
    return h("div", null,
      h("div.head", null, h("h2", null, "Skill"),
        h("p", null, "Skill là bản hướng dẫn dạy AI làm một việc đúng quy trình. Bạn không cần gọi tên skill, chỉ cần nói việc cần làm.")),
      h("div.tools", null,
        h("input", { type: "search", "aria-label": "Tìm skill", placeholder: "Tìm skill", value: state.find, onkeydown: (e) => view.step(e, false), oninput: (e) => { state.find = e.target.value; view.draw(); } }),
        own.length < state.data.skills.length && h("div.seg", { role: "group", "aria-label": "Phạm vi" }, mode(false, `Skill BA (${own.length})`), mode(true, `Tất cả (${state.data.skills.length})`))),
      view.root);
  }

  // ---------- Dự án ----------

  function projectsPage() {
    const error = h("p.error-text", { role: "alert" });
    const input = h("input", { type: "text", "aria-label": "Đường dẫn thư mục dự án", placeholder: "Dán đường dẫn thư mục dự án", autocomplete: "off", spellcheck: "false" });
    const add = async (e) => {
      e.preventDefault();
      error.textContent = "";
      try {
        state.projects = (await api("/api/projects/add", { path: input.value })).projects;
        render();
        toast("Đã thêm dự án.");
      } catch (err) {
        if (!state.ended) error.textContent = err.message;
      }
    };
    const hide = (e, p) => act(e, async () => {
      state.projects = (await api("/api/projects/hide", { id: p.id })).projects;
      render();
      toast("Đã bỏ khỏi danh sách. Thư mục và bộ nhớ của dự án vẫn còn nguyên.");
    });
    const states = { missing: "Không tìm thấy thư mục", unreadable: "Không vào được thư mục", empty: "Chưa có bộ nhớ" };
    const damaged = state.damaged > 0 && h("p.muted.small", null, `${state.damaged} mục trong danh sách bị hỏng nên không hiện được. Dán lại đường dẫn dự án bị thiếu ở dưới để thêm lại.`);
    return h("div", null, h("div.head", null, h("h2", null, "Dự án"),
      h("p", null, "Xem lại những điều từng dự án đã chốt. Dự án tự hiện ở đây khi agent ghi vào bộ nhớ của nó.")),
    damaged,
    state.projects.length ? h("ul.rows.projects", null, state.projects.map((p) => h("li.row", null,
      h("div", null, h("h3", null, p.name, " ", p.state !== "ok" && tag(states[p.state], "warn")), h("p.path", null, p.path),
        h("p.muted.small", null, p.state === "ok" ? `${p.facts} điều đã ghi, gồm cả bản cũ · dùng gần nhất ${when(p.used)}`
          : p.state === "missing" ? "Có thể thư mục đã được chuyển hoặc đổi tên. Dán đường dẫn mới ở dưới để thêm lại." : p.state === "unreadable" ? "Hãy kiểm tra quyền truy cập, hoặc ổ đĩa mạng đã kết nối chưa." : "Thư mục còn, nhưng dự án chưa khởi tạo bộ nhớ.")),
      h("div.actions", null, p.state === "ok" && button("Xem điều đã chốt", (e) => openProject(e, p), "primary", "open"), button("Bỏ khỏi danh sách", (e) => hide(e, p), "quiet")))))
      : h("div.empty", null, h("p", null, h("b", null, "Chưa có dự án nào.")),
        h("p", null, "Mở thư mục dự án bằng agent rồi nhắn câu dưới đây. Dự án sẽ hiện ở trang này."),
        sampleBox("Khởi tạo bộ nhớ cho dự án này và ghi lại những điều đã chốt, cho tôi duyệt trước khi ghi.")),
    h("section", null, h("h3", null, "Thêm dự án có sẵn"), h("form.add", { onsubmit: add }, input, h("button", { type: "submit" }, "Thêm")), error));
  }

  // ---------- Bộ cài ----------

  function agentState(a) {
    if (a.orphan) return tag("Mất sổ cài đặt", "error");
    if (!a.installed) return tag("Chưa cài");
    if (!a.readable) return tag("Không đọc được sổ cài đặt", "error");
    const parts = [a.files, a.company && a.company.files].filter(Boolean);
    const count = (key) => parts.reduce((n, f) => n + (Array.isArray(f[key]) ? f[key].length : f[key]), 0);
    if (count("missing")) return tag(`Thiếu ${count("missing")} file`, "error");
    if (a.company && !a.company.readable) return tag("Không đọc được phần công ty", "error");
    if (count("modified")) return tag(`${count("modified")} file bị sửa`, "warn");
    if (count("unknown")) return tag(`${count("unknown")} file chưa kiểm tra được`, "warn");
    if (count("accepted")) return tag(`Đủ ${count("total")} file, ${count("accepted")} file bạn tự sửa`, "ok");
    return tag(`Đủ ${count("total")} file, nguyên vẹn`, "ok");
  }

  function healthy(a) {
    const parts = [a.files, a.company && a.company.files].filter(Boolean);
    return a.installed && a.readable && !(a.company && !a.company.readable) && parts.every((f) => !f.missing.length && !f.modified.length && !f.unknown.length);
  }

  function changed(a) {
    const undo = [["kit", a.files], ["company", a.company && a.company.files]].filter(([, f]) => f && f.accepted.length);
    const rows = [["Thiếu", "missing"], ["Bị sửa", "modified"], ["Chưa kiểm tra được", "unknown"], ["Bạn tự sửa", "accepted"]].flatMap(([label, key]) =>
      [a.files, a.company && a.company.files].filter(Boolean).flatMap((f) => f[key].map((path) => `${label}: ~/${path}`)));
    return rows.length > 0 && h("details", null, h("summary", null, h("span.more", null, "Xem danh sách")), h("ul.files", null, rows.map((r) => h("li.path", null, r))),
      undo.length > 0 && h("div.actions", null, undo.map(([part]) => button(part === "kit" ? "Nhắc lại file tôi tự sửa" : "Nhắc lại file tôi tự sửa (phần công ty)", (e) => accept(e, a.id + "/" + part, false), "quiet"))));
  }

  function rights(p) {
    const all = [["Tự kết nối mạng", p.network], ["Đọc lịch sử chat", p.history], ["Ghi ra hệ thống ngoài", p.external_write]];
    const has = all.filter(([, v]) => v === true).map(([t]) => tag(t, "warn"));
    const unknown = all.filter(([, v]) => v === null).map(([t]) => t.toLowerCase());
    if (!has.length && !unknown.length) return h("span.muted", null, "Không có");
    return h("div.links", null, has, unknown.length > 0 && h("span.muted", null, "Chưa rõ: " + unknown.join(", ")));
  }

  // Mỗi ô là một file của bộ cài, file lệch dồn về cuối để dễ thấy.
  function strip(a) {
    const parts = [a.files, a.company && a.company.files].filter(Boolean);
    const sum = (key) => parts.reduce((n, f) => n + f[key].length, 0);
    const total = parts.reduce((n, f) => n + f.total, 0);
    const bad = [["accepted", sum("accepted")], ["unknown", sum("unknown")], ["modified", sum("modified")], ["missing", sum("missing")]];
    const cells = [...Array(Math.max(0, total - bad.reduce((n, [, c]) => n + c, 0))).fill("good"), ...bad.flatMap(([k, c]) => Array(c).fill(k))];
    const across = 48;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [k, v] of Object.entries({ viewBox: `0 0 ${across * 8 - 2} ${Math.ceil(cells.length / across) * 12 - 3}`, class: "strip", "aria-hidden": "true" })) svg.setAttribute(k, v);
    cells.forEach((kind, i) => {
      const cell = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      for (const [k, v] of Object.entries({ x: (i % across) * 8, y: Math.floor(i / across) * 12, width: 6, height: 9, rx: 1.5, class: kind })) cell.setAttribute(k, v);
      svg.append(cell);
    });
    return svg;
  }

  function agentRow(a) {
    const bare = !a.installed && !a.orphan;
    return h("li.agent", null,
      h("div", null, h("h3", null, a.name), h("p.muted", null, a.version ? ["Phiên bản ", a.version, a.company && " + công ty"] : bare ? "Chưa cài bộ này" : "Chưa rõ phiên bản")),
      h("div", null, a.installed && a.readable && a.files && strip(a), h("p", null, !bare && agentState(a)), a.readable && changed(a)),
      h("p.muted", null, a.installed && ["Cài lúc ", when(a.installed_at), h("br"), a.restore ? "Có bản lưu để quay lại" : "Chưa có bản lưu để quay lại"]));
  }

  function table(headers, rows) {
    return h("div.scroll", null, h("table", null, h("thead", null, h("tr", null, headers.map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", null, rows.map((cells) => h("tr", null, cells.map((c, i) => h(i ? "td" : "th", i ? null : { scope: "row" }, c)))))));
  }

  function ask({ title, text, note, yes, no, danger }) {
    return new Promise((resolve) => {
      const dialog = $("consent");
      $("consent-title").textContent = title;
      $("consent-text").textContent = text;
      $("consent-note").textContent = note || "";
      $("consent-note").hidden = !note;
      $("consent-yes").textContent = yes;
      $("consent-yes").className = danger ? "danger" : "primary";
      $("consent-no").textContent = no;
      const done = (answer) => { dialog.onclose = null; dialog.close(); resolve(answer); };
      $("consent-yes").onclick = () => done(true);
      $("consent-no").onclick = () => done(false);
      dialog.onclose = () => resolve(false);
      dialog.showModal();
      $("consent-no").focus();
    });
  }

  function consentRow(c) {
    const flip = async (e) => {
      const target = e.currentTarget;
      if (!c.on && !(await ask({ title: `Cho ${c.name} đọc các câu bạn đã gõ?`, text: state.data.notice, note: "Bạn tắt lại được bất cứ lúc nào ở trang này.", yes: "Cho phép", no: "Không cho phép" }))) return;
      await act({ currentTarget: target }, async () => {
        Object.assign(c, await api("/api/consent", { agent: c.agent, on: !c.on }));
        render();
        toast(c.on ? `${c.name} được đọc lịch sử chat.` : `Đã tắt quyền đọc lịch sử chat của ${c.name}.`);
      });
    };
    return h("li.row", null, h("div", null, h("b", null, c.name),
      h("p.muted.small", null, !c.readable ? "Không đọc được trạng thái đã lưu." : c.on && c.since ? "Bạn cho phép ngày " + c.since.split("-").reverse().join("/") + "." : c.on ? "Đang cho phép." : "Chưa cho phép."),
      c.blocked && h("p.small", null, c.blocked)),
    h("button.switch", { type: "button", role: "switch", "aria-checked": String(c.on), "aria-label": "Cho " + c.name + " đọc lịch sử chat", disabled: Boolean(c.blocked) || !c.readable, onclick: flip }, h("i"), c.on ? "Bật" : "Tắt"));
  }

  function trayRow(l) {
    const flip = (e) => act(e, async () => {
      state.data.launcher = await api("/api/launcher", { action: l.tray ? "tray_off" : "tray_on" });
      render();
      toast(state.data.launcher.tray ? "Đã bật. Biểu tượng hiện ở khay hệ thống sau vài giây." : "Đã tắt biểu tượng khay hệ thống.");
    });
    return h("li.row", null, h("div", null, h("b", null, "Khay hệ thống"),
      h("p.muted.small", null, l.tray_supported ? "Luôn có ở góc màn hình và tự hiện lại khi đăng nhập. Menu mở bảng này và các dự án gần đây." : "Máy này chưa có thư viện khay hệ thống nên chưa bật được.")),
    h("button.switch", { type: "button", role: "switch", "aria-checked": String(l.tray), "aria-label": "Hiện biểu tượng ở khay hệ thống", disabled: !l.tray && !l.tray_supported, onclick: flip }, h("i"), l.tray ? "Bật" : "Tắt"));
  }

  function tokenRow(t) {
    const permission = { private: "Chỉ tài khoản của bạn đọc được", unknown: "Chưa kiểm tra được quyền đọc file" }[t.permission];
    return h("li.row", null, h("div", null, h("h3", null, t.label, " ", t.exists ? tag("Có file", "ok") : tag("Chưa có file")),
      h("p.path", null, t.path),
      h("p.muted.small", null, t.exists ? [t.permission !== "open" && [permission, " · "], "Sửa lần cuối ", when(t.saved)] : t.help),
      t.warnings.map((w) => h("p.error-text", null, w))), placeActions(t));
  }

  // Phần trình duyệt chỉ ghép ở trang: tên, số bản và cỡ cửa sổ.
  function browserLine() {
    const agent = navigator.userAgent;
    const found = [["Edge", /Edg\/(\d+)/], ["Firefox", /Firefox\/(\d+)/], ["Chrome", /Chrome\/(\d+)/], ["Safari", /Version\/(\d+).*Safari/]].map(([name, rule]) => [name, agent.match(rule)]).find(([, m]) => m);
    return `Trình duyệt: ${found ? found[0] + " " + found[1][1] : "loại khác"}, ${APP ? "cửa sổ riêng" : "thẻ thường"}, ${innerWidth}×${innerHeight}`;
  }

  const reportText = () => `${state.note.trim() ? "Mô tả:\n" + state.note.trim() + "\n\n" : ""}${state.report.text}\n${state.report.browser}\n`;

  // Người dùng thấy đúng từng chữ sẽ được chép hoặc lưu; bảng không gửi đi đâu.
  function reportSection() {
    const make = (e) => act(e, async () => {
      state.report = Object.assign(await api("/api/report"), { browser: browserLine() });
      render();
      const field = $("report-note");
      field.focus({ preventScroll: true });
      field.closest("section").scrollIntoView({ block: "start" });
    });
    const intro = [h("h3", null, "Báo lỗi"), h("p.lead", null, "Tạo báo cáo để gửi người hỗ trợ khi bộ cài gặp lỗi. Báo cáo không chép tên người dùng, tên máy, tên dự án, skill riêng, tên công ty, vị trí và nội dung khóa truy cập. Bảng không tự gửi đi đâu.")];
    if (!state.report) return h("section", null, intro, button("Tạo báo cáo lỗi", make));
    const preview = h("pre.report", { tabindex: "0", role: "region", "aria-label": "Nội dung báo cáo" }, reportText());
    const save = () => {
      const url = URL.createObjectURL(new Blob([reportText()], { type: "text/plain;charset=utf-8" }));
      h("a", { href: url, download: "bao-loi-ba-ai-os.txt" }).click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      toast("Trình duyệt đang lưu bao-loi-ba-ai-os.txt, thường nằm trong thư mục tải xuống.");
    };
    return h("section", null, intro,
      h("div.field", null, h("label", { for: "report-note" }, "Bạn đang làm gì và thấy lỗi gì?"),
        h("textarea", { id: "report-note", rows: 3, value: state.note, "aria-describedby": "report-hint", oninput: (e) => { state.note = e.target.value; preview.textContent = reportText(); } }),
        h("p.note", { id: "report-hint" }, "Phần này được giữ nguyên chữ bạn gõ, nên đừng ghi tên khách hàng, mật khẩu hoặc đường dẫn riêng.")),
      h("h4", null, "Toàn bộ nội dung sẽ chép hoặc lưu"), preview,
      h("div.actions", null, button("Sao chép báo cáo", () => copy(reportText(), "Đã chép báo cáo. Dán vào tin nhắn cho người hỗ trợ."), "primary", "copy"), button("Lưu thành file", save), button("Tạo lại", make, "quiet")));
  }

  const SETUP = {
    status(d) {
      const notes = d.attention.filter((i) => i.level === "info");
      return [urgent().length > 0 && h("section.todo-first", null, h("h3", null, "Việc cần xem lại"), attention(urgent())),
        h("h3.verdict", null, urgent().length ? "Từng agent" : verdict(d)), h("ul.agents", null, d.agents.map(agentRow)),
        h("p.note", null, "Mỗi ô là một file, so với bản lúc cài. Trang này không lên mạng nên không biết có bản mới hay chưa."),
        notes.length > 0 && h("section", null, h("h3", null, "Thông tin thêm"), attention(notes)),
        h("section", null, h("h3", null, "Cập nhật, bật tắt agent, quay lại bản trước"),
          h("p", null, "Mở thư mục bộ cài bằng agent rồi nhắn việc cần làm."), sampleBox("Cập nhật bộ này, cho tôi xem trước thay đổi.")),
        reportSection()];
    },
    tools(d) {
      return [d.consent.length > 0 && h("section", null, h("h3", null, "Cho phép đọc lịch sử chat"),
        h("p.lead", null, "Chỉ dùng để tìm việc bạn hay lặp lại và gợi ý biến thành skill. Mỗi agent có công tắc riêng."), h("ul.rows", null, d.consent.map(consentRow))),
      h("section", null, h("h3", null, "Công cụ trên máy"),
        h("p.lead", null, "Công cụ là chương trình nhỏ mà skill gọi tới. Các công cụ chạy ngay trên máy, nhưng nội dung agent đọc vẫn có thể được gửi tới nhà cung cấp AI."),
        table(["Công cụ", "Dùng bởi", "Quyền đặc biệt"], d.packs.map((p) => [
          [p.title, h("p.path", null, [p.title === p.name ? "" : p.name, p.versions.join(", ")].filter(Boolean).join(" ")), p.origin === "external" && tag("Bộ cài không quản lý", "warn")],
          p.used_by.length ? h("div.links", null, p.used_by.map(skillButton)) : h("span.muted", null, p.name === "control-panel" ? "Bạn mở khi cần" : "Agent gọi khi cần"),
          rights(p)])))];
    },
    tokens(d) {
      return [h("p.lead", null, "Khóa truy cập (token) cho phép agent đọc hoặc ghi vào hệ thống của công ty. Trang chỉ xem file có tồn tại hay không, không đọc và không hiện nội dung. Có file chưa có nghĩa là token còn dùng được."),
        h("ul.rows", null, d.tokens.map(tokenRow))];
    },
    files(d) {
      const outside = d.skills.filter((s) => s.source === "external");
      const made = d.skills.filter((s) => s.source === "habit").length;
      return [h("div.rows", null, d.locations.map((g) => h("details.fold", null,
        h("summary", null, h("span", null, h("b", null, g.title), h("span.muted", null, g.note)), icon("down", "chevron")),
        g.rows.map((r) => h("div.row", null, h("div", null, h("p", null, r.label, " ", !r.exists && tag("Không thấy", "warn")), h("p.path", null, r.path)), placeActions(r)))))),
      h("section", null, h("h3", null, "Skill ngoài bộ cài"), made > 0 && h("p", null, `Có ${made} skill bạn tạo từ việc hay lặp lại.`), h("p.lead", null, outside.length
        ? [`Có ${outside.length} skill khác trong thư mục cá nhân không do bộ cài quản lý, gồm đồ bạn tự gắn thêm hoặc do công cụ khác đặt vào. Bộ cài không cập nhật và không gỡ các skill này. `, button("Xem danh sách", () => { state.all = true; state.skill = outside[0].name; state.find = ""; go("skills"); }, "link")]
        : "Không thấy skill nào ngoài bộ cài trong thư mục cá nhân."))];
    },
    launcher(d) {
      const l = d.launcher;
      if (!l.supported) return h("p", null, "Bản này chưa tạo được biểu tượng trên hệ điều hành của bạn. Hãy nhắn agent: “Mở bảng điều khiển.”");
      return h("ul.rows", null, h("li.row", null, h("div", null, h("b", null, "Biểu tượng ứng dụng"),
        h("p.muted", null, l.created ? "Đã có biểu tượng “Bảng điều khiển BA”." : "Chưa có biểu tượng. Bạn cũng có thể nhắn agent: “Mở bảng điều khiển.”"),
        l.partial && h("p.error-text", null, "Có chỗ chưa tạo được: " + l.partial + ".")),
      h("div.actions", null, l.created && button("Gỡ biểu tượng", (e) => changeLauncher(e, "remove"), "quiet"), button(l.created ? "Tạo lại biểu tượng" : "Tạo biểu tượng", (e) => changeLauncher(e, "create")))),
      trayRow(l));
    }
  };

  function verdict(d) {
    const installed = d.agents.filter((a) => a.installed || a.orphan);
    if (!installed.length) return "Chưa cài cho agent nào";
    const bad = installed.filter((a) => !healthy(a));
    if (!bad.length) return installed.some((a) => [a.files, a.company && a.company.files].some((f) => f && f.accepted.length)) ? "Bộ cài đủ file" : "Bộ cài nguyên vẹn";
    return bad.length === installed.length && bad.length > 1 ? "Các agent cần xem lại" : `${bad.map((a) => a.name).join(", ")} cần xem lại`;
  }

  function setupPage() {
    const d = state.data;
    const tabs = Object.keys(TABS).filter((t) => t !== "tokens" || d.tokens.length);
    const asked = location.hash.split("/")[1];
    const tab = tabs.includes(asked) ? asked : "status";
    return h("div", null, h("div.head.setup", null, h("h2", null, "Bộ cài"), h("span.muted", null, "Kiểm tra lúc " + new Date(d.checked_at).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })),
        button("Kiểm tra lại", (e) => act(e, async () => { await load(); toast("Đã kiểm tra lại."); }))),
      h("nav.tabs", { "aria-label": "Các phần của bộ cài" }, tabs.map((t) => h("a", { href: "#setup/" + t, "aria-current": t === tab ? "page" : null }, TABS[t]))),
      h("div.tab", null, SETUP[tab](d)));
  }

  // ---------- điều hướng ----------

  const pageName = () => {
    const name = location.hash.slice(1).split("/")[0];
    return PAGES.includes(name) ? name : "start";
  };

  function go(page) {
    if (location.hash === "#" + page) navigate();
    else if (APP) location.replace("#" + page);  // Không tạo lịch sử thì nút Thoát mới đóng được cửa sổ.
    else location.hash = page;
  }

  function slim(on) {
    document.body.classList.toggle("slim", on);
    $("fold").setAttribute("aria-expanded", String(!on));
    $("fold").title = on ? "Mở rộng thanh bên" : "Thu gọn thanh bên";
    $("fold").setAttribute("aria-label", $("fold").title);
  }

  function rail() {
    const count = urgent().length;
    $("badge").hidden = !count;
    $("badge").textContent = count;
    $("badge").setAttribute("aria-label", count + " mục cần xem lại");
    const recent = state.projects.filter((p) => p.state === "ok").slice(0, 4);
    $("recent").parentElement.hidden = !recent.length;
    $("recent").replaceChildren(...recent.map((p) => h("li", null, h("button", { type: "button", title: p.path, onclick: (e) => openProject(e, p) }, h("span", null, p.name), icon("open")))));
  }

  function render() {
    if (state.ended || !state.data) return;
    const page = pageName();
    const focused = sign(document.activeElement) || state.last;
    state.last = null;
    rail();
    document.querySelectorAll(".rail nav a").forEach((a) => (a.dataset.page === page ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
    main.replaceChildren({ start: startPage, skills: skillsPage, projects: projectsPage, setup: setupPage }[page]());
    // Trang vẽ lại thì trả con trỏ bàn phím về đúng nút vừa bấm.
    if (focused) ([...main.querySelectorAll("button, input, textarea, a, summary")].find((n) => sign(n) === focused) || main).focus({ preventScroll: true });
  }

  function navigate() {
    if (state.ended) return;
    render();
    window.scrollTo(0, 0);
    main.focus({ preventScroll: true });
  }

  async function load() {
    const [data, projects] = await Promise.all([api("/api/inventory"), api("/api/projects")]);
    state.data = data;
    state.report = null;  // Số liệu vừa đổi thì báo cáo cũ không còn đúng.
    state.tasks = Object.entries(data.catalog).filter(([name]) => data.skills.some((s) => s.name === name));
    state.projects = projects.projects;
    state.damaged = projects.damaged;
    main.removeAttribute("aria-busy");
    render();
  }

  async function init() {
    const key = new URLSearchParams(location.hash.slice(1)).get("k");
    if (key) history.replaceState(null, "", location.pathname);
    try { state.token = sessionStorage.getItem(TOKEN); } catch (_err) { /* trình duyệt chặn lưu phiên */ }
    if (key) {
      const response = await fetch("/api/session", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key }) }).catch(() => null);
      if (response && response.ok) {
        state.token = (await response.json()).token;
        try { sessionStorage.setItem(TOKEN, state.token); } catch (_err) { /* giữ trong bộ nhớ trang */ }
      }
    }
    if (!state.token) return stop("Cần mở lại bảng điều khiển", "Đường dẫn này chỉ dùng được một lần.");
    addEventListener("hashchange", navigate);
    NARROW.addEventListener("change", () => { if (["start", "skills"].includes(pageName())) render(); });
    $("fold").addEventListener("click", () => {
      const next = !document.body.classList.contains("slim");
      slim(next);
      // Mỗi lần mở là một cổng mới nên localStorage không giữ được; cookie của 127.0.0.1 thì giữ.
      document.cookie = `ba_panel_slim=${next ? 1 : 0}; path=/; max-age=31536000; samesite=strict`;
    });
    if (APP) {
      document.addEventListener("click", (e) => {
        const link = e.target.closest('a[href^="#"]');
        if (link) { e.preventDefault(); go(link.getAttribute("href").slice(1)); }
      });
    }
    // Đang gõ hoặc bấm thì báo cho máy chủ biết để trang không tự tắt giữa chừng.
    let told = Date.now();
    const alive = () => { if (!state.ended && Date.now() - told > 60000) { told = Date.now(); api("/api/alive").catch(() => {}); } };
    document.addEventListener("input", alive);
    document.addEventListener("click", alive);
    $("close").addEventListener("click", async (e) => {
      const typed = Object.values(state.forms).some((f) => Object.values(f).some((v) => typeof v === "string" && v.trim())) || state.note.trim();
      if (typed && !(await ask({ title: "Thoát bảng điều khiển?", text: "Nội dung bạn đang điền sẽ mất.", yes: "Thoát", no: "Ở lại", danger: true }))) return;
      await act({ currentTarget: $("close") }, async () => { await api("/api/close", {}); stop("Đã thoát bảng điều khiển", "Bạn có thể đóng cửa sổ này."); window.close(); }); });
    try {
      await load();
      if (pageName() === "start") $("ask").focus();
    } catch (err) {
      if (!state.ended) main.replaceChildren(h("div.stop", null, h("h2", null, "Chưa kiểm tra được bộ cài"), h("p", null, err.message), h("p", null, button("Thử lại", () => location.reload(), "primary"))));
    }
    return undefined;
  }

  slim(document.cookie.includes("ba_panel_slim=1"));
  init();
  requestAnimationFrame(() => requestAnimationFrame(() => document.body.classList.add("ready")));
})();
