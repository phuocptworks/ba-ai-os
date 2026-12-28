"use strict";

(() => {
  // ---------------------------------------------------------------------------
  // 1. Constants, Preferences & Application State
  // ---------------------------------------------------------------------------
  const SESSION_TOKEN_KEY = "ba_mem_session_token_v1";
  const SCRIPT_3D_URL = "./vendor/3d-force-graph.min.js";
  const LIST_PAGE_SIZE = 100;
  const DIM_ALPHA = 0.28;
  const BASE_LINK_WIDTH = { supersedes: 1.7, relation: 1.5, mention: 0.7 };
  const MAX_3D_LABELS = 28;
  const MAX_2D_LABELS = 90;
  const SLOW_3D_FPS = 12;

  const STATUS_META = {
    active: { label: "Đang hiệu lực", pillClass: "pill-active", order: 0 },
    future: { label: "Hiệu lực tương lai", pillClass: "pill-future", order: 1 },
    superseded: { label: "Đã bị thay", pillClass: "pill-superseded", order: 2 },
    expired: { label: "Đã hết hiệu lực", pillClass: "pill-expired", order: 3 }
  };

  const state = {
    token: null,
    project: "",
    path: "",
    rev: "",
    overview: null,
    facts: [],
    factById: new Map(),
    conflictIds: new Set(),
    conflictPeers: new Map(), // factId -> Set<peerId>
    entityIndex: new Map(), // entityName -> { name, facts: Set<id>, relations: Array }

    tab: "graph",
    graphMode: "2d",
    showOldFacts: true,
    hideSingleEntities: false,
    listStatus: "all",
    listSort: "newest",
    sortBeforeSearch: null,
    listVisibleCount: LIST_PAGE_SIZE,

    searchQuery: "",
    searchHits: new Map(), // factId -> { id, score, weak }
    searchHitOrder: [],

    selectedNodeId: null,
    selectedNodeType: null, // "fact" | "entity"
    highlightNodes: new Set(),
    highlightLinks: new Set(),

    graphData: { nodes: [], links: [] },
    graphNodeById: new Map(),
    graphInstance: null,
    graphInstanceMode: null,
    graphMountSeq: 0,
    graphResizeObserver: null,
    userMovedGraph: false, // người dùng đã kéo/phóng/chọn thì không tự vừa khung nữa
    lastTickFit: 0,
    slow3DNotified: false,

    script3DPromise: null,
    // Luôn xoay; chỉ đứng yên khi hệ điều hành yêu cầu giảm chuyển động.
    autoRotate3D: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    particle3DRafId: 0,
    mention3DBatch: null,
    light3D: false,
    label3DFinalTimer: 0,
    label3DLayout: [],
    label3DLayoutAt: 0,
    label3DLayoutKey: "",
    label3DPool: [],
    label3DRafId: 0,
    label3DEngineActive: false,
    label3DControlsCleanup: null,

    unlinkedDismissed: false,
    serverClosed: false,

    activeModalId: null,
    modalReturnFocus: null,
    deletePreviewValid: false,
    deletePreviewSeq: 0,
    deleteTargetId: null,
    replaceTargetId: null,
    replaceOriginal: "",
    expireTargetId: null
  };

  // ---------------------------------------------------------------------------
  // 2. DOM References & Safe Helpers (DOM API + textContent only)
  // ---------------------------------------------------------------------------
  const $ = (id) => document.getElementById(id);

  const dom = {
    projectName: $("project-name"),
    projectPath: $("project-path"),
    searchForm: $("search-form"),
    searchInput: $("search-input"),
    searchKbd: $("search-kbd"),
    searchClear: $("search-clear"),
    btnConflicts: $("btn-conflicts"),
    conflictsCount: $("conflicts-count"),
    btnRefresh: $("btn-refresh"),
    btnClose: $("btn-close"),

    alertBanner: $("alert-banner"),
    alertText: $("alert-text"),
    alertAction: $("alert-action"),
    alertDismiss: $("alert-dismiss"),
    unlinkedBanner: $("unlinked-banner"),
    unlinkedText: $("unlinked-text"),
    unlinkedDismiss: $("unlinked-dismiss"),
    searchBanner: $("search-banner"),
    searchSummary: $("search-summary"),
    searchWeakBadge: $("search-weak-badge"),
    searchOldHint: $("search-old-hint"),
    btnSearchFit: $("btn-search-fit"),
    btnSearchReset: $("btn-search-reset"),

    tabGraph: $("tab-graph"),
    tabList: $("tab-list"),
    graphControls: $("graph-controls"),
    btnMode2D: $("btn-mode-2d"),
    btnMode3D: $("btn-mode-3d"),
    filterShowOld: $("filter-show-old"),
    filterHideSingle: $("filter-hide-single"),
    btnFit: $("btn-fit"),
    listControls: $("list-controls"),
    listStatusFilter: $("list-status-filter"),
    listSort: $("list-sort"),
    listSortMatch: $("list-sort-match"),
    listCounts: $("list-counts"),

    panelGraph: $("panel-graph"),
    graphStage: $("graph-stage"),
    graphMount: $("graph-mount"),
    graph3DLabels: $("graph-3d-labels"),
    btnZoomIn: $("btn-zoom-in"),
    btnZoomOut: $("btn-zoom-out"),
    graphLegend: $("graph-legend"),
    storeSize: $("store-size"),
    legendCounts: {
      active: $("count-active"), old: $("count-old"), entity: $("count-entity"),
      relation: $("count-relation"), supersedes: $("count-supersedes"), mention: $("count-mention")
    },
    graphEmpty: $("graph-empty"),
    graphEmptyTitle: $("graph-empty-title"),
    graphEmptyDesc: $("graph-empty-desc"),
    graphEmptyAction: $("graph-empty-action"),
    graphLoading: $("graph-loading"),
    graphLoadingText: $("graph-loading-text"),

    panelList: $("panel-list"),
    listItems: $("list-items"),
    listPagination: $("list-pagination"),
    btnListMore: $("btn-list-more"),
    listEmpty: $("list-empty"),
    listEmptyTitle: $("list-empty-title"),
    listEmptyDesc: $("list-empty-desc"),

    detailPanel: $("detail-panel"),
    detailTitle: $("detail-title"),
    detailSubtitle: $("detail-subtitle"),
    btnDetailClose: $("btn-detail-close"),
    detailBody: $("detail-body"),
    detailActions: $("detail-actions"),
    btnActionReplace: $("btn-action-replace"),
    btnActionNewest: $("btn-action-newest"),
    btnActionExpire: $("btn-action-expire"),
    btnActionDelete: $("btn-action-delete"),

    stateOverlay: $("state-overlay"),
    stateIcon: $("state-icon"),
    stateTitle: $("state-title"),
    stateDesc: $("state-desc"),
    stateCode: $("state-code"),
    stateAction: $("state-action"),

    modalBackdrop: $("modal-backdrop"),
    modalReplace: $("modal-replace"),
    formReplace: $("form-replace"),
    replaceFactId: $("replace-fact-id"),
    replaceText: $("replace-text"),
    replaceTextCount: $("replace-text-count"),
    replaceSource: $("replace-source"),
    replaceEntities: $("replace-entities"),
    replaceRelations: $("replace-relations"),
    replaceTags: $("replace-tags"),
    replaceReason: $("replace-reason"),
    replaceError: $("replace-error"),
    replaceErrorText: $("replace-error-text"),
    replaceErrorReload: $("replace-error-reload"),
    replaceNoChange: $("replace-nochange"),
    btnReplaceCancel: $("btn-replace-cancel"),
    btnReplaceCloseX: $("btn-replace-close-x"),
    btnReplaceSubmit: $("btn-replace-submit"),

    modalExpire: $("modal-expire"),
    formExpire: $("form-expire"),
    expireFactSummary: $("expire-fact-summary"),
    expireDate: $("expire-date"),
    expireDateText: $("expire-date-text"),
    expireReason: $("expire-reason"),
    expireError: $("expire-error"),
    expireErrorText: $("expire-error-text"),
    expireErrorReload: $("expire-error-reload"),
    btnExpireCancel: $("btn-expire-cancel"),
    btnExpireCloseX: $("btn-expire-close-x"),
    btnExpireSubmit: $("btn-expire-submit"),

    modalDelete: $("modal-delete"),
    formDelete: $("form-delete"),
    deleteProjectName: $("delete-project-name"),
    deleteFactSummary: $("delete-fact-summary"),
    deleteModeGroup: $("delete-mode-group"),
    deleteModeRestore: $("delete-mode-restore"),
    deleteModeHistory: $("delete-mode-history"),
    deletePreviewLoading: $("delete-preview-loading"),
    deletePreviewBox: $("delete-preview-box"),
    deletePreviewDeleteList: $("delete-preview-delete-list"),
    deletePreviewRestoreList: $("delete-preview-restore-list"),
    deleteError: $("delete-error"),
    deleteErrorText: $("delete-error-text"),
    deleteErrorReload: $("delete-error-reload"),
    btnDeleteCancel: $("btn-delete-cancel"),
    btnDeleteCloseX: $("btn-delete-close-x"),
    btnDeleteSubmit: $("btn-delete-submit"),

    modalConflicts: $("modal-conflicts"),
    conflictsList: $("conflicts-list"),
    btnConflictsClose: $("btn-conflicts-close"),
    btnConflictsCloseX: $("btn-conflicts-close-x"),

    modalClose: $("modal-close"),
    closeProjectName: $("close-project-name"),
    btnCloseCancel: $("btn-close-cancel"),
    btnCloseCloseX: $("btn-close-close-x"),
    btnCloseConfirm: $("btn-close-confirm"),

    toastRegion: $("toast-region")
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function escapeHtml(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function truncate(text, maxLen) {
    const s = String(text || "").replace(/\s+/g, " ").trim();
    if (s.length <= maxLen) return s;
    return s.slice(0, Math.max(1, maxLen - 1)).trimEnd() + "…";
  }

  function formatNumber(n) {
    return Number(n || 0).toLocaleString("vi-VN");
  }

  function formatBytes(bytes) {
    const val = Number(bytes || 0);
    if (val < 1024) return val + " B";
    if (val < 1024 * 1024) return (val / 1024).toFixed(1).replace(".", ",") + " KB";
    return (val / (1024 * 1024)).toFixed(2).replace(".", ",") + " MB";
  }

  function todayIsoDate() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  // Ngày dd/mm/yyyy; thời điểm ISO đổi sang giờ của máy.
  function formatDate(value) {
    const s = String(value || "");
    const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
    if (day) return day[3] + "/" + day[2] + "/" + day[1];
    const at = new Date(s);
    if (!s || Number.isNaN(at.getTime())) return s;
    const p = (n) => String(n).padStart(2, "0");
    return (
      p(at.getDate()) + "/" + p(at.getMonth() + 1) + "/" + at.getFullYear() +
      " " + p(at.getHours()) + ":" + p(at.getMinutes())
    );
  }

  function statusInfo(status) {
    return STATUS_META[status] || { label: String(status || "chưa rõ"), pillClass: "pill-superseded", order: 9 };
  }

  function isOldStatus(status) {
    return status === "superseded" || status === "expired";
  }

  function entityNodeId(name) {
    return "ent:" + name;
  }

  function factNodeId(id) {
    return "fact:" + id;
  }

  function linkEndpointId(endpoint) {
    return endpoint && typeof endpoint === "object" ? endpoint.id : endpoint;
  }

  // ---------------------------------------------------------------------------
  // 3. Palette & Reduced Motion
  // ---------------------------------------------------------------------------
  const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

  function prefersReducedMotion() {
    return motionQuery.matches;
  }

  // Một bảng màu sáng duy nhất, khớp với biến CSS trong style.css.
  const PALETTE = {
    canvasBg: "#f7f8fa",
    gridDot: "#d3d9e2",
    ink: "#17202e",
    fact: "#2f6fde",
    future: "#0e8aa8",
    oldStroke: "#7b8798",
    oldFill: "#e6eaf0",
    entity: "#e8630a",
    // Bóng đổ của 3D làm màu sẫm đi, nên 3D dùng tông sáng hơn.
    fact3D: "#5a92f7",
    entity3D: "#ff8b3d",
    cardBg: "#ffffff",
    hitRing: "#d99a00",
    selectedRing: "#17202e",
    conflictRing: "#c92a2a",
    edgeMention: "rgba(100, 116, 139, 0.24)",
    edgeMentionHi: "rgba(71, 85, 105, 0.8)",
    edgeRelation: "rgba(27, 87, 168, 0.62)",
    edgeRelationHi: "#1b57a8",
    edgeSupersedes: "rgba(201, 42, 82, 0.75)",
    edgeSupersedesHi: "#c92a52",
    dimMention: "rgba(100, 116, 139, 0.12)",
    dimRelation: "rgba(27, 87, 168, 0.2)",
    dimSupersedes: "rgba(201, 42, 82, 0.25)",
    labelBg: "#ffffff",
    labelBorder: "#d5dbe4",
    particle: "#0d9488"
  };

  function getPalette() {
    return PALETTE;
  }

  // ---------------------------------------------------------------------------
  // 4. Notifications, Blocking States & API Client
  // ---------------------------------------------------------------------------
  function showToast(message, tone) {
    const toast = el("div", "toast " + (tone ? "toast-" + tone : "toast-ok"), message);
    dom.toastRegion.appendChild(toast);
    window.setTimeout(() => {
      toast.remove();
    }, tone === "warn" || tone === "error" ? 6500 : 3800);
  }

  let alertActionCallback = null;

  function showAlertBanner(message, actionLabel, onAction) {
    dom.alertText.textContent = message;
    alertActionCallback = typeof onAction === "function" ? onAction : null;
    if (actionLabel && alertActionCallback) {
      dom.alertAction.textContent = actionLabel;
      dom.alertAction.hidden = false;
    } else {
      dom.alertAction.hidden = true;
    }
    dom.alertBanner.hidden = false;
  }

  function hideAlertBanner() {
    dom.alertBanner.hidden = true;
    alertActionCallback = null;
  }

  let stateActionCallback = null;

  function showBlockingState(opts) {
    dom.stateIcon.textContent = opts.icon || "";
    dom.stateTitle.textContent = opts.title || "";
    dom.stateDesc.textContent = opts.desc || "";
    if (opts.code) {
      dom.stateCode.textContent = opts.code;
      dom.stateCode.hidden = false;
    } else {
      dom.stateCode.hidden = true;
    }
    stateActionCallback = typeof opts.onAction === "function" ? opts.onAction : null;
    if (opts.actionLabel && stateActionCallback) {
      dom.stateAction.textContent = opts.actionLabel;
      dom.stateAction.hidden = false;
    } else {
      dom.stateAction.hidden = true;
    }
    dom.stateOverlay.hidden = false;
  }

  function hideBlockingState() {
    dom.stateOverlay.hidden = true;
    stateActionCallback = null;
  }

  function showSessionExpiredState(detailMessage) {
    try {
      window.sessionStorage.removeItem(SESSION_TOKEN_KEY);
    } catch (_err) {
      // ignore
    }
    state.token = null;
    destroyGraph();
    closeActiveModal();
    showBlockingState({
      title: "Phiên làm việc đã hết hạn",
      desc:
        detailMessage ||
        "Mã mở phiên chỉ dùng một lần hoặc máy chủ đã khởi động lại. Hãy mở lại dự án từ Bảng điều khiển BA, hoặc chạy lại lệnh dưới đây.",
      code: "local_memory.py <du-an> ui"
    });
  }

  function showDisconnectedBanner() {
    if (state.serverClosed) return;
    showAlertBanner(
      "Mất kết nối tới máy chủ cục bộ. Máy chủ có thể đã tắt do hết thời gian chờ hoặc bị dừng trong terminal.",
      "Thử kết nối lại",
      () => {
        hideAlertBanner();
        loadMemoryData({ preserveSelection: true });
      }
    );
  }

  class ApiError extends Error {
    constructor(message, status, code) {
      super(message);
      this.status = status;
      this.code = code;
    }
  }

  async function apiFetch(path, options) {
    const opts = options || {};
    const method = opts.method || "GET";
    const headers = {};
    if (opts.auth !== false && state.token) {
      headers["X-Memory-Token"] = state.token;
    }
    let body;
    if (opts.body !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(opts.body);
    }

    let response;
    try {
      response = await window.fetch(path, {
        method,
        headers,
        body,
        credentials: "same-origin",
        cache: "no-store"
      });
    } catch (_networkErr) {
      showDisconnectedBanner();
      throw new ApiError("Không kết nối được tới máy chủ cục bộ.", 0, "NETWORK");
    }

    let payload = null;
    try {
      payload = await response.json();
    } catch (_parseErr) {
      payload = null;
    }

    if (!response.ok) {
      const msg =
        payload && typeof payload.error === "string" && payload.error.trim()
          ? payload.error.trim().replace(/\b\d{4}-\d{2}-\d{2}\b/g, formatDate)
          : "Yêu cầu thất bại (mã " + response.status + ").";

      if (opts.auth !== false && (response.status === 401 || response.status === 403)) {
        showSessionExpiredState(msg);
        throw new ApiError(msg, response.status, "SESSION_EXPIRED");
      }
      if (response.status === 409) {
        throw new ApiError(msg, 409, "CONFLICT");
      }
      throw new ApiError(msg, response.status, "HTTP_ERROR");
    }

    hideAlertBanner();
    return payload;
  }

  function extractOneTimeKeyFromHash() {
    const rawHash = window.location.hash || "";
    if (!rawHash || rawHash.length <= 1) return null;
    const params = new URLSearchParams(rawHash.slice(1));
    const key = params.get("k");
    if (key) {
      try {
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
      } catch (_err) {
        window.location.hash = "";
      }
    }
    return key;
  }

  async function bootstrapSession() {
    const key = extractOneTimeKeyFromHash();
    let storedToken = null;
    try {
      storedToken = window.sessionStorage.getItem(SESSION_TOKEN_KEY);
    } catch (_err) {
      storedToken = null;
    }

    if (key) {
      try {
        const res = await apiFetch("/api/session", {
          method: "POST",
          auth: false,
          body: { key }
        });
        if (!res || !res.token) {
          throw new ApiError("Máy chủ không trả về mã phiên hợp lệ.", 500, "INVALID_SESSION");
        }
        state.token = res.token;
        state.project = res.project || "";
        state.path = res.path || "";
        try {
          window.sessionStorage.setItem(SESSION_TOKEN_KEY, res.token);
        } catch (_err) {
          // keep token in memory if sessionStorage is restricted
        }
        updateProjectHeader();
        return true;
      } catch (err) {
        if (storedToken) {
          state.token = storedToken;
          return true;
        }
        if (err && err.code === "NETWORK") {
          showBlockingState({
            title: "Không kết nối được máy chủ cục bộ",
            desc: "Kiểm tra xem lệnh mở giao diện vẫn đang chạy trong terminal rồi thử lại.",
            actionLabel: "Thử lại",
            onAction: () => {
              hideBlockingState();
              init();
            }
          });
        } else {
          showSessionExpiredState(err ? err.message : "");
        }
        return false;
      }
    }

    if (storedToken) {
      state.token = storedToken;
      return true;
    }

    showSessionExpiredState(
      "Thiếu mã mở phiên. Hãy mở lại dự án từ Bảng điều khiển BA, hoặc dùng đúng đường dẫn mà lệnh local_memory.py in ra."
    );
    return false;
  }

  // ---------------------------------------------------------------------------
  // 5. Data Loading & Indexing
  // ---------------------------------------------------------------------------
  function normalizeFact(raw) {
    const f = raw && typeof raw === "object" ? raw : {};
    const entities = Array.isArray(f.entities)
      ? f.entities.map((s) => String(s || "").trim()).filter(Boolean)
      : [];
    const tags = Array.isArray(f.tags)
      ? f.tags.map((s) => String(s || "").trim()).filter(Boolean)
      : [];
    const relations = Array.isArray(f.relations)
      ? f.relations
          .filter((r) => Array.isArray(r) && r.length >= 3)
          .map((r) => [String(r[0] || "").trim(), String(r[1] || "").trim(), String(r[2] || "").trim()])
          .filter((r) => r[0] && r[1] && r[2])
      : [];
    const supersedes = Array.isArray(f.supersedes)
      ? f.supersedes.map((s) => String(s || "").trim()).filter(Boolean)
      : [];
    const supersededBy = Array.isArray(f.superseded_by)
      ? f.superseded_by.map((s) => String(s || "").trim()).filter(Boolean)
      : [];

    return {
      id: String(f.id || ""),
      text: String(f.text || ""),
      source: String(f.source || ""),
      author: String(f.author || ""),
      status: String(f.status || "active"),
      valid_from: String(f.valid_from || ""),
      effective_to: f.effective_to ? String(f.effective_to) : "",
      created: String(f.created || ""),
      tags,
      entities,
      relations,
      supersedes,
      superseded_by: supersededBy
    };
  }

  function isFactUnlinked(fact) {
    return (
      fact.entities.length === 0 &&
      fact.relations.length === 0 &&
      fact.supersedes.length === 0 &&
      fact.superseded_by.length === 0
    );
  }

  function rebuildIndexes() {
    state.factById = new Map();
    state.entityIndex = new Map();
    state.conflictIds = new Set();
    state.conflictPeers = new Map();

    for (const fact of state.facts) {
      state.factById.set(fact.id, fact);
    }

    const conflicts = state.overview && Array.isArray(state.overview.conflicts) ? state.overview.conflicts : [];
    for (const pair of conflicts) {
      if (!Array.isArray(pair) || pair.length < 2) continue;
      const a = String(pair[0]);
      const b = String(pair[1]);
      state.conflictIds.add(a);
      state.conflictIds.add(b);
      if (!state.conflictPeers.has(a)) state.conflictPeers.set(a, new Set());
      if (!state.conflictPeers.has(b)) state.conflictPeers.set(b, new Set());
      state.conflictPeers.get(a).add(b);
      state.conflictPeers.get(b).add(a);
    }

    function ensureEntity(name) {
      let entry = state.entityIndex.get(name);
      if (!entry) {
        entry = { name, facts: new Set(), relations: [] };
        state.entityIndex.set(name, entry);
      }
      return entry;
    }

    for (const fact of state.facts) {
      for (const ent of fact.entities) {
        ensureEntity(ent).facts.add(fact.id);
      }
      for (const rel of fact.relations) {
        const [a, verb, b] = rel;
        const entryA = ensureEntity(a);
        const entryB = ensureEntity(b);
        entryA.facts.add(fact.id);
        entryB.facts.add(fact.id);
        entryA.relations.push({ source: a, label: verb, target: b, factId: fact.id });
        if (a !== b) {
          entryB.relations.push({ source: a, label: verb, target: b, factId: fact.id });
        }
      }
    }
  }

  function updateProjectHeader() {
    const project = state.project || (state.overview && state.overview.project) || "Bộ nhớ dự án";
    const path = state.path || (state.overview && state.overview.path) || "";
    dom.projectName.textContent = project;
    dom.projectPath.textContent = path;
    dom.projectPath.title = path;
    document.title = project + " — Bộ nhớ dự án";
  }

  function updateOverviewChrome() {
    updateProjectHeader();
    const counts = (state.overview && state.overview.counts) || {};
    const totalCount = state.facts.length;
    const bytes = state.overview ? state.overview.bytes : 0;

    dom.storeSize.textContent = formatBytes(bytes);

    const conflictPairs =
      state.overview && Array.isArray(state.overview.conflicts) ? state.overview.conflicts : [];
    if (conflictPairs.length > 0) {
      dom.conflictsCount.textContent = formatNumber(conflictPairs.length);
      dom.btnConflicts.hidden = false;
    } else {
      dom.btnConflicts.hidden = true;
    }

    // Unlinked facts notice banner
    const unlinked = Number(counts.unlinked || 0);
    const hasRelations = Number(counts.relations || 0) > 0;
    const hasEntities = Number(counts.entities || 0) > 0;
    if (!state.unlinkedDismissed && totalCount > 0 && unlinked > 0) {
      if (!hasRelations && !hasEntities && unlinked === totalCount) {
        dom.unlinkedText.textContent =
          "Kho hiện có " +
          formatNumber(unlinked) +
          " fact chưa có thực thể hay quan hệ nào, nên trên đồ thị các fact hiển thị dạng chấm rời. Bạn vẫn tìm kiếm ở ô phía trên được; để nối đồ thị, bấm vào một fact rồi chọn Sửa để bổ sung thực thể và quan hệ.";
      } else {
        dom.unlinkedText.textContent =
          "Có " +
          formatNumber(unlinked) +
          " / " +
          formatNumber(totalCount) +
          " fact chưa có thực thể, quan hệ hay liên kết thay thế (hiển thị dạng chấm rời). Bấm vào fact rồi chọn Sửa để bổ sung.";
      }
      dom.unlinkedBanner.hidden = false;
    } else {
      dom.unlinkedBanner.hidden = true;
    }
  }

  async function loadMemoryData(opts) {
    const options = opts || {};
    dom.graphLoadingText.textContent = "Đang tải bộ nhớ dự án...";
    dom.graphLoading.hidden = false;

    try {
      const [overview, factsRes] = await Promise.all([
        apiFetch("/api/overview"),
        apiFetch("/api/facts")
      ]);

      state.overview = overview || {};
      state.project = (overview && overview.project) || state.project;
      state.path = (overview && overview.path) || state.path;
      state.rev = (factsRes && factsRes.rev) || (overview && overview.rev) || "";
      state.facts = Array.isArray(factsRes && factsRes.facts)
        ? factsRes.facts.map(normalizeFact)
        : [];

      rebuildIndexes();
      updateOverviewChrome();

      if (state.searchQuery) {
        await runSearch(state.searchQuery, { silent: true });
      }

      if (options.selectFactId && state.factById.has(options.selectFactId)) {
        state.selectedNodeId = factNodeId(options.selectFactId);
        state.selectedNodeType = "fact";
      } else if (options.preserveSelection && state.selectedNodeId) {
        if (
          state.selectedNodeType === "fact" &&
          !state.factById.has(state.selectedNodeId.slice(5))
        ) {
          clearSelection(true);
        } else if (
          state.selectedNodeType === "entity" &&
          !state.entityIndex.has(state.selectedNodeId.slice(4))
        ) {
          clearSelection(true);
        }
      } else if (!options.preserveSelection) {
        clearSelection(true);
      }

      rebuildGraphAndRender({ resetFit: !options.preserveSelection });
      renderListView();
      if (state.selectedNodeId) {
        renderDetailPanel();
      }
    } catch (err) {
      if (err && err.code !== "SESSION_EXPIRED" && err.code !== "NETWORK") {
        showAlertBanner(err.message || "Không tải được dữ liệu bộ nhớ.", "Thử lại", () => {
          hideAlertBanner();
          loadMemoryData({ preserveSelection: true });
        });
      }
    } finally {
      dom.graphLoading.hidden = true;
    }
  }

  // ---------------------------------------------------------------------------
  // 6. Graph Data Builder & Neighbor Highlighting
  // ---------------------------------------------------------------------------
  function buildGraphData() {
    const visibleFacts = state.facts.filter((f) => {
      if (!state.showOldFacts && isOldStatus(f.status)) return false;
      return true;
    });

    const visibleFactIds = new Set(visibleFacts.map((f) => f.id));
    const entityDegrees = new Map();
    const entityMeta = new Map(); // name -> { factCount, relCount }

    function touchEntity(name, isRel) {
      entityDegrees.set(name, (entityDegrees.get(name) || 0) + 1);
      let m = entityMeta.get(name);
      if (!m) {
        m = { factCount: 0, relCount: 0 };
        entityMeta.set(name, m);
      }
      if (isRel) m.relCount += 1;
      else m.factCount += 1;
    }

    const rawMentionPairs = new Set(); // "factId\0entityName"
    const rawRelationMap = new Map(); // "a\0verb\0b" -> { sourceName, targetName, label, factIds: Set }
    const rawSupersedesSet = new Set(); // "newId\0oldId"

    for (const fact of visibleFacts) {
      const mentioned = new Set(fact.entities);
      for (const rel of fact.relations) {
        const [a, verb, b] = rel;
        mentioned.add(a);
        mentioned.add(b);
        const relKey = a + "\0" + verb + "\0" + b;
        let entry = rawRelationMap.get(relKey);
        if (!entry) {
          entry = { sourceName: a, targetName: b, label: verb, factIds: new Set() };
          rawRelationMap.set(relKey, entry);
        }
        entry.factIds.add(fact.id);
      }
      for (const entName of mentioned) {
        const pairKey = fact.id + "\0" + entName;
        if (!rawMentionPairs.has(pairKey)) {
          rawMentionPairs.add(pairKey);
          touchEntity(entName, false);
        }
      }
      for (const oldId of fact.supersedes) {
        if (visibleFactIds.has(oldId)) {
          rawSupersedesSet.add(fact.id + "\0" + oldId);
        }
      }
    }

    // Count unique entity-entity relations into entity degree
    for (const rel of rawRelationMap.values()) {
      touchEntity(rel.sourceName, true);
      if (rel.targetName !== rel.sourceName) {
        touchEntity(rel.targetName, true);
      }
    }

    // Filter entities by hideSingleEntities
    const keptEntities = new Set();
    for (const [name, deg] of entityDegrees.entries()) {
      if (state.hideSingleEntities && deg <= 1) continue;
      keptEntities.add(name);
    }

    const nodes = [];
    const nodeById = new Map();
    const links = [];

    for (const fact of visibleFacts) {
      const id = factNodeId(fact.id);
      const node = {
        id,
        type: "fact",
        factId: fact.id,
        status: fact.status,
        label: truncate(fact.text, 34),
        fullText: fact.text,
        source: fact.source,
        validFrom: fact.valid_from,
        isConflict: state.conflictIds.has(fact.id),
        degree: 0,
        radius: isOldStatus(fact.status) ? 4.4 : 5.4
      };
      nodes.push(node);
      nodeById.set(id, node);
    }

    for (const name of keptEntities) {
      const id = entityNodeId(name);
      const deg = entityDegrees.get(name) || 1;
      const meta = entityMeta.get(name) || { factCount: 0, relCount: 0 };
      const radius = Math.min(18, 6.2 + Math.sqrt(deg) * 2.4);
      const node = {
        id,
        type: "entity",
        entityName: name,
        label: truncate(name, 28),
        degree: deg,
        factCount: meta.factCount,
        relCount: meta.relCount,
        radius
      };
      nodes.push(node);
      nodeById.set(id, node);
    }

    // Build mention links (fact -> entity)
    for (const pairKey of rawMentionPairs) {
      const sep = pairKey.indexOf("\0");
      const fid = pairKey.slice(0, sep);
      const entName = pairKey.slice(sep + 1);
      if (!keptEntities.has(entName)) continue;
      const sId = factNodeId(fid);
      const tId = entityNodeId(entName);
      links.push({
        id: "m:" + sId + ">" + tId,
        source: sId,
        target: tId,
        kind: "mention",
        curvature: 0
      });
      const fn = nodeById.get(sId);
      if (fn) fn.degree += 1;
    }

    // Build entity-entity relation links, curving parallel edges cleanly
    const pairBuckets = new Map();
    for (const rel of rawRelationMap.values()) {
      if (!keptEntities.has(rel.sourceName) || !keptEntities.has(rel.targetName)) continue;
      const sId = entityNodeId(rel.sourceName);
      const tId = entityNodeId(rel.targetName);
      const unordered = sId < tId ? sId + "\0" + tId : tId + "\0" + sId;
      let bucket = pairBuckets.get(unordered);
      if (!bucket) {
        bucket = [];
        pairBuckets.set(unordered, bucket);
      }
      const linkObj = {
        id: "r:" + sId + "|" + rel.label + "|" + tId,
        source: sId,
        target: tId,
        kind: "relation",
        label: rel.label,
        sourceName: rel.sourceName,
        targetName: rel.targetName,
        factIds: Array.from(rel.factIds),
        curvature: 0
      };
      bucket.push(linkObj);
      links.push(linkObj);
    }

    for (const bucket of pairBuckets.values()) {
      if (bucket.length === 1) {
        if (bucket[0].source === bucket[0].target) bucket[0].curvature = 0.55;
        continue;
      }
      const step = 0.2;
      const mid = (bucket.length - 1) / 2;
      bucket.forEach((lk, idx) => {
        lk.curvature = (idx - mid) * step;
      });
    }

    // Build supersedes links (new fact -> old fact)
    for (const key of rawSupersedesSet) {
      const sep = key.indexOf("\0");
      const newId = key.slice(0, sep);
      const oldId = key.slice(sep + 1);
      const sId = factNodeId(newId);
      const tId = factNodeId(oldId);
      links.push({
        id: "s:" + sId + ">" + tId,
        source: sId,
        target: tId,
        kind: "supersedes",
        label: "thay thế",
        curvature: 0.14
      });
      const fn1 = nodeById.get(sId);
      const fn2 = nodeById.get(tId);
      if (fn1) fn1.degree += 1;
      if (fn2) fn2.degree += 1;
    }

    state.graphData = { nodes, links };
    state.graphNodeById = nodeById;
    recomputeHighlightSets();
  }

  function recomputeHighlightSets() {
    state.highlightNodes = new Set();
    state.highlightLinks = new Set();

    if (state.selectedNodeId && state.graphNodeById.has(state.selectedNodeId)) {
      state.highlightNodes.add(state.selectedNodeId);
      for (const link of state.graphData.links) {
        const s = linkEndpointId(link.source);
        const t = linkEndpointId(link.target);
        if (s === state.selectedNodeId || t === state.selectedNodeId) {
          state.highlightLinks.add(link.id);
          state.highlightNodes.add(s);
          state.highlightNodes.add(t);
        }
      }
    }
  }

  function isDimmedNode(node) {
    if (state.selectedNodeId && state.graphNodeById.has(state.selectedNodeId)) {
      return !state.highlightNodes.has(node.id);
    }
    if (state.searchQuery && state.searchHits.size > 0) {
      if (node.type === "fact") return !state.searchHits.has(node.factId);
      // Keep entities connected to a search hit undimmed
      return !isEntityConnectedToSearchHit(node.entityName);
    }
    return false;
  }

  function isEntityConnectedToSearchHit(entityName) {
    const entry = state.entityIndex.get(entityName);
    if (!entry) return false;
    for (const fid of entry.facts) {
      if (state.searchHits.has(fid)) return true;
    }
    return false;
  }

  function isDimmedLink(link) {
    if (state.selectedNodeId && state.graphNodeById.has(state.selectedNodeId)) {
      return !state.highlightLinks.has(link.id);
    }
    if (state.searchQuery && state.searchHits.size > 0) {
      const s = linkEndpointId(link.source);
      const t = linkEndpointId(link.target);
      const sn = state.graphNodeById.get(s);
      const tn = state.graphNodeById.get(t);
      return !sn || !tn || (isDimmedNode(sn) && isDimmedNode(tn));
    }
    return false;
  }

  // Strictly escaped HTML tooltips for force-graph & 3d-force-graph
  function formatNodeTooltipHtml(node) {
    if (!node) return "";
    if (node.type === "entity") {
      return (
        '<div class="tt-title">' +
        escapeHtml(node.entityName) +
        "</div>" +
        '<div class="tt-meta">Thực thể · ' +
        escapeHtml(formatNumber(node.degree)) +
        " liên kết (" +
        escapeHtml(formatNumber(node.factCount)) +
        " fact)</div>"
      );
    }
    const st = statusInfo(node.status);
    const conflictTag = node.isConflict ? " · XUNG ĐỘT" : "";
    const src = node.source ? " · Nguồn: " + escapeHtml(truncate(node.source, 42)) : "";
    return (
      '<div class="tt-title">' +
      escapeHtml(truncate(node.fullText, 140)) +
      "</div>" +
      '<div class="tt-meta">' +
      escapeHtml(st.label + conflictTag) +
      (node.validFrom ? " · " + escapeHtml(formatDate(node.validFrom)) : "") +
      src +
      "</div>"
    );
  }

  function formatLinkTooltipHtml(link) {
    if (!link) return "";
    if (link.kind === "relation") {
      const count = Array.isArray(link.factIds) ? link.factIds.length : 1;
      return (
        '<div class="tt-title">' +
        escapeHtml(link.sourceName) +
        " → " +
        escapeHtml(link.label) +
        " → " +
        escapeHtml(link.targetName) +
        "</div>" +
        '<div class="tt-meta">Quan hệ thực thể (' +
        escapeHtml(formatNumber(count)) +
        " fact nguồn)</div>"
      );
    }
    if (link.kind === "supersedes") {
      return (
        '<div class="tt-title">Thay thế (mới → cũ)</div>' +
        '<div class="tt-meta">Fact mới thay thế cho fact trước đó</div>'
      );
    }
    return '<div class="tt-meta">Fact nhắc tới thực thể</div>';
  }

  // ---------------------------------------------------------------------------
  // 7. Graph Lifecycle, 2D Engine & 3D Lazy WebGL Engine
  // ---------------------------------------------------------------------------
  function detectWebGL() {
    try {
      const canvas = document.createElement("canvas");
      const gl =
        canvas.getContext("webgl2") ||
        canvas.getContext("webgl");
      if (!gl) return false;
      const loseCtx = gl.getExtension("WEBGL_lose_context");
      if (loseCtx) loseCtx.loseContext();
      return true;
    } catch (_err) {
      return false;
    }
  }

  function load3DLibrary() {
    if (typeof window.ForceGraph3D === "function") {
      return Promise.resolve(window.ForceGraph3D);
    }
    if (state.script3DPromise) return state.script3DPromise;

    state.script3DPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = SCRIPT_3D_URL;
      script.async = true;
      script.addEventListener("load", () => {
        if (typeof window.ForceGraph3D === "function") {
          resolve(window.ForceGraph3D);
        } else {
          state.script3DPromise = null;
          reject(new Error("Không khởi tạo được thư viện 3D."));
        }
      });
      script.addEventListener("error", () => {
        state.script3DPromise = null;
        reject(new Error("Không tải được tệp thư viện đồ thị 3D."));
      });
      document.head.appendChild(script);
    });
    return state.script3DPromise;
  }

  function stop3DLabelSync() {
    window.clearTimeout(state.label3DFinalTimer);
    state.label3DFinalTimer = 0;
    if (state.label3DRafId) {
      window.cancelAnimationFrame(state.label3DRafId);
      state.label3DRafId = 0;
    }
    state.label3DEngineActive = false;
    if (typeof state.label3DControlsCleanup === "function") {
      state.label3DControlsCleanup();
      state.label3DControlsCleanup = null;
    }
    dom.graph3DLabels.replaceChildren();
    state.label3DPool = [];
    state.label3DLayout = [];
    state.label3DLayoutAt = 0;
    state.label3DLayoutKey = "";
  }

  function destroyGraph() {
    state.graphMountSeq += 1;
    state.userMovedGraph = false;
    stop3DLabelSync();
    window.cancelAnimationFrame(state.particle3DRafId);
    state.particle3DRafId = 0;
    dispose3DMentions();
    if (state.graphResizeObserver) {
      state.graphResizeObserver.disconnect();
      state.graphResizeObserver = null;
    }
    if (state.graphInstance) {
      try {
        state.graphInstance._destructor();
      } catch (_err) {
        // ignore destructor cleanup issues
      }
      state.graphInstance = null;
      state.graphInstanceMode = null;
    }
    syncAutoRotate3D();
    dom.graphMount.replaceChildren();
  }

  function updateGraphEmptyAndCounts() {
    const nodeCount = state.graphData.nodes.length;
    // Chú thích kiêm số đếm của đúng những gì đang vẽ (sau bộ lọc).
    const tally = { active: 0, old: 0, entity: 0, relation: 0, supersedes: 0, mention: 0 };
    for (const n of state.graphData.nodes) {
      tally[n.type === "entity" ? "entity" : isOldStatus(n.status) ? "old" : "active"] += 1;
    }
    for (const l of state.graphData.links) tally[l.kind] += 1;
    for (const key of Object.keys(tally)) dom.legendCounts[key].textContent = formatNumber(tally[key]);

    if (state.facts.length === 0) {
      dom.graphEmptyTitle.textContent = "Dự án chưa có fact nào";
      dom.graphEmptyDesc.textContent =
        "Hãy dùng công cụ dòng lệnh local_memory.py add hoặc nhờ agent lưu các quyết định, quy tắc nghiệp vụ của dự án vào bộ nhớ.";
      dom.graphEmptyAction.hidden = true;
      dom.graphEmpty.hidden = false;
      return true;
    }

    if (nodeCount === 0) {
      dom.graphEmptyTitle.textContent = "Không có fact đang hiệu lực để hiển thị";
      dom.graphEmptyDesc.textContent =
        "Tất cả fact trong kho hiện đều đã bị thay hoặc hết hiệu lực. Bật tùy chọn \"Hiện fact cũ\" để xem toàn bộ lịch sử trên đồ thị.";
      dom.graphEmptyAction.textContent = "Bật Hiện fact cũ";
      dom.graphEmptyAction.hidden = false;
      dom.graphEmpty.hidden = false;
      return true;
    }

    dom.graphEmpty.hidden = true;
    return false;
  }

  // --- 2D: thực thể là thẻ có chữ, fact là chấm, quan hệ là đường cong nét đứt ---
  const CARD_LINE = 1.28;
  let measureCtx = null;

  function cardFont(size) {
    return "600 " + size + "px " + getComputedStyle(document.body).fontFamily;
  }

  function wrapCardText(ctx, text, maxWidth) {
    const fits = (s) => ctx.measureText(s).width <= maxWidth;
    const clip = (s) => {
      if (fits(s)) return s;
      let cut = s;
      while (cut.length > 1 && !fits(cut + "…")) cut = cut.slice(0, -1);
      return cut.trimEnd() + "…";
    };
    const words = String(text).replace(/\s+/g, " ").trim().split(" ");
    let first = words.shift();
    while (words.length && fits(first + " " + words[0])) first += " " + words.shift();
    return words.length ? [clip(first), clip(words.join(" "))] : [clip(first)];
  }

  // Đo thẻ một lần mỗi khi dữ liệu đổi; thực thể nhiều liên kết có thẻ và chữ to hơn để đọc được từ xa.
  function measure2DNodes(nodes) {
    if (!measureCtx) measureCtx = document.createElement("canvas").getContext("2d");
    for (const node of nodes) {
      if (node.type !== "entity") {
        node.w = node.h = node.radius * 2;
        continue;
      }
      const size = 11 + Math.min(17, 2.9 * (Math.sqrt(node.degree || 1) - 1));
      measureCtx.font = cardFont(size);
      node.fontSize = size;
      node.lines = wrapCardText(measureCtx, node.entityName, size * 12);
      node.w = Math.max(...node.lines.map((l) => measureCtx.measureText(l).width)) + size * 1.7;
      node.h = node.lines.length * size * CARD_LINE + size * 1.05;
    }
  }

  // Đẩy các thẻ chồng nhau ra theo cạnh chồng ít hơn; lúc mô phỏng nguội thì gỡ hẳn.
  function cardCollisionForce() {
    let nodes = [];
    const pass = (strength) => {
      const order = nodes.slice().sort((a, b) => a.x - b.x);
      const widest = order.reduce((m, n) => Math.max(m, n.w), 0);
      let overlapping = false;
      for (let i = 0; i < order.length; i += 1) {
        const a = order[i];
        for (let j = i + 1; j < order.length; j += 1) {
          const b = order[j];
          if (b.x - a.x > (a.w + widest) / 2 + 40) break;
          const gap = a.type === "entity" && b.type === "entity" ? 24 : 11;
          const ox = (a.w + b.w) / 2 + gap - Math.abs(b.x - a.x);
          const oy = (a.h + b.h) / 2 + gap - Math.abs(b.y - a.y);
          if (ox <= 0.01 || oy <= 0.01) continue;
          // Chỉ tính là còn chồng khi hai thẻ chạm nhau thật, thiếu khoảng hở thì chấp nhận được.
          if (ox > gap && oy > gap) overlapping = true;
          const axis = ox < oy ? "x" : "y";
          const sign = b[axis] >= a[axis] ? 1 : -1;
          const push = Math.min(ox, oy) * strength * sign;
          const share = (b.w * b.h) / (a.w * a.h + b.w * b.h); // thẻ nhỏ nhường thẻ to
          a[axis] -= push * share;
          b[axis] += push * (1 - share);
        }
      }
      return overlapping;
    };
    // Khối thẻ quá đặc thì không còn chỗ để gỡ: giãn đều một lần theo tổng diện tích thẻ.
    let spread = false;
    const scaleAll = (scale) => {
      for (const n of nodes) {
        n.x *= scale;
        n.y *= scale;
      }
    };
    const spreadOut = () => {
      const span = (axis) => {
        const [lo, hi] = nodes.reduce((m, n) => [Math.min(m[0], n[axis]), Math.max(m[1], n[axis])], [Infinity, -Infinity]);
        return hi - lo;
      };
      const need = nodes.reduce((sum, n) => sum + (n.w + 24) * (n.h + 24), 0) / 0.5;
      const have = (Math.PI / 4) * span("x") * span("y");
      const scale = have > 0 ? Math.min(3, Math.sqrt(need / have)) : 1;
      if (scale > 1) scaleAll(scale);
    };
    const force = (alpha) => {
      if (alpha > 0.06) pass(0.45);
      else for (let i = 0; i < 3 && pass(0.9); i += 1);
    };
    // Kho lớn chưa kịp gỡ hết trong lúc mô phỏng; có hạn giờ để không treo trang.
    force.settle = (limitMs) => {
      const until = performance.now() + limitMs;
      if (!spread) spreadOut();
      spread = true;
      // Cụm nào vẫn kẹt sau 40 lượt thì nới cả khối thêm một chút rồi gỡ tiếp.
      for (let i = 1; pass(0.9) && performance.now() < until; i += 1) {
        if (i % 40 === 0) scaleAll(1.12);
      }
    };
    force.initialize = (list) => {
      nodes = list;
      spread = false;
    };
    return force;
  }

  function draw2DGrid(ctx, k) {
    const graph = state.graphInstance;
    if (!graph || state.graphInstanceMode !== "2d") return;
    let step = 24;
    while (step * k < 17) step *= 2;
    const tl = graph.screen2GraphCoords(0, 0);
    const br = graph.screen2GraphCoords(dom.graphStage.clientWidth, dom.graphStage.clientHeight);
    const dot = 1.3 / k;
    ctx.fillStyle = PALETTE.gridDot;
    for (let x = Math.floor(tl.x / step) * step; x < br.x; x += step) {
      for (let y = Math.floor(tl.y / step) * step; y < br.y; y += step) ctx.fillRect(x, y, dot, dot);
    }
  }

  function draw2DNode(node, ctx, k) {
    if (!Number.isFinite(node.x) || !Number.isFinite(node.y)) return;
    const pal = PALETTE;
    const selected = node.id === state.selectedNodeId;
    const px = 1 / k;
    ctx.save();
    if (isDimmedNode(node)) ctx.globalAlpha = 0.2;

    if (node.type === "entity") {
      const size = node.fontSize;
      ctx.beginPath();
      ctx.roundRect(node.x - node.w / 2, node.y - node.h / 2, node.w, node.h, size * 0.5);
      ctx.fillStyle = selected ? pal.entity : pal.cardBg;
      ctx.fill();
      ctx.lineWidth = Math.max(size * 0.115, 0.9 * px);
      ctx.strokeStyle = pal.entity;
      ctx.stroke();
      if (size * k >= 3) {
        ctx.font = cardFont(size);
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillStyle = selected ? "#ffffff" : pal.ink;
        const top = node.y - ((node.lines.length - 1) * size * CARD_LINE) / 2;
        node.lines.forEach((line, i) => ctx.fillText(line, node.x, top + i * size * CARD_LINE + size * 0.05));
      }
      ctx.restore();
      return;
    }

    const old = isOldStatus(node.status);
    const r = node.radius;
    ctx.beginPath();
    ctx.arc(node.x, node.y, r, 0, Math.PI * 2);
    ctx.fillStyle = old ? pal.oldFill : node.status === "future" ? pal.future : pal.fact;
    ctx.fill();
    ctx.lineWidth = 1.4;
    ctx.strokeStyle = old ? pal.oldStroke : "#ffffff";
    if (old) ctx.setLineDash([2.2, 1.6]);
    ctx.stroke();
    ctx.setLineDash([]);
    const ring = (offset, color, width) => {
      ctx.globalAlpha = 1;
      ctx.beginPath();
      ctx.arc(node.x, node.y, r + offset * Math.max(1, px), 0, Math.PI * 2);
      ctx.lineWidth = width * Math.max(1, px);
      ctx.strokeStyle = color;
      ctx.stroke();
    };
    if (node.isConflict) ring(2.6, pal.conflictRing, 1.6);
    if (state.searchHits.has(node.factId)) ring(3.4, pal.hitRing, 2.4);
    if (selected) ring(4, pal.selectedRing, 2.2);
    ctx.restore();
  }

  function draw2DPointerArea(node, color, ctx) {
    if (!Number.isFinite(node.x) || !Number.isFinite(node.y)) return;
    const w = Math.max(node.w || 0, 16);
    const h = Math.max(node.h || 0, 16);
    ctx.fillStyle = color;
    ctx.fillRect(node.x - w / 2, node.y - h / 2, w, h);
  }

  // Đường cong rời thẻ nguồn và tới thẻ đích ở cạnh gần nhau; quan hệ song song lệch nhau theo curvature.
  function relationCurve(link) {
    const s = link.source;
    const t = link.target;
    if (!s || !t || !Number.isFinite(s.x) || !Number.isFinite(t.x)) return null;
    if (s === t) {
      const x = s.x + s.w / 2;
      return [x, s.y - s.h / 4, x + 34, s.y - s.h, x + 34, s.y + s.h, x, s.y + s.h / 4];
    }
    const fan = (link.curvature || 0) * 90;
    const lane = (size) => Math.max(-size / 3, Math.min(size / 3, fan));
    const dx = t.x - s.x;
    const dy = t.y - s.y;
    if (Math.abs(dy) > (s.h + t.h) / 2 + 6) {
      const dir = Math.sign(dy);
      const y1 = s.y + (dir * s.h) / 2;
      const y2 = t.y - (dir * t.h) / 2;
      const bend = dir * Math.max(14, Math.abs(y2 - y1) * 0.5);
      const x1 = s.x + lane(s.w);
      const x2 = t.x + lane(t.w);
      return [x1, y1, x1 + fan, y1 + bend, x2 + fan, y2 - bend, x2, y2];
    }
    const dir = Math.sign(dx) || 1;
    const x1 = s.x + (dir * s.w) / 2;
    const x2 = t.x - (dir * t.w) / 2;
    const bend = dir * Math.max(14, Math.abs(x2 - x1) * 0.5);
    const y1 = s.y + lane(s.h);
    const y2 = t.y + lane(t.h);
    return [x1, y1, x1 + bend, y1 + fan, x2 - bend, y2 + fan, x2, y2];
  }

  function curvePoint(c, t) {
    const u = 1 - t;
    const at = (i) => u * u * u * c[i] + 3 * u * u * t * c[i + 2] + 3 * u * t * t * c[i + 4] + t * t * t * c[i + 6];
    return { x: at(0), y: at(1) };
  }

  function supersedesCurve(link) {
    const s = link.source;
    const t = link.target;
    if (!Number.isFinite(s.x) || !Number.isFinite(t.x)) return null;
    const mx = (s.x + t.x) / 2 - (t.y - s.y) * 0.15;
    const my = (s.y + t.y) / 2 + (t.x - s.x) * 0.15;
    const len = Math.hypot(t.x - mx, t.y - my) || 1;
    const stop = t.radius + 2;
    return [s.x, s.y, mx, my, mx, my, t.x - ((t.x - mx) / len) * stop, t.y - ((t.y - my) / len) * stop];
  }

  function trace2DLink(link, ctx) {
    ctx.beginPath();
    if (link.kind === "mention") {
      ctx.moveTo(link.source.x, link.source.y);
      ctx.lineTo(link.target.x, link.target.y);
      return null;
    }
    const c = link.kind === "relation" ? relationCurve(link) : supersedesCurve(link);
    if (!c) return null;
    ctx.moveTo(c[0], c[1]);
    ctx.bezierCurveTo(c[2], c[3], c[4], c[5], c[6], c[7]);
    return c;
  }

  function draw2DLink(link, ctx, k) {
    const color = linkColorAccessor(link);
    const width = Math.max(linkWidthAccessor(link), (state.graphData.links.length > 2000 ? 0.4 : 0.8) / k);
    ctx.save();
    const c = trace2DLink(link, ctx);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    if (link.kind === "relation") ctx.setLineDash([width * 3.4, width * 2.4]);
    ctx.stroke();
    if (c) {
      const angle = Math.atan2(c[7] - c[5], c[6] - c[4]);
      const size = 4 + width * 2;
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(c[6], c[7]);
      ctx.lineTo(c[6] - size * Math.cos(angle - 0.45), c[7] - size * Math.sin(angle - 0.45));
      ctx.lineTo(c[6] - size * Math.cos(angle + 0.45), c[7] - size * Math.sin(angle + 0.45));
      ctx.closePath();
      ctx.fillStyle = color;
      ctx.fill();
    }
    ctx.restore();
  }

  function draw2DLinkPointerArea(link, color, ctx, k) {
    trace2DLink(link, ctx);
    ctx.strokeStyle = color;
    ctx.lineWidth = 7 / Math.max(k, 0.4);
    ctx.stroke();
  }

  function boxesOverlap(a, b, pad) {
    return !(
      a.x2 + pad < b.x1 ||
      a.x1 - pad > b.x2 ||
      a.y2 + pad < b.y1 ||
      a.y1 - pad > b.y2
    );
  }

  function findFreeSpot(ringSpots, isFree) {
    for (let ring = 0; ring < 12; ring += 1) {
      const spot = ringSpots(ring).find(isFree);
      if (spot) return spot;
    }
    return null;
  }

  function getPrioritizedLabelCandidates(nodes, globalScale, is3D) {
    const hasEntities = nodes.some((n) => n.type === "entity");
    const candidates = [];

    for (const node of nodes) {
      if (!Number.isFinite(node.x) || !Number.isFinite(node.y)) continue;
      if (is3D && !Number.isFinite(node.z)) continue;

      let priority = -1;
      const isSelected = node.id === state.selectedNodeId;
      const isHit = node.type === "fact" && state.searchHits.has(node.factId);
      const isNeighbor = state.highlightNodes.has(node.id);

      if (isSelected) {
        priority = 10000;
      } else if (isHit) {
        priority = 8000 + (state.searchHits.get(node.factId).score || 0) * 100;
      } else if (isNeighbor) {
        priority = 6000 + (node.degree || 0) * 10;
      } else if (node.type === "entity") {
        // Large entity hubs always qualify; smaller entities join when zoomed in
        const deg = node.degree || 1;
        if (deg >= 3 || is3D || globalScale >= 0.75) {
          priority = 3000 + deg * 40;
        } else if (globalScale >= 0.5 && deg >= 2) {
          priority = 2200 + deg * 40;
        }
      } else if (!hasEntities) {
        // Repo with 0 entities: show labels for top facts when sparse or zoomed in
        if (nodes.length <= 40 || globalScale >= 1.1 || is3D) {
          priority = 1500 + (isOldStatus(node.status) ? 0 : 200);
        }
      } else if (!is3D && globalScale >= 1.45) {
        // Zoomed in: progressively reveal fact labels too
        priority = 1000 + (isOldStatus(node.status) ? 0 : 200) + (node.degree || 0) * 10;
      }

      if (priority >= 0) {
        candidates.push({ node, priority, isSelected, isHit });
      }
    }

    candidates.sort((a, b) => b.priority - a.priority);
    return candidates;
  }

  // Vẽ sau cùng: nhãn quan hệ trên đường cong và nội dung fact cạnh chấm, chỉ khi còn chỗ.
  function render2DLabelsPost(ctx, k) {
    const graph = state.graphInstance;
    if (!graph || state.graphInstanceMode !== "2d") return;
    const { nodes, links } = graph.graphData();
    if (!nodes.length) return;
    const pal = PALETTE;
    const px = 1 / k;
    const tl = graph.screen2GraphCoords(-40, -20);
    const br = graph.screen2GraphCoords(dom.graphStage.clientWidth + 40, dom.graphStage.clientHeight + 20);
    const inView = (p) => p.x > tl.x && p.x < br.x && p.y > tl.y && p.y < br.y;
    const taken = nodes
      .filter((n) => n.type === "entity" && Number.isFinite(n.x) && !isDimmedNode(n))
      .map((n) => ({ x1: n.x - n.w / 2, y1: n.y - n.h / 2, x2: n.x + n.w / 2, y2: n.y + n.h / 2 }))
      .filter((b) => b.x2 > tl.x && b.x1 < br.x && b.y2 > tl.y && b.y1 < br.y);
    const isFree = (box) => !taken.some((other) => boxesOverlap(box, other, 2 * px));
    const boxAt = (x, y, w, h) => ({ x1: x - w / 2, y1: y - h / 2, x2: x + w / 2, y2: y + h / 2 });
    let drawn = 0;

    const pill = (box, text, size, color, border) => {
      ctx.beginPath();
      ctx.roundRect(box.x1, box.y1, box.x2 - box.x1, box.y2 - box.y1, size * 0.4);
      ctx.fillStyle = pal.labelBg;
      ctx.fill();
      ctx.lineWidth = Math.max(0.6, 0.8 * px);
      ctx.strokeStyle = border;
      ctx.stroke();
      ctx.fillStyle = color;
      ctx.fillText(text, (box.x1 + box.x2) / 2, (box.y1 + box.y2) / 2 + size * 0.05);
      taken.push(box);
      drawn += 1;
    };

    ctx.save();
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";

    // Nhìn từ xa chữ trong thẻ quá nhỏ: ghi tên các thực thể lớn bằng cỡ chữ cố định trên màn hình.
    const hubs = nodes
      .filter((n) => n.type === "entity" && n.degree >= 6 && n.fontSize * k < 6.5 && Number.isFinite(n.x) && inView(n) && !isDimmedNode(n))
      .sort((a, b) => b.degree - a.degree)
      .slice(0, 45);
    if (hubs.length) {
      const size = 11.5 * px;
      const names = [];
      ctx.font = cardFont(size);
      for (const n of hubs) {
        const box = boxAt(n.x, n.y, ctx.measureText(n.label).width + size, size * 1.7);
        if (names.some((other) => boxesOverlap(box, other, 3 * px))) continue;
        names.push(box);
        pill(box, n.label, size, pal.ink, pal.entity);
      }
    }

    // Fact: nút đang chọn luôn có nhãn; kết quả tìm kiếm khi còn chỗ; còn lại chờ phóng to.
    const factSize = Math.max(9, 11.5 * px);
    ctx.font = "500 " + factSize + "px " + getComputedStyle(document.body).fontFamily;
    const facts = nodes.filter((n) => {
      if (n.type !== "fact" || !Number.isFinite(n.x) || !inView(n)) return false;
      if (n.id === state.selectedNodeId || state.searchHits.has(n.factId)) return true;
      return !isDimmedNode(n) && k >= (state.highlightNodes.has(n.id) ? 0.9 : 1.35);
    });
    const rank = (n) => (n.id === state.selectedNodeId ? 2 : state.searchHits.has(n.factId) ? 1 : 0);
    facts.sort((a, b) => rank(b) - rank(a));
    for (const n of facts) {
      if (drawn >= MAX_2D_LABELS) break;
      const must = n.id === state.selectedNodeId;
      const w = ctx.measureText(n.label).width + factSize;
      const h = factSize * 1.65;
      const off = n.radius + 5 * px + h / 2;
      const spots = [boxAt(n.x, n.y + off, w, h), boxAt(n.x, n.y - off, w, h)];
      const box = spots.find(isFree) || (must ? spots[0] : null);
      if (box) pill(box, n.label, factSize, pal.ink, must ? pal.ink : rank(n) ? pal.hitRing : pal.labelBorder);
    }

    const relSize = Math.max(7.5, 9.5 * px);
    ctx.font = "600 " + relSize + "px " + getComputedStyle(document.body).fontFamily;
    for (const link of links) {
      if (drawn >= MAX_2D_LABELS) break;
      if (link.kind !== "relation" || isDimmedLink(link)) continue;
      if (k < (state.highlightLinks.has(link.id) ? 0.4 : 0.8)) continue;
      const c = relationCurve(link);
      if (!c || !inView(curvePoint(c, 0.5))) continue;
      const text = truncate(link.label, 30).toUpperCase();
      const w = ctx.measureText(text).width + relSize * 0.9;
      const box = [0.5, 0.36, 0.64]
        .map((t) => curvePoint(c, t))
        .map((p) => boxAt(p.x, p.y, w, relSize * 1.6))
        .find(isFree);
      if (box) pill(box, text, relSize, pal.edgeRelationHi, pal.labelBorder);
    }
    ctx.restore();
  }

  function linkColorAccessor(link) {
    const pal = getPalette();
    if (isDimmedLink(link)) {
      if (link.kind === "supersedes") return pal.dimSupersedes;
      return link.kind === "relation" ? pal.dimRelation : pal.dimMention;
    }
    const hi = state.highlightLinks.has(link.id);
    if (link.kind === "supersedes") return hi ? pal.edgeSupersedesHi : pal.edgeSupersedes;
    if (link.kind === "relation") return hi ? pal.edgeRelationHi : pal.edgeRelation;
    return hi ? pal.edgeMentionHi : pal.edgeMention;
  }

  function linkWidthAccessor(link) {
    const hi = state.highlightLinks.has(link.id);
    if (!hi) return BASE_LINK_WIDTH[link.kind];
    return link.kind === "supersedes" ? 2.4 : link.kind === "relation" ? 2.2 : 1.4;
  }

  function mount2DGraph() {
    if (typeof window.ForceGraph !== "function") {
      showAlertBanner("Không nạp được thư viện đồ thị 2D (ForceGraph).", null, null);
      return;
    }
    const pal = getPalette();
    const nodeCount = state.graphData.nodes.length;

    const cards = cardCollisionForce();
    // Xếp xong trước khi vẽ: thẻ chữ mà trôi trong lúc đọc thì khó theo dõi.
    const graph = window.ForceGraph()(dom.graphMount)
      .width(dom.graphStage.clientWidth || 800)
      .height(dom.graphStage.clientHeight || 600)
      .backgroundColor(pal.canvasBg)
      .nodeId("id")
      .minZoom(0.05)
      .maxZoom(6)
      .nodeCanvasObject(draw2DNode)
      .nodePointerAreaPaint(draw2DPointerArea)
      .nodeLabel(formatNodeTooltipHtml)
      .linkCanvasObject(draw2DLink)
      .linkPointerAreaPaint(draw2DLinkPointerArea)
      .linkLabel(formatLinkTooltipHtml)
      .onRenderFramePre(draw2DGrid)
      .onRenderFramePost(render2DLabelsPost)
      .d3AlphaDecay(nodeCount > 800 ? 0.085 : 0.022)
      .d3VelocityDecay(0.42)
      .warmupTicks(nodeCount > 800 ? 62 : 260)
      .cooldownTicks(0)
      .onNodeClick(handleGraphNodeClick)
      .onLinkClick(handleGraphLinkClick)
      .onBackgroundClick(() => clearSelection(false))
      .onEngineStop(() => {
        cards.settle(900);
        autoFit(0);
      });

    graph.d3Force("charge").strength((n) => (n.type === "entity" ? -150 - (n.w || 0) * 2 : -70)).distanceMax(900).theta(nodeCount > 800 ? 1.4 : 0.9);
    graph.d3Force("link").distance((l) =>
      l.kind === "relation" ? 70 + ((l.source.w || 0) + (l.target.w || 0)) * 0.5 : 46 + (l.target.w || 0) * 0.5
    );
    graph.d3Force("gravity", gravityForce());
    graph.d3Force("cards", cards);

    const cloned = cloneGraphData(state.graphData);
    measure2DNodes(cloned.nodes);
    graph.graphData(cloned);
    state.graphInstance = graph;
    state.graphInstanceMode = "2d";
    attachGraphResizeObserver();
  }

  function ensure3DLabelPool() {
    const size = Math.max(MAX_3D_LABELS, state.highlightNodes.size);
    for (let i = state.label3DPool.length; i < size; i += 1) {
      const pill = el("div", "graph-3d-label");
      pill.hidden = true;
      dom.graph3DLabels.appendChild(pill);
      state.label3DPool.push(pill);
    }
  }

  function syncAutoRotate3D() {
    const active = state.autoRotate3D && state.graphInstanceMode === "3d";
    if (state.graphInstanceMode === "3d") {
      state.graphInstance.controls().autoRotate = active;
      if (active) schedule3DLabelSync();
    }
  }

  function dispose3DMentions() {
    const batch = state.mention3DBatch;
    if (!batch) return;
    batch.removeFromParent();
    batch.geometry.dispose();
    batch.material.dispose();
    state.mention3DBatch = null;
  }

  function mention3DVisibility(link) {
    return link.kind !== "mention" || !state.mention3DBatch;
  }

  function update3DMentionPositions() {
    const batch = state.mention3DBatch;
    if (!batch) return;
    const positions = batch.geometry.attributes.position;
    batch.__data.forEach((link, index) => {
      const source = link.source;
      const target = link.target;
      positions.setXYZ(index * 2, source.x || 0, source.y || 0, source.z || 0);
      positions.setXYZ(index * 2 + 1, target.x || 0, target.y || 0, target.z || 0);
    });
    positions.needsUpdate = true;
  }

  function update3DMentionColors() {
    const batch = state.mention3DBatch;
    if (!batch) return;
    const colors = batch.geometry.attributes.color;
    const color = batch.material.color.clone();
    batch.__data.forEach((link, index) => {
      const css = linkColorAccessor(link);
      const rgba = /^rgba\(([^)]+)\)$/.exec(css);
      const parts = rgba ? rgba[1].split(",").map(Number) : null;
      color.set(parts ? "rgb(" + parts.slice(0, 3).join(",") + ")" : css);
      const alpha = parts ? parts[3] : 1;
      colors.setXYZW(index * 2, color.r, color.g, color.b, alpha);
      colors.setXYZW(index * 2 + 1, color.r, color.g, color.b, alpha);
    });
    colors.needsUpdate = true;
  }

  function ensure3DMentionBatch(graph) {
    if (!state.light3D || state.mention3DBatch) return;
    const links = graph.graphData().links.filter((link) => link.kind === "mention");
    if (!links.length) return;
    let template;
    graph.scene().traverse((object) => {
      if (!template && object.isLine && object.material?.isLineBasicMaterial) template = object;
    });
    if (!template) return;
    // Chờ thư viện dựng đường mẫu để dùng đúng phiên bản Three.js nội bộ, không cần THREE toàn cục.
    const geometry = new template.geometry.constructor();
    const Attribute = template.geometry.attributes.position.constructor;
    geometry.setAttribute("position", new Attribute(new Float32Array(links.length * 6), 3));
    geometry.setAttribute("color", new Attribute(new Float32Array(links.length * 8), 4));
    const material = new template.material.constructor({
      color: 0xffffff, vertexColors: true, transparent: true, opacity: 0.65, depthWrite: false
    });
    const batch = new template.constructor(geometry, material);
    batch.isLineSegments = true;
    batch.frustumCulled = false;
    batch.renderOrder = 10;
    // Không nhận chuột: cả nhóm là một đối tượng, dò trúng sẽ hiện sai chú thích và che nút phía sau.
    batch.raycast = () => {};
    batch.__data = links;
    state.mention3DBatch = batch;
    update3DMentionPositions();
    update3DMentionColors();
    graph.scene().add(batch);
    // Sau khi lấy đường mẫu, bỏ toàn bộ đường mention rời; chỉ còn một lệnh vẽ cho cả nhóm.
    graph.linkVisibility((link) => mention3DVisibility(link));
  }

  function start3DParticles(graph) {
    let selected;
    let links = null;
    let data;
    let cursor = 0;
    let remainder = 0;
    const tick = () => {
      if (state.graphInstance !== graph || state.graphInstanceMode !== "3d") return;
      ensure3DMentionBatch(graph);
      if (!document.hidden && !prefersReducedMotion()) {
        if (links === null || selected !== state.selectedNodeId || data !== graph.graphData()) {
          selected = state.selectedNodeId;
          data = graph.graphData();
          const id = (node) => typeof node === "object" ? node.id : node;
          links = data.links.filter((link) =>
            (link.kind === "relation" || link.kind === "supersedes") &&
            (!selected || id(link.source) === selected || id(link.target) === selected)
          );
          cursor = 0;
        }
        // Tốc độ 0,01 mỗi khung: hạt sống khoảng 100 khung, 1,5 hạt/khung ≈ 150 hạt.
        // Ít liên kết thì phát thưa, để hạt không dính thành một vệt.
        remainder += Math.min(1.5, links.length * 0.05);
        while (links.length && remainder >= 1) {
          graph.emitParticle(links[cursor++ % links.length]);
          remainder -= 1;
        }
        remainder %= 1;
      }
      state.particle3DRafId = window.requestAnimationFrame(tick);
    };
    state.particle3DRafId = window.requestAnimationFrame(tick);
  }

  function sync3DLabelsNow(forceLayout = false) {
    if (!state.graphInstance || state.graphInstanceMode !== "3d") return;
    ensure3DLabelPool();

    const width = dom.graphStage.clientWidth || 800;
    const height = dom.graphStage.clientHeight || 600;
    const nodes = state.graphInstance.graphData().nodes;

    const key = state.selectedNodeId + ":" + state.searchQuery + ":" + width + ":" + height;
    const now = performance.now();
    if (!forceLayout && now - state.label3DLayoutAt < 250 && state.label3DLayoutKey === key) {
      for (const { pill, node, dx, dy } of state.label3DLayout) {
        const at = state.graphInstance.graph2ScreenCoords(node.x, node.y, node.z);
        pill.style.transform = "translate3d(" + Math.round(at.x + dx) + "px, " +
          Math.round(at.y + dy - 10) + "px, 0) translate(-50%, -100%)";
      }
      return;
    }
    state.label3DLayoutAt = now;
    state.label3DLayoutKey = key;
    // Giữ thứ tự nhãn cũ khi cùng ưu tiên để nhãn không đổi chỗ giữa các lần bố trí.
    const previous = new Map(state.label3DLayout.map((item, index) => [item.node.id, index]));
    state.label3DLayout = [];

    // Bỏ nhãn của nút nằm sau camera.
    const camPos = state.graphInstance.cameraPosition();
    const tgt = state.graphInstance.controls().target;
    const camDir = { x: tgt.x - camPos.x, y: tgt.y - camPos.y, z: tgt.z - camPos.z };

    const candidates = getPrioritizedLabelCandidates(nodes, 1, true);
    candidates.sort((a, b) => b.priority - a.priority ||
      (previous.get(a.node.id) ?? Infinity) - (previous.get(b.node.id) ?? Infinity));
    const placed = [];
    let used = 0;

    for (const item of candidates) {
      if (used >= MAX_3D_LABELS && !state.highlightNodes.has(item.node.id)) break;
      const node = item.node;
      if (isDimmedNode(node) && !item.isSelected && !item.isHit) continue;
      if (!Number.isFinite(node.x) || !Number.isFinite(node.y) || !Number.isFinite(node.z)) {
        continue;
      }
      const dot =
        (node.x - camPos.x) * camDir.x +
        (node.y - camPos.y) * camDir.y +
        (node.z - camPos.z) * camDir.z;
      if (dot <= 0) continue;

      const coords = state.graphInstance.graph2ScreenCoords(node.x, node.y, node.z);
      if (!Number.isFinite(coords.x) || !Number.isFinite(coords.y)) continue;
      if (typeof coords.z === "number" && (coords.z < -1 || coords.z > 1)) continue;
      if (coords.x < 10 || coords.x > width - 10 || coords.y < 24 || coords.y > height - 10) {
        continue;
      }

      const text = node.label || "";
      if (!text) continue;
      const estW = Math.min(180, Math.max(46, text.length * 6.8 + 16));
      const estH = 22;
      const boxAt = (dx, dy) => ({
        x1: coords.x + dx - estW / 2,
        y1: coords.y + dy - estH - 8,
        x2: coords.x + dx + estW / 2,
        y2: coords.y + dy - 8,
        dx,
        dy
      });
      const isFree = (box) => !placed.some((other) => boxesOverlap(box, other, 5));
      let rect = boxAt(0, 0);
      if (!isFree(rect)) {
        if (!item.isSelected && !state.highlightNodes.has(node.id)) continue;
        const step = estH + 6;
        const spot = findFreeSpot((ring) => [
          boxAt(0, step + 8 + ring * step),
          boxAt(0, -step * (ring + 1)),
          boxAt(estW / 2 + 10, step / 2 + ring * step),
          boxAt(-estW / 2 - 10, step / 2 - ring * step)
        ], isFree);
        if (spot) rect = spot;
      }
      placed.push(rect);

      const pill = state.label3DPool[used];
      pill.textContent = text;
      pill.className =
        "graph-3d-label" +
        (item.isSelected ? " is-selected" : "") +
        (item.isHit ? " is-hit" : "") +
        (node.type === "entity" ? " is-entity" : "");
      pill.style.transform =
        "translate3d(" + Math.round(coords.x + rect.dx) + "px, " + Math.round(coords.y + rect.dy - 10) + "px, 0) translate(-50%, -100%)";
      pill.hidden = false;
      state.label3DLayout.push({ pill, node, dx: rect.dx, dy: rect.dy });
      used += 1;
    }

    for (let i = used; i < state.label3DPool.length; i += 1) {
      state.label3DPool[i].hidden = true;
    }
  }

  function schedule3DLabelSync() {
    // Đợi chuyển động cuối cùng kết thúc rồi bố trí đầy đủ, kể cả khi khung cuối dùng đường tắt.
    window.clearTimeout(state.label3DFinalTimer);
    state.label3DFinalTimer = window.setTimeout(() => sync3DLabelsNow(true), 260);
    if (state.label3DRafId || state.graphInstanceMode !== "3d") return;
    state.label3DRafId = window.requestAnimationFrame(() => {
      state.label3DRafId = 0;
      sync3DLabelsNow();
      if ((state.label3DEngineActive || state.autoRotate3D) && state.graphInstanceMode === "3d") {
        schedule3DLabelSync();
      }
    });
  }

  function withAlpha(hex, alpha) {
    const n = parseInt(hex.slice(1), 16);
    return "rgba(" + (n >> 16) + ", " + ((n >> 8) & 255) + ", " + (n & 255) + ", " + alpha + ")";
  }

  function node3DColorAccessor(node) {
    const pal = getPalette();
    let color = pal.fact3D;
    if (node.id === state.selectedNodeId) color = pal.selectedRing;
    else if (node.type === "fact" && state.searchHits.has(node.factId)) color = pal.hitRing;
    else if (node.type === "entity") color = pal.entity3D;
    else if (isOldStatus(node.status)) color = pal.oldStroke;
    else if (node.status === "future") color = pal.future;
    return isDimmedNode(node) ? withAlpha(color, DIM_ALPHA) : color;
  }

  function node3DValAccessor(node) {
    if (node.type === "entity") {
      return Math.min(26, 2.5 + Math.pow(node.degree || 1, 0.85) * 1.4);
    }
    return isOldStatus(node.status) ? 0.9 : 1.4;
  }

  async function mount3DGraph() {
    const mySeq = ++state.graphMountSeq;
    if (!detectWebGL()) {
      showToast(
        "Trình duyệt hoặc máy hiện tại không hỗ trợ WebGL nên chưa bật được 3D. Đang giữ chế độ 2D.",
        "warn"
      );
      state.graphMode = "2d";
      syncControlsFromState();
      mount2DGraph();
      return;
    }

    dom.graphLoadingText.textContent = "Đang nạp thư viện đồ thị 3D...";
    dom.graphLoading.hidden = false;

    let ForceGraph3DCtor;
    try {
      ForceGraph3DCtor = await load3DLibrary();
    } catch (err) {
      dom.graphLoading.hidden = true;
      if (mySeq !== state.graphMountSeq) return;
      showToast((err && err.message) || "Không nạp được chế độ 3D. Đang giữ chế độ 2D.", "warn");
      state.graphMode = "2d";
      syncControlsFromState();
      mount2DGraph();
      return;
    }

    // Abort if user switched mode, tab, or another mount superseded this one
    if (mySeq !== state.graphMountSeq || state.graphMode !== "3d" || state.tab !== "graph") {
      dom.graphLoading.hidden = true;
      return;
    }

    try {
      const pal = getPalette();
      const width = dom.graphStage.clientWidth || 800;
      const height = dom.graphStage.clientHeight || 600;
      const nodeCount = state.graphData.nodes.length;
      const reduced = prefersReducedMotion();

      state.light3D = state.graphData.links.length > 400;
      const graph = ForceGraph3DCtor({ controlType: "orbit" })(dom.graphMount)
        .width(width)
        .height(height)
        .backgroundColor(pal.canvasBg)
        .showNavInfo(false)
        .nodeId("id")
        .nodeRelSize(4)
        .nodeResolution(nodeCount > 500 ? 8 : 14)
        .nodeVal(node3DValAccessor)
        .nodeColor(node3DColorAccessor)
        .nodeOpacity(0.92)
        .nodeLabel(formatNodeTooltipHtml)
        .linkColor(linkColorAccessor)
        .linkOpacity(0.65)
        .linkVisibility(mention3DVisibility)
        // Chỉ đặt một lần: đổi độ rộng làm thư viện dựng lại cạnh, mô phỏng đã dừng thì cạnh mất chỗ.
        .linkWidth(state.light3D ? 0 : (link) => BASE_LINK_WIDTH[link.kind] * 0.7)
        .linkCurvature((link) => link.curvature || 0)
        .linkDirectionalArrowLength(directional3DArrowAccessor(state.graphData))
        .linkDirectionalArrowRelPos(1)
        .linkDirectionalArrowResolution(6)
        .linkDirectionalParticles(0)
        .linkDirectionalParticleSpeed(0.01)
        .linkDirectionalParticleWidth(6)
        .linkDirectionalParticleResolution(8)
        .linkDirectionalParticleColor(() => PALETTE.particle)
        .linkLabel(formatLinkTooltipHtml)
        .d3AlphaDecay(nodeCount > 500 ? 0.045 : 0.028)
        .d3VelocityDecay(nodeCount > 500 ? 0.48 : 0.4)
        .warmupTicks(reduced ? 60 : nodeCount > 400 ? 30 : 0)
        .cooldownTime(reduced ? 1500 : 8000)
        .onNodeClick(handleGraphNodeClick)
        .onLinkClick(handleGraphLinkClick)
        .onBackgroundClick(() => clearSelection(false))
        .onNodeDrag(update3DMentionPositions)
        .onNodeDragEnd(() => {
          update3DMentionPositions();
          schedule3DLabelSync();
        })
        .onEngineTick(() => {
          update3DMentionPositions();
          autoFitOnTick();
        })
        .onEngineStop(() => {
          state.label3DEngineActive = false;
          update3DMentionPositions();
          sync3DLabelsNow(true);
          autoFit(450);
          measure3DSpeed();
        });

      graph.d3Force("gravity", gravityForce());
      graph.graphData(cloneGraphData(state.graphData));
      state.graphInstance = graph;
      state.graphInstanceMode = "3d";
      state.label3DEngineActive = true;
      attachGraphResizeObserver();

      // Camera vẫn đổi sau khi mô phỏng dừng nên nhãn cần theo dõi cả OrbitControls.
      const ctrl = graph.controls();
      ctrl.autoRotateSpeed = 0.5;
      syncAutoRotate3D();
      start3DParticles(graph);
      ctrl.addEventListener("change", schedule3DLabelSync);
      state.label3DControlsCleanup = () => ctrl.removeEventListener("change", schedule3DLabelSync);
      schedule3DLabelSync();
    } catch (_webglInitErr) {
      destroyGraph();
      showToast(
        "Không khởi tạo được ngữ cảnh WebGL 3D trên trình duyệt này. Đang giữ chế độ 2D.",
        "warn"
      );
      state.graphMode = "2d";
      syncControlsFromState();
      mount2DGraph();
    } finally {
      dom.graphLoading.hidden = true;
    }
  }

  function cloneGraphData(data) {
    return {
      nodes: data.nodes.map((n) => ({ ...n })),
      links: data.links.map((l) => ({
        ...l,
        source: linkEndpointId(l.source),
        target: linkEndpointId(l.target)
      }))
    };
  }

  function directional3DArrowAccessor(data) {
    const count = data.links.filter((link) =>
      link.kind === "relation" || link.kind === "supersedes"
    ).length;
    return (link) => count <= 400 && (link.kind === "relation" || link.kind === "supersedes") ? 4.2 : 0;
  }

  function attachGraphResizeObserver() {
    if (state.graphResizeObserver) state.graphResizeObserver.disconnect();

    state.graphResizeObserver = new window.ResizeObserver(() => {
      if (!state.graphInstance || state.tab !== "graph") return;
      const w = dom.graphStage.clientWidth;
      const h = dom.graphStage.clientHeight;
      if (w > 0 && h > 0) {
        state.graphInstance.width(w).height(h);
        autoFit(0);
        if (state.graphInstanceMode === "3d") {
          schedule3DLabelSync();
        }
      }
    });
    state.graphResizeObserver.observe(dom.graphStage);
  }

  function rebuildGraphAndRender(opts) {
    const options = opts || {};
    buildGraphData();
    const isEmpty = updateGraphEmptyAndCounts();

    if (state.tab !== "graph" || isEmpty) {
      destroyGraph();
      return;
    }

    if (options.resetFit) state.userMovedGraph = false;

    // Qua ngưỡng nhẹ phải dựng lại vì độ rộng và cách vẽ đường chỉ được chọn lúc dựng.
    if (!state.graphInstance || state.graphInstanceMode !== state.graphMode ||
        (state.graphMode === "3d" && state.light3D !== (state.graphData.links.length > 400))) {
      destroyGraph();
      if (state.graphMode === "3d") {
        mount3DGraph();
      } else {
        mount2DGraph();
      }
      return;
    }

    const cloned = cloneGraphData(state.graphData);
    if (state.graphInstanceMode === "3d") dispose3DMentions();
    else measure2DNodes(cloned.nodes);
    state.graphInstance.graphData(cloned);
    if (state.graphInstanceMode === "3d") {
      state.graphInstance.linkDirectionalArrowLength(directional3DArrowAccessor(cloned));
      state.graphInstance.linkVisibility(mention3DVisibility);
      state.label3DLayoutAt = 0;
      state.label3DEngineActive = true;
      schedule3DLabelSync();
    }
    refreshGraphVisuals();
  }

  function refreshGraphVisuals() {
    if (!state.graphInstance) return;
    if (state.graphInstanceMode === "3d") {
      // Hàm mới mỗi lần để thư viện 3D tô lại vật liệu.
      state.graphInstance
        .nodeColor((node) => node3DColorAccessor(node))
        .linkColor((link) => linkColorAccessor(link));
      update3DMentionColors();
      schedule3DLabelSync();
    } else {
      state.graphInstance.nodeCanvasObject(draw2DNode).linkCanvasObject(draw2DLink);
    }
  }

  // Kéo nhẹ mọi nút về tâm để cụm rời không trôi xa; nút không liên kết kéo mạnh hơn.
  function gravityForce() {
    let nodes = [];
    const force = (alpha) => {
      for (const node of nodes) {
        const k = (node.degree ? 0.09 : 0.2) * alpha;
        const flat = node.vz === undefined;
        node.vx -= node.x * k * (flat ? 0.45 : 1);
        // 2D kéo dọc mạnh hơn để đồ thị trải theo khung ngang của màn hình.
        node.vy -= node.y * k * (flat ? 3.4 : 1);
        if (node.vz !== undefined) node.vz -= node.z * k;
      }
    };
    force.initialize = (list) => {
      nodes = list;
    };
    return force;
  }

  // Vùng trống để vừa khung; bên trái chừa cột nút phóng to, thu nhỏ.
  function freeAreas() {
    return [{ x1: 60, y1: 22, x2: dom.graphStage.clientWidth - 28, y2: dom.graphStage.clientHeight - 22 }];
  }

  function zoomBy(factor) {
    const graph = state.graphInstance;
    if (!graph) return;
    state.userMovedGraph = true;
    const ms = prefersReducedMotion() ? 0 : 180;
    if (state.graphInstanceMode === "2d") {
      graph.zoom(graph.zoom() * factor, ms);
      return;
    }
    const { pos, target } = cameraAxes();
    const at = (axis) => target[axis] + (pos[axis] - target[axis]) / factor;
    graph.cameraPosition({ x: at("x"), y: at("y"), z: at("z") }, target, ms);
  }

  function fit2D(nodes, ms) {
    const edge = (axis, size, sign) =>
      nodes.map((n) => n[axis] + (sign * (n[size] || 12)) / 2).reduce((a, b) => (sign < 0 ? Math.min(a, b) : Math.max(a, b)));
    const minX = edge("x", "w", -1);
    const maxX = edge("x", "w", 1);
    const minY = edge("y", "h", -1);
    const maxY = edge("y", "h", 1);
    let best = null;
    for (const area of freeAreas()) {
      const k = Math.min(1.5, (area.x2 - area.x1) / (maxX - minX), (area.y2 - area.y1) / (maxY - minY));
      if (!best || k > best.k) best = { k, area };
    }
    const offX = (best.area.x1 + best.area.x2 - dom.graphStage.clientWidth) / 2;
    const offY = (best.area.y1 + best.area.y2 - dom.graphStage.clientHeight) / 2;
    state.graphInstance.zoom(best.k, ms);
    state.graphInstance.centerAt((minX + maxX) / 2 - offX / best.k, (minY + maxY) / 2 - offY / best.k, ms);
  }

  // Trục phải, lên và lùi (về phía camera) của góc nhìn hiện tại.
  function cameraAxes() {
    const pos = state.graphInstance.cameraPosition();
    const target = state.graphInstance.controls().target;
    const norm = (v) => {
      const len = Math.hypot(v.x, v.y, v.z) || 1;
      return { x: v.x / len, y: v.y / len, z: v.z / len };
    };
    const cross = (a, b) => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x });
    const back = norm({ x: pos.x - target.x, y: pos.y - target.y, z: pos.z - target.z });
    const right = norm(cross(state.graphInstance.camera().up, back));
    return { pos, target, back, right, up: cross(back, right) };
  }

  function rotation3DFitDistance(nodes, center, back, halfX, halfY) {
    const horizontal = Math.hypot(back.x, back.z);
    return nodes.reduce((distance, node) => {
      const radius = Math.hypot(node.x - center.x, node.z - center.z);
      const y = node.y - center.y;
      // Cực đại theo cả vòng phương vị, giữ nguyên góc nghiêng camera của OrbitControls.
      return Math.max(distance,
        back.y * y + radius * Math.hypot(horizontal, 1 / halfX) + 8 / halfX,
        y * (back.y + horizontal / halfY) + radius * Math.abs(horizontal - back.y / halfY) + 8 / halfY,
        y * (back.y - horizontal / halfY) + radius * Math.abs(horizontal + back.y / halfY) + 8 / halfY);
    }, 220);
  }

  // zoomToFit của bản 3D đo từ gốc tọa độ nên hay cắt mép; tự tính khoảng cách camera.
  function fit3D(nodes, ms) {
    const { back, right, up } = cameraAxes();
    const mid = (key) => {
      const values = nodes.map((n) => n[key]);
      return (values.reduce((a, b) => Math.min(a, b)) + values.reduce((a, b) => Math.max(a, b))) / 2;
    };
    const center = { x: mid("x"), y: mid("y"), z: mid("z") };
    const dot = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z;
    const rotating = state.autoRotate3D;
    const points = nodes.map((n) => {
      const p = { x: n.x - center.x, y: n.y - center.y, z: n.z - center.z };
      return { x: dot(p, right), y: dot(p, up), z: dot(p, back) };
    });
    const width = dom.graphStage.clientWidth;
    const height = dom.graphStage.clientHeight;
    const tanY = Math.tan((state.graphInstance.camera().fov * Math.PI) / 360);
    const pixel = height / 2 / tanY; // số pixel ứng với 1 đơn vị ở khoảng cách 1
    let best = null;
    // Khi xoay, tâm nhìn phải trùng trục đứng của đồ thị; dịch ngang sẽ làm sai bán kính bao.
    const areas = rotating ? [{ x1: 28, y1: 28, x2: width - 28, y2: height - 36 }] : freeAreas();
    for (const area of areas) {
      const halfX = (rotating ? Math.min(width / 2 - area.x1, area.x2 - width / 2) : (area.x2 - area.x1) / 2) / pixel;
      const halfY = (rotating ? Math.min(height / 2 - area.y1, area.y2 - height / 2) : (area.y2 - area.y1) / 2) / pixel;
      if (halfX <= 0 || halfY <= 0) continue;
      const dist = rotating ? rotation3DFitDistance(nodes, center, back, halfX, halfY) : points.reduce(
        (d, p) => Math.max(d, p.z + (Math.abs(p.x) + 8) / halfX, p.z + (Math.abs(p.y) + 8) / halfY),
        220 // kho vài nút không bị phóng thành các khối cầu khổng lồ
      );
      if (!best || dist < best.dist) best = { dist, area };
    }
    if (!best) return;
    const shiftX = rotating ? 0 : (((best.area.x1 + best.area.x2 - width) / 2) * best.dist) / pixel;
    const shiftY = rotating ? 0 : (((best.area.y1 + best.area.y2 - height) / 2) * best.dist) / pixel;
    const look = {
      x: center.x - right.x * shiftX + up.x * shiftY,
      y: center.y - right.y * shiftX + up.y * shiftY,
      z: center.z - right.z * shiftX + up.z * shiftY
    };
    state.graphInstance.cameraPosition(
      { x: look.x + back.x * best.dist, y: look.y + back.y * best.dist, z: look.z + back.z * best.dist },
      look,
      rotating ? 0 : ms
    );
    window.setTimeout(schedule3DLabelSync, ms + 60);
  }

  function fitGraphToView(durationMs, filter) {
    if (!state.graphInstance) return;
    const ms = prefersReducedMotion() ? 0 : durationMs;
    const nodes = state.graphInstance
      .graphData()
      .nodes.filter((n) => Number.isFinite(n.x) && (!filter || filter(n)));
    if (!nodes.length) return;
    if (state.graphInstanceMode === "3d") fit3D(nodes, ms);
    else fit2D(nodes, ms);
  }

  function autoFit(durationMs) {
    if (!state.userMovedGraph) fitGraphToView(durationMs);
  }

  // Trong lúc mô phỏng còn chạy, giữ toàn bộ đồ thị trong khung.
  function autoFitOnTick() {
    const now = Date.now();
    if (now - state.lastTickFit < 250) return;
    state.lastTickFit = now;
    autoFit(0);
  }

  function focusNodeInGraph(nodeId) {
    if (!state.graphInstance || state.tab !== "graph") return;
    const target = state.graphInstance.graphData().nodes.find((n) => n.id === nodeId);
    // Đồ thị vừa dựng chưa có tọa độ: để tự vừa khung lo.
    if (!target || !Number.isFinite(target.x)) return;
    state.userMovedGraph = true;

    const ms = prefersReducedMotion() ? 0 : 450;
    if (state.graphInstanceMode === "2d") {
      state.graphInstance.centerAt(target.x, target.y, ms);
      if (state.graphInstance.zoom() < 1.1) state.graphInstance.zoom(1.25, ms);
    } else {
      const { back } = cameraAxes();
      const dist = 160;
      state.graphInstance.cameraPosition(
        { x: target.x + back.x * dist, y: target.y + back.y * dist, z: target.z + back.z * dist },
        target,
        ms
      );
      window.setTimeout(schedule3DLabelSync, ms + 60);
    }
  }

  // Sau khi khung chi tiết mở, đưa nút đang chọn vào tầm nhìn nếu nó ở ngoài hoặc bị che.
  function revealSelectedNode() {
    if (!state.graphInstance || !state.selectedNodeId) return;
    const node = state.graphInstance.graphData().nodes.find((n) => n.id === state.selectedNodeId);
    if (!node || !Number.isFinite(node.x)) return;
    const at = state.graphInstance.graph2ScreenCoords(node.x, node.y, node.z);
    const outside =
      at.x < 40 || at.y < 40 ||
      at.x > dom.graphStage.clientWidth - 40 || at.y > dom.graphStage.clientHeight - 40;
    if (!outside) return;
    const ms = prefersReducedMotion() ? 0 : 450;
    if (state.graphInstanceMode === "2d") {
      state.graphInstance.centerAt(node.x, node.y, ms);
    } else {
      // Dời camera song song, giữ nguyên hướng và khoảng cách.
      const { pos, target } = cameraAxes();
      state.graphInstance.cameraPosition(
        { x: pos.x + node.x - target.x, y: pos.y + node.y - target.y, z: pos.z + node.z - target.z },
        node,
        ms
      );
      window.setTimeout(schedule3DLabelSync, ms + 60);
    }
  }

  // Chỉ thao tác thật của người dùng mới tắt tự vừa khung (thư viện tự gọi onZoom).
  function watchUserMoves() {
    let start = null;
    const moved = () => {
      state.userMovedGraph = true;
    };
    dom.graphMount.addEventListener("wheel", moved, { capture: true, passive: true });
    dom.graphMount.addEventListener(
      "pointerdown",
      (e) => {
        start = { x: e.clientX, y: e.clientY };
      },
      true
    );
    dom.graphMount.addEventListener(
      "pointermove",
      (e) => {
        if (start && e.buttons && Math.hypot(e.clientX - start.x, e.clientY - start.y) > 4) moved();
      },
      true
    );
  }

  // Đo khung hình 3D sau khi mô phỏng dừng; chỉ gợi ý một lần, không tự đổi.
  function measure3DSpeed() {
    const graph = state.graphInstance;
    if (state.slow3DNotified) return;
    let frames = 0;
    let began = 0;
    const tick = (now) => {
      if (state.graphInstance !== graph || document.hidden) return;
      if (!began) began = now;
      else frames += 1;
      if (now - began < 2000) {
        window.requestAnimationFrame(tick);
      } else if ((frames * 1000) / (now - began) < SLOW_3D_FPS && !state.slow3DNotified) {
        state.slow3DNotified = true;
        showToast(
          "3D đang chạy chậm trên máy này. Bạn có thể bật \"Ẩn thực thể 1 liên kết\" hoặc quay về 2D.",
          "warn"
        );
      }
    };
    window.requestAnimationFrame(tick);
  }

  // ---------------------------------------------------------------------------
  // 8. Selection & Detail Panel (Fact & Entity)
  // ---------------------------------------------------------------------------
  function handleGraphLinkClick(link) {
    if (link.kind === "relation") {
      state.userMovedGraph = true;
      selectFact(link.factIds[0], { focusGraph: false });
    }
  }

  function handleGraphNodeClick(node) {
    state.userMovedGraph = true;
    // Chờ khung chi tiết mở và đồ thị co lại rồi mới xét nút có bị khuất không.
    window.setTimeout(revealSelectedNode, 120);
    if (node.type === "entity") {
      selectEntity(node.entityName, { focusGraph: false });
    } else if (node.type === "fact") {
      selectFact(node.factId, { focusGraph: false });
    }
  }

  function selectFact(factId, opts) {
    const options = opts || {};
    const fact = state.factById.get(factId);
    if (!fact) return;

    // If user jumps to an old fact while old facts are hidden on Graph, enable showOldFacts
    if (state.tab === "graph" && isOldStatus(fact.status) && !state.showOldFacts) {
      state.showOldFacts = true;
      syncControlsFromState();
      rebuildGraphAndRender({ resetFit: false });
    }

    state.selectedNodeId = factNodeId(factId);
    state.selectedNodeType = "fact";
    recomputeHighlightSets();
    refreshGraphVisuals();
    renderDetailPanel();
    updateListSelectionState();

    if (options.focusGraph) {
      focusNodeInGraph(state.selectedNodeId);
    }
  }

  function selectEntity(entityName, opts) {
    const options = opts || {};
    if (!state.entityIndex.has(entityName)) return;

    const targetId = entityNodeId(entityName);
    if (state.tab === "graph" && !state.graphNodeById.has(targetId)) {
      // Un-hide filters if entity was filtered out
      let changed = false;
      if (state.hideSingleEntities) {
        state.hideSingleEntities = false;
        changed = true;
      }
      if (!state.showOldFacts) {
        state.showOldFacts = true;
        changed = true;
      }
      if (changed) {
        syncControlsFromState();
        rebuildGraphAndRender({ resetFit: false });
      }
    }

    state.selectedNodeId = targetId;
    state.selectedNodeType = "entity";
    recomputeHighlightSets();
    refreshGraphVisuals();
    renderDetailPanel();
    updateListSelectionState();

    if (options.focusGraph) {
      focusNodeInGraph(targetId);
    }
  }

  function clearSelection(silent) {
    state.selectedNodeId = null;
    state.selectedNodeType = null;
    state.highlightNodes = new Set();
    state.highlightLinks = new Set();
    dom.detailPanel.hidden = true;
    dom.detailActions.hidden = true;
    dom.detailBody.replaceChildren();
    if (!silent) {
      refreshGraphVisuals();
      updateListSelectionState();
    }
  }

  function createLineageButton(factId, relationPrefix) {
    const target = state.factById.get(factId);
    const btn = el("button", "lineage-btn");
    btn.type = "button";
    const head = el("div", "lineage-head");
    head.appendChild(el("span", "mono", (relationPrefix ? relationPrefix + " " : "") + factId));
    if (target) {
      const st = statusInfo(target.status);
      head.appendChild(el("span", "pill " + st.pillClass, st.label));
    } else {
      head.appendChild(el("span", "pill pill-superseded", "Không có trong kho"));
    }
    btn.appendChild(head);
    btn.appendChild(
      el(
        "div",
        "lineage-snippet",
        target ? target.text : "Không tìm thấy nội dung bản ghi này."
      )
    );
    if (target) {
      btn.addEventListener("click", () => selectFact(factId, { focusGraph: true }));
    } else {
      btn.disabled = true;
    }
    return btn;
  }

  function renderDetailPanel() {
    if (!state.selectedNodeId) {
      dom.detailPanel.hidden = true;
      return;
    }
    dom.detailBody.replaceChildren();

    if (state.selectedNodeType === "fact") {
      const factId = state.selectedNodeId.slice(5);
      const fact = state.factById.get(factId);
      if (!fact) {
        clearSelection(false);
        return;
      }

      dom.detailTitle.textContent = "Chi tiết fact";
      dom.detailSubtitle.textContent = fact.id;

      // Badges
      const badges = el("div", "detail-badges");
      const st = statusInfo(fact.status);
      badges.appendChild(el("span", "pill " + st.pillClass, st.label));
      if (state.conflictIds.has(fact.id)) {
        badges.appendChild(el("span", "pill pill-conflict", "Đang xung đột"));
      }
      if (state.searchHits.has(fact.id)) {
        const hit = state.searchHits.get(fact.id);
        badges.appendChild(
          el("span", "pill pill-hit", "Khớp tìm kiếm " + Math.round((hit.score || 0) * 100) + "%")
        );
        if (hit.weak) {
          badges.appendChild(el("span", "pill pill-warn", "Khớp yếu"));
        }
      }
      if (state.tab === "list") {
        const jumpBtn = el("button", "btn btn-sm btn-secondary", "Xem trên đồ thị");
        jumpBtn.type = "button";
        jumpBtn.addEventListener("click", () => {
          switchTab("graph");
          selectFact(fact.id, { focusGraph: true });
        });
        badges.appendChild(jumpBtn);
      }
      dom.detailBody.appendChild(badges);

      // Conflict warning block with direct jump to conflicting peers
      if (state.conflictPeers.has(fact.id)) {
        const cBox = el("div", "detail-conflict-box");
        cBox.appendChild(
          el(
            "div",
            "",
            "Fact này thuộc nhánh xung đột với bản ghi khác cùng thay thế một fact gốc:"
          )
        );
        for (const peerId of state.conflictPeers.get(fact.id)) {
          cBox.appendChild(createLineageButton(peerId, "Xung đột với"));
        }
        dom.detailBody.appendChild(cBox);
      }

      // Main content
      const textSection = el("div", "detail-section");
      textSection.appendChild(el("p", "detail-fact-text", fact.text));
      dom.detailBody.appendChild(textSection);

      // Metadata grid
      const metaSection = el("div", "detail-section");
      metaSection.appendChild(el("div", "detail-label", "Thông tin & hiệu lực"));
      const grid = el("div", "meta-grid");
      const rows = [
        ["Hiệu lực từ", formatDate(fact.valid_from) || "chưa rõ"],
        ["Hết hiệu lực", formatDate(fact.effective_to) || (isOldStatus(fact.status) ? "chưa rõ" : "Đang áp dụng")],
        ["Nguồn", fact.source || "chưa rõ"],
        ["Tác giả", fact.author || "chưa rõ"]
      ];
      if (fact.created) rows.push(["Ngày tạo", formatDate(fact.created)]);
      for (const [k, v] of rows) {
        grid.appendChild(el("div", "meta-key", k));
        grid.appendChild(el("div", "meta-val", v));
      }
      metaSection.appendChild(grid);
      dom.detailBody.appendChild(metaSection);

      // Tags
      const tagsSection = el("div", "detail-section");
      tagsSection.appendChild(el("div", "detail-label", "Thẻ"));
      if (fact.tags.length > 0) {
        const wrap = el("div", "chip-wrap");
        for (const tag of fact.tags) {
          wrap.appendChild(el("span", "chip chip-tag", "#" + tag));
        }
        tagsSection.appendChild(wrap);
      } else {
        tagsSection.appendChild(el("div", "meta-key", "Chưa gắn thẻ"));
      }
      dom.detailBody.appendChild(tagsSection);

      // Entities (clickable!)
      const entSection = el("div", "detail-section");
      entSection.appendChild(el("div", "detail-label", "Thực thể"));
      if (fact.entities.length > 0) {
        const wrap = el("div", "chip-wrap");
        for (const ent of fact.entities) {
          const btn = el("button", "chip chip-entity", ent);
          btn.type = "button";
          btn.title = "Xem thực thể trên đồ thị";
          btn.addEventListener("click", () => selectEntity(ent, { focusGraph: true }));
          wrap.appendChild(btn);
        }
        entSection.appendChild(wrap);
      } else {
        entSection.appendChild(el("div", "meta-key", "Chưa có thực thể"));
      }
      dom.detailBody.appendChild(entSection);

      // Relations
      const relSection = el("div", "detail-section");
      relSection.appendChild(el("div", "detail-label", "Quan hệ"));
      if (fact.relations.length > 0) {
        const list = el("div", "relation-list");
        for (const [a, verb, b] of fact.relations) {
          const item = el("div", "relation-item");
          const btnA = el("button", "chip chip-entity", a);
          btnA.type = "button";
          btnA.addEventListener("click", () => selectEntity(a, { focusGraph: true }));
          const btnB = el("button", "chip chip-entity", b);
          btnB.type = "button";
          btnB.addEventListener("click", () => selectEntity(b, { focusGraph: true }));
          item.appendChild(btnA);
          item.appendChild(el("span", "relation-verb", verb));
          item.appendChild(btnB);
          list.appendChild(item);
        }
        relSection.appendChild(list);
      } else {
        relSection.appendChild(el("div", "meta-key", "Chưa có quan hệ"));
      }
      dom.detailBody.appendChild(relSection);

      // Supersedes ("Thay cho")
      const supSection = el("div", "detail-section");
      supSection.appendChild(el("div", "detail-label", "Thay cho"));
      if (fact.supersedes.length > 0) {
        const list = el("div", "lineage-list");
        for (const oldId of fact.supersedes) {
          list.appendChild(createLineageButton(oldId, ""));
        }
        supSection.appendChild(list);
      } else {
        supSection.appendChild(el("div", "meta-key", "Không thay cho fact nào"));
      }
      dom.detailBody.appendChild(supSection);

      // Superseded by ("Được thay bởi")
      const supBySection = el("div", "detail-section");
      supBySection.appendChild(el("div", "detail-label", "Được thay bởi"));
      if (fact.superseded_by.length > 0) {
        const list = el("div", "lineage-list");
        for (const newId of fact.superseded_by) {
          list.appendChild(createLineageButton(newId, ""));
        }
        supBySection.appendChild(list);
      } else {
        supBySection.appendChild(el("div", "meta-key", "Chưa bị thay thế"));
      }
      dom.detailBody.appendChild(supBySection);

      // Helpful hint if unlinked
      if (isFactUnlinked(fact)) {
        dom.detailBody.appendChild(
          el(
            "div",
            "detail-tip",
            "Fact này chưa có thực thể hoặc quan hệ nên hiện dạng chấm rời trên đồ thị. Bấm nút Sửa bên dưới để tạo bản thay thế kèm thực thể và quan hệ."
          )
        );
      }

      // Action buttons
      dom.btnActionExpire.disabled = isOldStatus(fact.status);
      dom.btnActionExpire.title = isOldStatus(fact.status)
        ? "Fact này đã hết hiệu lực hoặc đã bị thay"
        : "Đánh dấu fact hết hiệu lực từ một ngày xác định";
      const replaced = fact.superseded_by.length > 0;
      dom.btnActionReplace.hidden = replaced;
      dom.btnActionNewest.hidden = !replaced;
      dom.detailActions.hidden = false;
      dom.detailPanel.hidden = false;
      return;
    }

    if (state.selectedNodeType === "entity") {
      const entityName = state.selectedNodeId.slice(4);
      const entry = state.entityIndex.get(entityName);
      if (!entry) {
        clearSelection(false);
        return;
      }

      dom.detailTitle.textContent = entityName;
      dom.detailSubtitle.textContent =
        "Thực thể · " + formatNumber(entry.facts.size) + " fact · " + formatNumber(entry.relations.length) + " quan hệ";

      // Entity relations
      const relSection = el("div", "detail-section");
      relSection.appendChild(el("div", "detail-label", "Quan hệ liên quan"));
      if (entry.relations.length > 0) {
        const list = el("div", "relation-list");
        const seen = new Set();
        for (const rel of entry.relations) {
          const key = rel.source + "|" + rel.label + "|" + rel.target + "|" + rel.factId;
          if (seen.has(key)) continue;
          seen.add(key);

          const item = el("div", "relation-item");
          const btnA = el("button", "chip chip-entity", rel.source);
          btnA.type = "button";
          btnA.addEventListener("click", () => selectEntity(rel.source, { focusGraph: true }));
          const btnB = el("button", "chip chip-entity", rel.target);
          btnB.type = "button";
          btnB.addEventListener("click", () => selectEntity(rel.target, { focusGraph: true }));
          const factBtn = el("button", "btn btn-sm btn-ghost mono", rel.factId);
          factBtn.type = "button";
          factBtn.title = "Mở fact nguồn của quan hệ này";
          factBtn.addEventListener("click", () => selectFact(rel.factId, { focusGraph: true }));

          item.appendChild(btnA);
          item.appendChild(el("span", "relation-verb", rel.label));
          item.appendChild(btnB);
          item.appendChild(factBtn);
          list.appendChild(item);
        }
        relSection.appendChild(list);
      } else {
        relSection.appendChild(el("div", "meta-key", "Chưa có quan hệ với thực thể khác"));
      }
      dom.detailBody.appendChild(relSection);

      // Connected facts
      const factsSection = el("div", "detail-section");
      factsSection.appendChild(
        el("div", "detail-label", "Các fact nhắc tới thực thể (" + formatNumber(entry.facts.size) + ")")
      );
      const list = el("div", "lineage-list");
      const sortedFactIds = Array.from(entry.facts).sort((a, b) => {
        const fa = state.factById.get(a);
        const fb = state.factById.get(b);
        const oa = fa ? statusInfo(fa.status).order : 9;
        const ob = fb ? statusInfo(fb.status).order : 9;
        if (oa !== ob) return oa - ob;
        return String(fb ? fb.valid_from : "").localeCompare(String(fa ? fa.valid_from : ""));
      });
      for (const fid of sortedFactIds) {
        list.appendChild(createLineageButton(fid, ""));
      }
      factsSection.appendChild(list);
      dom.detailBody.appendChild(factsSection);

      dom.detailActions.hidden = true;
      dom.detailPanel.hidden = false;
    }
  }

  // ---------------------------------------------------------------------------
  // 9. List View (Filter, Sort, Pagination & Keyboard Navigation)
  // ---------------------------------------------------------------------------
  function getFilteredSortedFacts() {
    let items;
    if (state.searchQuery) {
      items = state.searchHitOrder
        .map((id) => state.factById.get(id))
        .filter(Boolean);
    } else {
      items = state.facts.slice();
    }

    if (state.listStatus === "conflict") {
      items = items.filter((f) => state.conflictIds.has(f.id));
    } else if (state.listStatus !== "all") {
      items = items.filter((f) => f.status === state.listStatus);
    }

    if (state.listSort !== "match") {
      items.sort((a, b) => {
        if (state.listSort === "oldest") {
          return (a.valid_from || a.created).localeCompare(b.valid_from || b.created);
        }
        if (state.listSort === "status") {
          const diff = statusInfo(a.status).order - statusInfo(b.status).order;
          if (diff !== 0) return diff;
          return (b.valid_from || b.created).localeCompare(a.valid_from || a.created);
        }
        if (state.listSort === "links") {
          const la = a.entities.length + a.relations.length + a.supersedes.length + a.superseded_by.length;
          const lb = b.entities.length + b.relations.length + b.supersedes.length + b.superseded_by.length;
          if (lb !== la) return lb - la;
        }
        return (b.valid_from || b.created).localeCompare(a.valid_from || a.created);
      });
    }

    return items;
  }

  function renderListView() {
    const items = getFilteredSortedFacts();
    dom.listCounts.textContent =
      "Đang hiện " +
      formatNumber(Math.min(items.length, state.listVisibleCount)) +
      " / " +
      formatNumber(items.length) +
      " fact";

    dom.listItems.replaceChildren();

    if (state.facts.length === 0) {
      dom.listEmptyTitle.textContent = "Dự án chưa có fact nào";
      dom.listEmptyDesc.textContent =
        "Kho bộ nhớ đang trống. Dùng local_memory.py add hoặc nhờ agent lưu fact đầu tiên cho dự án.";
      dom.listEmpty.hidden = false;
      dom.listPagination.hidden = true;
      return;
    }

    if (items.length === 0) {
      dom.listEmptyTitle.textContent = "Không có fact phù hợp";
      dom.listEmptyDesc.textContent = state.searchQuery
        ? "Thử từ khóa khác hoặc xóa bộ lọc trạng thái đang bật."
        : "Không có fact nào thuộc trạng thái đang chọn.";
      dom.listEmpty.hidden = false;
      dom.listPagination.hidden = true;
      return;
    }

    dom.listEmpty.hidden = true;
    const frag = document.createDocumentFragment();
    const slice = items.slice(0, state.listVisibleCount);
    const selectedFactId =
      state.selectedNodeType === "fact" && state.selectedNodeId
        ? state.selectedNodeId.slice(5)
        : null;

    slice.forEach((fact, idx) => {
      const row = el(
        "button",
        "fact-row" +
          (isOldStatus(fact.status) ? " is-old" : "") +
          (fact.id === selectedFactId ? " is-selected" : "")
      );
      row.type = "button";
      row.setAttribute("role", "option");
      row.setAttribute("aria-selected", fact.id === selectedFactId ? "true" : "false");
      row.dataset.factId = fact.id;
      row.dataset.index = String(idx);

      const top = el("div", "fact-row-top");
      const st = statusInfo(fact.status);
      top.appendChild(el("span", "pill " + st.pillClass, st.label));

      if (state.conflictIds.has(fact.id)) {
        top.appendChild(el("span", "pill pill-conflict", "Xung đột"));
      }
      if (state.searchHits.has(fact.id)) {
        const hit = state.searchHits.get(fact.id);
        top.appendChild(el("span", "pill pill-hit", Math.round((hit.score || 0) * 100) + "%"));
        if (hit.weak) {
          top.appendChild(el("span", "pill pill-warn", "Khớp yếu"));
        }
      }
      if (isFactUnlinked(fact)) {
        top.appendChild(el("span", "pill pill-unlinked", "Chưa có quan hệ"));
      }
      top.appendChild(el("span", "fact-row-id", fact.id));

      const dateStr = fact.effective_to
        ? (formatDate(fact.valid_from) || "?") + " → " + formatDate(fact.effective_to)
        : formatDate(fact.valid_from);
      if (dateStr) {
        top.appendChild(el("span", "fact-row-date", dateStr));
      }

      const textEl = el("p", "fact-row-text", fact.text);

      const meta = el("div", "fact-row-meta");
      meta.appendChild(
        el("span", "fact-row-source", "Nguồn: " + (fact.source || "chưa rõ"))
      );
      const maxChips = 4;
      fact.entities.slice(0, maxChips).forEach((ent) => {
        meta.appendChild(el("span", "chip", ent));
      });
      if (fact.entities.length > maxChips) {
        meta.appendChild(el("span", "chip", "+" + (fact.entities.length - maxChips)));
      }
      if (fact.relations.length > 0) {
        meta.appendChild(
          el("span", "", "· " + formatNumber(fact.relations.length) + " quan hệ")
        );
      }

      row.appendChild(top);
      row.appendChild(textEl);
      row.appendChild(meta);

      row.addEventListener("click", () => {
        selectFact(fact.id, { focusGraph: false });
      });
      row.addEventListener("keydown", handleListRowKeydown);

      frag.appendChild(row);
    });

    dom.listItems.appendChild(frag);

    if (items.length > state.listVisibleCount) {
      const remain = items.length - state.listVisibleCount;
      dom.btnListMore.textContent =
        "Hiển thị thêm " + formatNumber(Math.min(LIST_PAGE_SIZE, remain)) + " fact (còn " + formatNumber(remain) + ")";
      dom.listPagination.hidden = false;
    } else {
      dom.listPagination.hidden = true;
    }
  }

  function updateListSelectionState() {
    const selectedFactId =
      state.selectedNodeType === "fact" && state.selectedNodeId
        ? state.selectedNodeId.slice(5)
        : null;
    const rows = dom.listItems.querySelectorAll(".fact-row");
    for (const row of rows) {
      const isSel = Boolean(selectedFactId && row.dataset.factId === selectedFactId);
      row.classList.toggle("is-selected", isSel);
      row.setAttribute("aria-selected", isSel ? "true" : "false");
    }
  }

  function handleListRowKeydown(e) {
    const rows = Array.from(dom.listItems.querySelectorAll(".fact-row"));
    if (!rows.length) return;
    const cur = rows.indexOf(e.currentTarget);
    if (cur < 0) return;

    let nextIdx = -1;
    if (e.key === "ArrowDown") nextIdx = Math.min(rows.length - 1, cur + 1);
    else if (e.key === "ArrowUp") nextIdx = Math.max(0, cur - 1);
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = rows.length - 1;

    if (nextIdx >= 0 && nextIdx !== cur) {
      e.preventDefault();
      rows[nextIdx].focus();
    }
  }

  // ---------------------------------------------------------------------------
  // 10. Search Controller
  // ---------------------------------------------------------------------------
  let searchDebounceTimer = 0;
  let searchRequestSeq = 0;

  async function runSearch(query, opts) {
    const options = opts || {};
    const q = String(query || "").trim();
    if (q && !state.searchQuery) {
      state.sortBeforeSearch = state.listSort;
      state.listSort = "match";
    } else if (!q && state.searchQuery) {
      state.listSort = state.sortBeforeSearch;
    }
    state.searchQuery = q;
    dom.listSortMatch.hidden = !q;
    dom.listSort.value = state.listSort;
    dom.searchClear.hidden = !q;
    dom.searchKbd.hidden = Boolean(q);

    if (!q) {
      state.searchHits = new Map();
      state.searchHitOrder = [];
      dom.searchBanner.hidden = true;
      state.listVisibleCount = LIST_PAGE_SIZE;
      refreshGraphVisuals();
      renderListView();
      if (state.selectedNodeId) renderDetailPanel();
      return;
    }

    const seq = ++searchRequestSeq;
    try {
      const res = await apiFetch("/api/search?q=" + encodeURIComponent(q));
      if (seq !== searchRequestSeq) return;

      const hits = Array.isArray(res && res.hits) ? res.hits : [];
      state.searchHits = new Map();
      state.searchHitOrder = [];
      for (const h of hits) {
        if (!h || !h.id) continue;
        state.searchHits.set(String(h.id), {
          id: String(h.id),
          score: Number(h.score || 0),
          weak: Boolean(h.weak)
        });
        state.searchHitOrder.push(String(h.id));
      }

      updateSearchBanner(hits);
      state.listVisibleCount = LIST_PAGE_SIZE;
      refreshGraphVisuals();
      renderListView();
      if (state.selectedNodeId) renderDetailPanel();
    } catch (err) {
      if (seq !== searchRequestSeq) return;
      if (!options.silent && err && err.code !== "SESSION_EXPIRED" && err.code !== "NETWORK") {
        showToast(err.message || "Tìm kiếm thất bại.", "error");
      }
    }
  }

  function updateSearchBanner(hits) {
    if (!state.searchQuery) {
      dom.searchBanner.hidden = true;
      return;
    }
    const count = hits.length;
    dom.searchSummary.textContent =
      count > 0
        ? "Tìm thấy " + formatNumber(count) + " kết quả cho \"" + state.searchQuery + "\""
        : "Không có kết quả nào khớp cho \"" + state.searchQuery + "\"";

    const topWeak = count > 0 && Boolean(hits[0].weak);
    dom.searchWeakBadge.hidden = !topWeak;

    // Warn if search hits include old facts currently hidden in graph view
    let hiddenOldHits = 0;
    if (!state.showOldFacts) {
      for (const h of hits) {
        const f = state.factById.get(String(h.id));
        if (f && isOldStatus(f.status)) hiddenOldHits += 1;
      }
    }
    if (hiddenOldHits > 0 && state.tab === "graph") {
      dom.searchOldHint.textContent =
        "(gồm " + formatNumber(hiddenOldHits) + " fact cũ đang ẩn — bật \"Hiện fact cũ\" để xem trên đồ thị)";
      dom.searchOldHint.hidden = false;
    } else {
      dom.searchOldHint.hidden = true;
    }

    dom.btnSearchFit.hidden = !(count > 0 && state.tab === "graph");
    dom.searchBanner.hidden = false;
  }

  function clearSearch() {
    window.clearTimeout(searchDebounceTimer);
    dom.searchInput.value = "";
    runSearch("");
  }

  // ---------------------------------------------------------------------------
  // 11. Modals, Focus Trap & Mutation Flows (Replace, Expire, Delete, Close)
  // ---------------------------------------------------------------------------
  function getFocusableElements(container) {
    return Array.from(
      container.querySelectorAll(
        'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      )
    ).filter((elNode) => !elNode.hidden && elNode.offsetParent !== null);
  }

  function openModal(modalEl, initialFocusEl) {
    closeActiveModal(true);
    state.modalReturnFocus = document.activeElement;
    state.activeModalId = modalEl.id;
    dom.modalBackdrop.hidden = false;
    modalEl.hidden = false;
    window.requestAnimationFrame(() => {
      if (initialFocusEl && typeof initialFocusEl.focus === "function") {
        initialFocusEl.focus();
      } else {
        const focusables = getFocusableElements(modalEl);
        if (focusables.length > 0) focusables[0].focus();
      }
    });
  }

  function closeActiveModal(skipReturnFocus) {
    if (!state.activeModalId) return;
    const modalEl = $(state.activeModalId);
    if (modalEl) modalEl.hidden = true;
    dom.modalBackdrop.hidden = true;
    state.activeModalId = null;

    if (!skipReturnFocus && state.modalReturnFocus && typeof state.modalReturnFocus.focus === "function") {
      state.modalReturnFocus.focus();
    }
    state.modalReturnFocus = null;
  }

  function handleModalKeydown(e) {
    if (!state.activeModalId) return;
    if (e.key === "Escape") {
      e.preventDefault();
      closeActiveModal();
      return;
    }
    if (e.key === "Tab") {
      const modalEl = $(state.activeModalId);
      if (!modalEl) return;
      const focusables = getFocusableElements(modalEl);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  }

  function showModalError(boxEl, textEl, reloadBtnEl, message, isConflict409) {
    textEl.textContent = message;
    reloadBtnEl.hidden = !isConflict409;
    boxEl.hidden = false;
  }

  function hideModalError(boxEl, reloadBtnEl) {
    boxEl.hidden = true;
    reloadBtnEl.hidden = true;
  }

  // --- Replace (Sửa -> tạo fact mới thay fact cũ) ---
  function openReplaceModal(factId) {
    const fact = state.factById.get(factId);
    if (!fact) return;
    state.replaceTargetId = fact.id;
    dom.replaceFactId.textContent = fact.id;
    dom.replaceText.value = fact.text;
    dom.replaceTextCount.textContent = formatNumber(fact.text.length) + " / 2.000";
    dom.replaceSource.value = fact.source;
    dom.replaceEntities.value = fact.entities.join(", ");
    dom.replaceRelations.value = fact.relations
      .map((r) => r[0] + " | " + r[1] + " | " + r[2])
      .join("\n");
    dom.replaceTags.value = fact.tags.join(", ");
    dom.replaceReason.value = "";
    hideModalError(dom.replaceError, dom.replaceErrorReload);
    state.replaceOriginal = replaceFormSnapshot();
    updateReplaceSubmit();
    openModal(dom.modalReplace, dom.replaceText);
  }

  // Lý do cập nhật không tính là thay đổi nội dung.
  function replaceFormSnapshot() {
    return JSON.stringify(
      [dom.replaceText, dom.replaceSource, dom.replaceEntities, dom.replaceRelations, dom.replaceTags].map((f) =>
        f.value.trim()
      )
    );
  }

  function updateReplaceSubmit() {
    const unchanged = replaceFormSnapshot() === state.replaceOriginal;
    dom.btnReplaceSubmit.disabled = unchanged;
    dom.replaceNoChange.hidden = !unchanged;
  }

  function newestVersionId(factId) {
    const seen = new Set();
    let id = factId;
    while (!seen.has(id)) {
      seen.add(id);
      const next = (state.factById.get(id) || { superseded_by: [] }).superseded_by
        .map((n) => state.factById.get(n))
        .filter(Boolean)
        .sort((a, b) => b.created.localeCompare(a.created))[0];
      if (!next) break;
      id = next.id;
    }
    return id;
  }

  function parseCsvField(raw, fieldLabel) {
    const items = [];
    const seen = new Set();
    for (const part of String(raw || "").split(",")) {
      const clean = part.trim();
      if (!clean) continue;
      if (clean.length > 120) {
        throw new Error(fieldLabel + " có mục vượt quá 120 ký tự: \"" + truncate(clean, 30) + "\".");
      }
      if (!seen.has(clean)) {
        seen.add(clean);
        items.push(clean);
      }
    }
    if (items.length > 20) {
      throw new Error(fieldLabel + " tối đa 20 mục (hiện có " + items.length + ").");
    }
    return items;
  }

  function parseRelationsField(raw) {
    const relations = [];
    const lines = String(raw || "").split(/\r?\n/);
    for (let i = 0; i < lines.length; i += 1) {
      const line = lines[i].trim();
      if (!line) continue;
      const parts = line.split("|").map((p) => p.trim());
      if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) {
        throw new Error(
          "Dòng quan hệ số " +
            (i + 1) +
            " chưa đúng định dạng \"Thực thể A | quan hệ | Thực thể B\"."
        );
      }
      for (const p of parts) {
        if (p.length > 120) {
          throw new Error("Dòng quan hệ số " + (i + 1) + " có thành phần vượt quá 120 ký tự.");
        }
      }
      relations.push(parts);
    }
    if (relations.length > 20) {
      throw new Error("Danh sách quan hệ tối đa 20 dòng (hiện có " + relations.length + ").");
    }
    return relations;
  }

  async function submitReplaceForm(e) {
    e.preventDefault();
    if (!state.replaceTargetId) return;
    hideModalError(dom.replaceError, dom.replaceErrorReload);

    const text = dom.replaceText.value.trim();
    if (!text) {
      showModalError(
        dom.replaceError,
        dom.replaceErrorText,
        dom.replaceErrorReload,
        "Vui lòng nhập nội dung cho fact mới.",
        false
      );
      dom.replaceText.focus();
      return;
    }
    if (text.length > 2000) {
      showModalError(
        dom.replaceError,
        dom.replaceErrorText,
        dom.replaceErrorReload,
        "Nội dung fact tối đa 2.000 ký tự.",
        false
      );
      dom.replaceText.focus();
      return;
    }

    let entities;
    let tags;
    let relations;
    try {
      entities = parseCsvField(dom.replaceEntities.value, "Danh sách thực thể");
      tags = parseCsvField(dom.replaceTags.value, "Danh sách thẻ");
      relations = parseRelationsField(dom.replaceRelations.value);
    } catch (valErr) {
      showModalError(
        dom.replaceError,
        dom.replaceErrorText,
        dom.replaceErrorReload,
        valErr.message,
        false
      );
      return;
    }

    dom.btnReplaceSubmit.disabled = true;
    try {
      const res = await apiFetch("/api/replace", {
        method: "POST",
        body: {
          id: state.replaceTargetId,
          rev: state.rev,
          text,
          source: dom.replaceSource.value.trim(),
          entities,
          relations,
          tags,
          reason: dom.replaceReason.value.trim()
        }
      });
      closeActiveModal();
      showToast("Đã lưu bản thay thế mới (" + (res && res.id ? res.id : "") + ").", "ok");
      await loadMemoryData({ selectFactId: res && res.id ? String(res.id) : null });
    } catch (err) {
      if (err && err.code !== "SESSION_EXPIRED") {
        showModalError(
          dom.replaceError,
          dom.replaceErrorText,
          dom.replaceErrorReload,
          err.message || "Không lưu được bản thay thế.",
          err.status === 409
        );
      }
    } finally {
      updateReplaceSubmit();
    }
  }

  // --- Expire (Đánh dấu hết hiệu lực) ---
  function openExpireModal(factId) {
    const fact = state.factById.get(factId);
    if (!fact) return;
    state.expireTargetId = fact.id;
    dom.expireFactSummary.textContent = "[" + fact.id + "] " + fact.text;
    dom.expireDate.value = todayIsoDate();
    dom.expireDateText.textContent = formatDate(dom.expireDate.value);
    dom.expireReason.value = "";
    hideModalError(dom.expireError, dom.expireErrorReload);
    dom.btnExpireSubmit.disabled = false;
    openModal(dom.modalExpire, dom.expireDate);
  }

  async function submitExpireForm(e) {
    e.preventDefault();
    if (!state.expireTargetId) return;
    hideModalError(dom.expireError, dom.expireErrorReload);

    const dateVal = dom.expireDate.value.trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(dateVal)) {
      showModalError(
        dom.expireError,
        dom.expireErrorText,
        dom.expireErrorReload,
        "Vui lòng chọn ngày hết hiệu lực hợp lệ.",
        false
      );
      dom.expireDate.focus();
      return;
    }

    if (!dom.expireReason.value.trim()) {
      showModalError(
        dom.expireError,
        dom.expireErrorText,
        dom.expireErrorReload,
        "Vui lòng nhập lý do hết hiệu lực.",
        false
      );
      dom.expireReason.focus();
      return;
    }

    dom.btnExpireSubmit.disabled = true;
    try {
      await apiFetch("/api/expire", {
        method: "POST",
        body: {
          id: state.expireTargetId,
          rev: state.rev,
          date: dateVal,
          reason: dom.expireReason.value.trim()
        }
      });
      const id = state.expireTargetId;
      closeActiveModal();
      showToast("Đã đánh dấu fact hết hiệu lực từ ngày " + formatDate(dateVal) + ".", "ok");
      await loadMemoryData({ selectFactId: id });
    } catch (err) {
      if (err && err.code !== "SESSION_EXPIRED") {
        showModalError(
          dom.expireError,
          dom.expireErrorText,
          dom.expireErrorReload,
          err.message || "Không đánh dấu hết hiệu lực được.",
          err.status === 409
        );
      }
    } finally {
      dom.btnExpireSubmit.disabled = false;
    }
  }

  // --- Delete (Mandatory Preview -> Confirm) ---
  function getSelectedDeleteMode() {
    const fact = state.deleteTargetId ? state.factById.get(state.deleteTargetId) : null;
    if (!fact || fact.supersedes.length === 0) return "single";
    return dom.deleteModeHistory.checked ? "with_history" : "restore_previous";
  }

  function renderPreviewIdList(listEl, ids, emptyText) {
    listEl.replaceChildren();
    if (!Array.isArray(ids) || ids.length === 0) {
      listEl.appendChild(el("li", "", emptyText));
      return;
    }
    for (const rawId of ids) {
      const id = String(rawId);
      const fact = state.factById.get(id);
      const li = el("li", "");
      li.appendChild(el("span", "mono", id));
      if (fact) {
        li.appendChild(document.createTextNode(" — " + truncate(fact.text, 90)));
      }
      listEl.appendChild(li);
    }
  }

  async function requestDeletePreview() {
    if (!state.deleteTargetId) return;
    const seq = ++state.deletePreviewSeq;
    const mode = getSelectedDeleteMode();

    state.deletePreviewValid = false;
    dom.btnDeleteSubmit.disabled = true;
    dom.deletePreviewBox.hidden = true;
    dom.deletePreviewLoading.hidden = false;
    hideModalError(dom.deleteError, dom.deleteErrorReload);

    try {
      const res = await apiFetch("/api/delete", {
        method: "POST",
        body: {
          id: state.deleteTargetId,
          rev: state.rev,
          mode,
          preview: true
        }
      });
      if (seq !== state.deletePreviewSeq) return;

      const toDelete = Array.isArray(res && res.delete) ? res.delete : [];
      const toRestore = Array.isArray(res && res.becomes_active) ? res.becomes_active : [];
      renderPreviewIdList(dom.deletePreviewDeleteList, toDelete, "Không có fact nào bị xóa.");
      renderPreviewIdList(dom.deletePreviewRestoreList, toRestore, "Không có fact nào hiệu lực lại.");

      dom.deletePreviewBox.hidden = false;
      state.deletePreviewValid = toDelete.length > 0;
      dom.btnDeleteSubmit.disabled = !state.deletePreviewValid;
    } catch (err) {
      if (seq !== state.deletePreviewSeq) return;
      if (err && err.code !== "SESSION_EXPIRED") {
        showModalError(
          dom.deleteError,
          dom.deleteErrorText,
          dom.deleteErrorReload,
          err.message || "Không tính được phạm vi xóa.",
          err.status === 409
        );
      }
    } finally {
      if (seq === state.deletePreviewSeq) {
        dom.deletePreviewLoading.hidden = true;
      }
    }
  }

  function openDeleteModal(factId) {
    const fact = state.factById.get(factId);
    if (!fact) return;
    state.deleteTargetId = fact.id;
    dom.deleteProjectName.textContent = state.project || "Dự án hiện tại";
    dom.deleteFactSummary.textContent = "[" + fact.id + "] " + fact.text;

    const hasSupersedes = fact.supersedes.length > 0;
    dom.deleteModeGroup.hidden = !hasSupersedes;
    dom.deleteModeRestore.checked = true;

    openModal(dom.modalDelete, hasSupersedes ? dom.deleteModeRestore : dom.btnDeleteCancel);
    requestDeletePreview();
  }

  async function submitDeleteForm(e) {
    e.preventDefault();
    if (!state.deleteTargetId || !state.deletePreviewValid) return;

    const mode = getSelectedDeleteMode();
    dom.btnDeleteSubmit.disabled = true;
    hideModalError(dom.deleteError, dom.deleteErrorReload);

    try {
      const res = await apiFetch("/api/delete", {
        method: "POST",
        body: {
          id: state.deleteTargetId,
          rev: state.rev,
          mode,
          preview: false
        }
      });
      const deletedCount = Array.isArray(res && res.deleted) ? res.deleted.length : 1;
      const indexClean = res ? res.index_clean !== false : true;

      closeActiveModal();
      clearSelection(true);
      if (!indexClean) {
        showToast(
          "Đã xóa " +
            formatNumber(deletedCount) +
            " fact khỏi đĩa, nhưng dọn chỉ mục gặp lỗi. Hãy chạy lệnh reindex để đồng bộ tìm kiếm.",
          "warn"
        );
      } else {
        showToast("Đã xóa vĩnh viễn " + formatNumber(deletedCount) + " fact.", "ok");
      }
      await loadMemoryData({ preserveSelection: false });
    } catch (err) {
      if (err && err.code !== "SESSION_EXPIRED") {
        if (err.status === 409) {
          state.deletePreviewValid = false;
        }
        showModalError(
          dom.deleteError,
          dom.deleteErrorText,
          dom.deleteErrorReload,
          err.message || "Xóa fact thất bại.",
          err.status === 409
        );
      }
      dom.btnDeleteSubmit.disabled = !state.deletePreviewValid;
    }
  }

  // --- Conflicts Modal ---
  function openConflictsModal() {
    const pairs =
      state.overview && Array.isArray(state.overview.conflicts) ? state.overview.conflicts : [];
    dom.conflictsList.replaceChildren();

    if (!pairs.length) {
      dom.conflictsList.appendChild(el("p", "modal-text", "Hiện không có cặp fact xung đột nào."));
    } else {
      pairs.forEach((pair, idx) => {
        if (!Array.isArray(pair) || pair.length < 2) return;
        const box = el("div", "conflict-pair");
        box.appendChild(el("div", "conflict-pair-label", "Xung đột #" + (idx + 1)));
        const grid = el("div", "conflict-pair-grid");
        pair.forEach((rawId) => {
          const fid = String(rawId);
          const btn = createLineageButton(fid, "");
          btn.addEventListener("click", () => {
            closeActiveModal(true);
            selectFact(fid, { focusGraph: true });
          });
          grid.appendChild(btn);
        });
        box.appendChild(grid);
        dom.conflictsList.appendChild(box);
      });
    }

    openModal(dom.modalConflicts, dom.btnConflictsClose);
  }

  // --- Close Server ---
  function openCloseModal() {
    dom.closeProjectName.textContent = state.project || "hiện tại";
    dom.btnCloseConfirm.disabled = false;
    openModal(dom.modalClose, dom.btnCloseConfirm);
  }

  async function confirmCloseServer() {
    dom.btnCloseConfirm.disabled = true;
    try {
      await apiFetch("/api/close", { method: "POST", body: {} });
    } catch (_err) {
      // Server may shut down immediately after replying
    }
    state.serverClosed = true;
    try {
      window.sessionStorage.removeItem(SESSION_TOKEN_KEY);
    } catch (_err) {
      // ignore
    }
    state.token = null;
    closeActiveModal(true);
    destroyGraph();
    showBlockingState({
      title: "Đã đóng phiên máy chủ cục bộ",
      desc:
        "Máy chủ giao diện của dự án " +
        (state.project || "") +
        " đã dừng an toàn. Bạn có thể đóng thẻ trình duyệt này."
    });
  }

  // ---------------------------------------------------------------------------
  // 12. Tab, Mode & Control Synchronization
  // ---------------------------------------------------------------------------
  function syncControlsFromState() {
    const isGraph = state.tab === "graph";
    dom.tabGraph.classList.toggle("is-active", isGraph);
    dom.tabGraph.setAttribute("aria-selected", isGraph ? "true" : "false");
    dom.tabGraph.tabIndex = isGraph ? 0 : -1;

    dom.tabList.classList.toggle("is-active", !isGraph);
    dom.tabList.setAttribute("aria-selected", !isGraph ? "true" : "false");
    dom.tabList.tabIndex = !isGraph ? 0 : -1;

    dom.panelGraph.hidden = !isGraph;
    dom.panelList.hidden = isGraph;
    dom.graphControls.hidden = !isGraph;
    dom.graphLegend.hidden = !isGraph;
    dom.listControls.hidden = isGraph;

    const is3D = state.graphMode === "3d";
    dom.btnMode2D.classList.toggle("is-active", !is3D);
    dom.btnMode2D.setAttribute("aria-pressed", !is3D ? "true" : "false");
    dom.btnMode3D.classList.toggle("is-active", is3D);
    dom.btnMode3D.setAttribute("aria-pressed", is3D ? "true" : "false");

    syncAutoRotate3D();
    dom.filterShowOld.checked = state.showOldFacts;
    dom.filterHideSingle.checked = state.hideSingleEntities;
    dom.listStatusFilter.value = state.listStatus;
    dom.listSort.value = state.listSort;
  }

  function switchTab(nextTab) {
    if (nextTab !== "graph" && nextTab !== "list") return;
    if (state.tab === nextTab) return;
    state.tab = nextTab;
    syncControlsFromState();
    // Nút "Xem trên đồ thị" trong khung chi tiết chỉ dành cho thẻ Danh sách.
    if (state.selectedNodeId) renderDetailPanel();

    if (nextTab === "graph") {
      rebuildGraphAndRender({ resetFit: true });
    } else {
      // Release active WebGL/canvas simulation while viewing list to save CPU/RAM
      destroyGraph();
      renderListView();
    }
    if (state.searchQuery) {
      updateSearchBanner(state.searchHitOrder.map((id) => state.searchHits.get(id)).filter(Boolean));
    }
  }

  function switchGraphMode(nextMode) {
    if (nextMode !== "2d" && nextMode !== "3d") return;
    if (state.graphMode === nextMode && state.graphInstanceMode === nextMode) return;
    state.graphMode = nextMode;
    syncControlsFromState();
    // Always dispose previous graph engine before initializing the other mode
    destroyGraph();
    if (state.tab === "graph" && state.graphData.nodes.length > 0) {
      if (nextMode === "3d") {
        mount3DGraph();
      } else {
        mount2DGraph();
      }
    }
  }

  async function handleReloadFromConflictModal() {
    closeActiveModal();
    await loadMemoryData({ preserveSelection: true });
    showToast("Đã tải dữ liệu mới nhất. Hãy kiểm tra lại trước khi lưu.", "ok");
  }

  // ---------------------------------------------------------------------------
  // 13. Event Wiring & Bootstrap
  // ---------------------------------------------------------------------------
  function bindEvents() {
    watchUserMoves();

    // Search
    dom.searchForm.addEventListener("submit", (e) => {
      e.preventDefault();
      window.clearTimeout(searchDebounceTimer);
      runSearch(dom.searchInput.value);
    });

    dom.searchInput.addEventListener("input", () => {
      const val = dom.searchInput.value;
      const hasVal = Boolean(val.trim());
      dom.searchClear.hidden = !hasVal;
      dom.searchKbd.hidden = hasVal;
      window.clearTimeout(searchDebounceTimer);
      searchDebounceTimer = window.setTimeout(() => {
        runSearch(val);
      }, 280);
    });

    dom.searchClear.addEventListener("click", () => {
      clearSearch();
      dom.searchInput.focus();
    });

    dom.btnSearchReset.addEventListener("click", clearSearch);
    dom.btnSearchFit.addEventListener("click", () => {
      state.userMovedGraph = true;
      if (state.searchHitOrder.length === 1) {
        focusNodeInGraph(factNodeId(state.searchHitOrder[0]));
        return;
      }
      const isHit = (n) => n.type === "fact" && state.searchHits.has(n.factId);
      fitGraphToView(400, state.graphData.nodes.some(isHit) ? isHit : null);
    });

    // Topbar actions
    dom.btnConflicts.addEventListener("click", openConflictsModal);
    dom.btnRefresh.addEventListener("click", () => {
      loadMemoryData({ preserveSelection: true });
    });
    dom.btnClose.addEventListener("click", openCloseModal);

    // Banners
    dom.alertAction.addEventListener("click", () => {
      if (alertActionCallback) alertActionCallback();
    });
    dom.alertDismiss.addEventListener("click", hideAlertBanner);
    dom.unlinkedDismiss.addEventListener("click", () => {
      state.unlinkedDismissed = true;
      dom.unlinkedBanner.hidden = true;
    });

    // State overlay action
    dom.stateAction.addEventListener("click", () => {
      if (stateActionCallback) stateActionCallback();
    });

    // Tabs (click + arrow keyboard navigation)
    dom.tabGraph.addEventListener("click", () => switchTab("graph"));
    dom.tabList.addEventListener("click", () => switchTab("list"));

    function handleTabKeydown(e) {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        const next = state.tab === "graph" ? "list" : "graph";
        switchTab(next);
        (next === "graph" ? dom.tabGraph : dom.tabList).focus();
      }
    }
    dom.tabGraph.addEventListener("keydown", handleTabKeydown);
    dom.tabList.addEventListener("keydown", handleTabKeydown);

    // Graph controls
    dom.btnMode2D.addEventListener("click", () => switchGraphMode("2d"));
    dom.btnMode3D.addEventListener("click", () => switchGraphMode("3d"));
    dom.filterShowOld.addEventListener("change", () => {
      state.showOldFacts = dom.filterShowOld.checked;
      rebuildGraphAndRender({ resetFit: true });
      if (state.searchQuery) {
        updateSearchBanner(state.searchHitOrder.map((id) => state.searchHits.get(id)).filter(Boolean));
      }
    });

    dom.filterHideSingle.addEventListener("change", () => {
      state.hideSingleEntities = dom.filterHideSingle.checked;
      rebuildGraphAndRender({ resetFit: true });
    });

    dom.btnFit.addEventListener("click", () => {
      state.userMovedGraph = false;
      fitGraphToView(400);
    });

    dom.graphEmptyAction.addEventListener("click", () => {
      state.showOldFacts = true;
      syncControlsFromState();
      rebuildGraphAndRender({ resetFit: true });
    });

    dom.btnZoomIn.addEventListener("click", () => zoomBy(1.35));
    dom.btnZoomOut.addEventListener("click", () => zoomBy(1 / 1.35));

    // List controls
    dom.listStatusFilter.addEventListener("change", () => {
      state.listStatus = dom.listStatusFilter.value;
      state.listVisibleCount = LIST_PAGE_SIZE;
      renderListView();
    });

    dom.listSort.addEventListener("change", () => {
      state.listSort = dom.listSort.value;
      state.listVisibleCount = LIST_PAGE_SIZE;
      renderListView();
    });

    dom.btnListMore.addEventListener("click", () => {
      state.listVisibleCount += LIST_PAGE_SIZE;
      renderListView();
    });

    // Detail panel actions
    dom.btnDetailClose.addEventListener("click", () => clearSelection(false));
    dom.btnActionReplace.addEventListener("click", () => {
      if (state.selectedNodeType === "fact" && state.selectedNodeId) {
        openReplaceModal(state.selectedNodeId.slice(5));
      }
    });
    dom.btnActionExpire.addEventListener("click", () => {
      if (state.selectedNodeType === "fact" && state.selectedNodeId) {
        openExpireModal(state.selectedNodeId.slice(5));
      }
    });
    dom.btnActionDelete.addEventListener("click", () => {
      if (state.selectedNodeType === "fact" && state.selectedNodeId) {
        openDeleteModal(state.selectedNodeId.slice(5));
      }
    });

    dom.btnActionNewest.addEventListener("click", () => {
      selectFact(newestVersionId(state.selectedNodeId.slice(5)), { focusGraph: true });
    });

    // Replace modal
    dom.replaceText.addEventListener("input", () => {
      dom.replaceTextCount.textContent =
        formatNumber(dom.replaceText.value.length) + " / 2.000";
    });
    dom.formReplace.addEventListener("submit", submitReplaceForm);
    dom.formReplace.addEventListener("input", updateReplaceSubmit);
    dom.btnReplaceCancel.addEventListener("click", () => closeActiveModal());
    dom.btnReplaceCloseX.addEventListener("click", () => closeActiveModal());
    dom.replaceErrorReload.addEventListener("click", handleReloadFromConflictModal);

    // Expire modal
    dom.expireDate.addEventListener("input", () => {
      dom.expireDateText.textContent = formatDate(dom.expireDate.value);
    });
    dom.formExpire.addEventListener("submit", submitExpireForm);
    dom.btnExpireCancel.addEventListener("click", () => closeActiveModal());
    dom.btnExpireCloseX.addEventListener("click", () => closeActiveModal());
    dom.expireErrorReload.addEventListener("click", handleReloadFromConflictModal);

    // Delete modal
    dom.formDelete.addEventListener("submit", submitDeleteForm);
    dom.btnDeleteCancel.addEventListener("click", () => closeActiveModal());
    dom.btnDeleteCloseX.addEventListener("click", () => closeActiveModal());
    dom.deleteErrorReload.addEventListener("click", handleReloadFromConflictModal);
    [dom.deleteModeRestore, dom.deleteModeHistory].forEach((radio) => {
      radio.addEventListener("change", requestDeletePreview);
    });

    // Conflicts modal
    dom.btnConflictsClose.addEventListener("click", () => closeActiveModal());
    dom.btnConflictsCloseX.addEventListener("click", () => closeActiveModal());

    // Close server modal
    dom.btnCloseCancel.addEventListener("click", () => closeActiveModal());
    dom.btnCloseCloseX.addEventListener("click", () => closeActiveModal());
    dom.btnCloseConfirm.addEventListener("click", confirmCloseServer);

    // Backdrop click closes modal
    dom.modalBackdrop.addEventListener("click", (e) => {
      if (e.target === dom.modalBackdrop) {
        closeActiveModal();
      }
    });

    // Global keyboard shortcuts
    document.addEventListener("keydown", (e) => {
      if (state.activeModalId) {
        handleModalKeydown(e);
        return;
      }
      if (e.key === "Escape" && state.selectedNodeId) {
        e.preventDefault();
        clearSelection(false);
        return;
      }
      if (
        e.key === "/" &&
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey &&
        document.activeElement &&
        !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)
      ) {
        e.preventDefault();
        dom.searchInput.focus();
        dom.searchInput.select();
      }
    });

    // Clean up GPU/canvas resources when leaving the page
    window.addEventListener("beforeunload", () => {
      destroyGraph();
    });
  }

  async function init() {
    syncControlsFromState();
    const ok = await bootstrapSession();
    if (!ok) return;
    hideBlockingState();
    await loadMemoryData({ preserveSelection: false });
  }

  bindEvents();
  init();
})();
