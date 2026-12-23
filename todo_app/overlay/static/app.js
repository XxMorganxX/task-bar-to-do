const state = {
  currentMode: "open",
  counts: { open: 0, due: 0, completed: 0 },
  currentTodos: [],
  availableGroups: [],
  customGroups: [],
  hiddenGroups: [],
  groupOrder: [],
  confirmDeleteGroupKey: null,
  confirmDeleteGroupTimer: null,
  draggedGroupKey: null,
  dragOverGroupKey: null,
  defaultUser: "",
  calendarUsers: [],
  defaultCalendarUser: "",
  refreshTimer: null,
  isEditing: false,
  isRefreshing: false,
  collapsedGroups: {},
  confirmDeleteTodoId: null,
  confirmDeleteTimer: null,
  linear: {
    // Off until GET /api/linear/status says otherwise; off means no Linear UI at all.
    enabled: false,
    status: null,
    teams: [],
    notifications: [],
    showBacklog: false,
    freshnessTimer: null,
    pendingEdits: new Map(),
    justCompleted: new Map(),
    highlightId: null,
    groupBy: "time",
    expandedIds: new Set(),
  },
};

const elements = {
  userLabel: document.getElementById("userLabel"),
  listHeading: document.getElementById("listHeading"),
  statusMessage: document.getElementById("statusMessage"),
  errorBanner: document.getElementById("errorBanner"),
  emptyState: document.getElementById("emptyState"),
  todoList: document.getElementById("todoList"),
  refreshButton: document.getElementById("refreshButton"),
  panelCloseButton: document.getElementById("panelCloseButton"),
  addGroupToggleButton: document.getElementById("addGroupToggleButton"),
  addGroupCancelButton: document.getElementById("addGroupCancelButton"),
  addGroupPanel: document.getElementById("addGroupPanel"),
  addToggleButton: document.getElementById("addToggleButton"),
  addCancelButton: document.getElementById("addCancelButton"),
  addPanel: document.getElementById("addPanel"),
  createGroupForm: document.getElementById("createGroupForm"),
  createGroupName: document.getElementById("createGroupName"),
  createForm: document.getElementById("createForm"),
  createTitle: document.getElementById("createTitle"),
  createDueAt: document.getElementById("createDueAt"),
  createGroup: document.getElementById("createGroup"),
  createDetails: document.getElementById("createDetails"),
  openCount: document.getElementById("openCount"),
  dueCount: document.getElementById("dueCount"),
  completedCount: document.getElementById("completedCount"),
  groupSuggestions: document.getElementById("groupSuggestions"),
  summaryTiles: Array.from(document.querySelectorAll(".summary-tile")),
  modalBackdrop: document.getElementById("modalBackdrop"),
  editForm: document.getElementById("editForm"),
  editTodoId: document.getElementById("editTodoId"),
  editTitle: document.getElementById("editTitle"),
  editDueAt: document.getElementById("editDueAt"),
  editGroup: document.getElementById("editGroup"),
  editDetails: document.getElementById("editDetails"),
  closeModalButton: document.getElementById("closeModalButton"),
  clearDueButton: document.getElementById("clearDueButton"),
  infoModalBackdrop: document.getElementById("infoModalBackdrop"),
  infoModalSubtitle: document.getElementById("infoModalSubtitle"),
  infoModalBody: document.getElementById("infoModalBody"),
  closeInfoModalButton: document.getElementById("closeInfoModalButton"),
  shareModalBackdrop: document.getElementById("shareModalBackdrop"),
  shareForm: document.getElementById("shareForm"),
  shareTodoId: document.getElementById("shareTodoId"),
  shareMode: document.getElementById("shareMode"),
  shareRecipients: document.getElementById("shareRecipients"),
  shareRecipientsLabel: document.getElementById("shareRecipientsLabel"),
  shareSubjectRow: document.getElementById("shareSubjectRow"),
  shareSubject: document.getElementById("shareSubject"),
  shareBodyRow: document.getElementById("shareBodyRow"),
  shareBody: document.getElementById("shareBody"),
  shareHelpText: document.getElementById("shareHelpText"),
  shareSubmitButton: document.getElementById("shareSubmitButton"),
  shareCancelButton: document.getElementById("shareCancelButton"),
  closeShareModalButton: document.getElementById("closeShareModalButton"),
  calendarModalBackdrop: document.getElementById("calendarModalBackdrop"),
  calendarForm: document.getElementById("calendarForm"),
  calendarTodoId: document.getElementById("calendarTodoId"),
  calendarOptions: document.getElementById("calendarOptions"),
  calendarSubmitButton: document.getElementById("calendarSubmitButton"),
  calendarCancelButton: document.getElementById("calendarCancelButton"),
  closeCalendarModalButton: document.getElementById("closeCalendarModalButton"),
  moveModalBackdrop: document.getElementById("moveModalBackdrop"),
  moveForm: document.getElementById("moveForm"),
  moveTodoId: document.getElementById("moveTodoId"),
  moveGroupSelect: document.getElementById("moveGroupSelect"),
  moveSubmitButton: document.getElementById("moveSubmitButton"),
  moveCancelButton: document.getElementById("moveCancelButton"),
  closeMoveModalButton: document.getElementById("closeMoveModalButton"),
  advanceModalBackdrop: document.getElementById("advanceModalBackdrop"),
  advanceForm: document.getElementById("advanceForm"),
  advanceTodoId: document.getElementById("advanceTodoId"),
  advanceTitle: document.getElementById("advanceTitle"),
  advanceDueAt: document.getElementById("advanceDueAt"),
  advanceDetails: document.getElementById("advanceDetails"),
  advancePreviousTitle: document.getElementById("advancePreviousTitle"),
  advanceSubmitButton: document.getElementById("advanceSubmitButton"),
  advanceCancelButton: document.getElementById("advanceCancelButton"),
  closeAdvanceModalButton: document.getElementById("closeAdvanceModalButton"),
  chainModalBackdrop: document.getElementById("chainModalBackdrop"),
  chainModalSubtitle: document.getElementById("chainModalSubtitle"),
  chainTimeline: document.getElementById("chainTimeline"),
  closeChainModalButton: document.getElementById("closeChainModalButton"),
  linearInboxButton: document.getElementById("linearInboxButton"),
  linearInboxCount: document.getElementById("linearInboxCount"),
  linearInboxPanel: document.getElementById("linearInboxPanel"),
  linearInboxSubtitle: document.getElementById("linearInboxSubtitle"),
  linearInboxMarkSeenButton: document.getElementById("linearInboxMarkSeenButton"),
  linearInboxList: document.getElementById("linearInboxList"),
};

function setStatus(message, isError = false) {
  elements.statusMessage.textContent = message || "";
  elements.statusMessage.style.color = isError ? "#ffb4ad" : "#9ae6a4";
}

function setError(message) {
  if (!message) {
    elements.errorBanner.classList.add("hidden");
    elements.errorBanner.textContent = "";
    return;
  }

  elements.errorBanner.classList.remove("hidden");
  elements.errorBanner.textContent = message;
}

function setButtonBusy(button, busy, busyLabel = "Working...") {
  if (!button) return;
  if (busy) {
    if (!button.dataset.originalLabel) {
      button.dataset.originalLabel = button.textContent;
    }
    button.disabled = true;
    button.textContent = busyLabel;
    button.classList.add("is-busy");
    return;
  }

  if (button.dataset.originalLabel) {
    button.textContent = button.dataset.originalLabel;
    delete button.dataset.originalLabel;
  }
  button.disabled = false;
  button.classList.remove("is-busy");
}

function findDeleteButton(todoId) {
  return Array.from(elements.todoList.querySelectorAll('button[data-action="delete"]'))
    .find((button) => button.dataset.todoId === todoId) || null;
}

function clearDeleteConfirmation() {
  const previousTodoId = state.confirmDeleteTodoId;
  if (state.confirmDeleteTimer) {
    window.clearTimeout(state.confirmDeleteTimer);
    state.confirmDeleteTimer = null;
  }
  state.confirmDeleteTodoId = null;
  if (!previousTodoId) {
    return;
  }

  const button = findDeleteButton(previousTodoId);
  if (button) {
    button.textContent = "Delete";
  }
}

function buildTodoMessage(todo) {
  const lines = [todo.title || "Untitled todo"];
  if (todo.details) {
    lines.push("");
    lines.push(todo.details);
  }
  if (todo.due_display) {
    lines.push("");
    lines.push(`Due: ${todo.due_display}`);
  }
  return lines.join("\n");
}

function normalizeShareText(text) {
  return String(text || "")
    .replaceAll("+", " ")
    .replace(/\s+/g, " ")
    .trim();
}

function normalizeGroupName(value) {
  return String(value || "")
    .replace(/\s+/g, " ")
    .trim();
}

function prettifyTodoTitle(text) {
  const normalized = normalizeShareText(text);
  if (!normalized) return "Untitled Todo";

  return normalized
    .split(" ")
    .map((word) => {
      if (!word) return word;
      if (/^[A-Z0-9&/-]+$/.test(word)) return word;
      return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();
    })
    .join(" ");
}

function prettifyCalendarUser(value) {
  const normalized = String(value || "").trim();
  if (!normalized) return "Calendar";

  return normalized
    .split("_")
    .map((part) => {
      if (!part) return part;
      if (part.toLowerCase() === "ai") return "AI";
      return part.charAt(0).toUpperCase() + part.slice(1);
    })
    .join(" ");
}

function formatInviteDate(todo) {
  if (!todo.due_at) {
    return "";
  }

  const dueDate = new Date(todo.due_at);
  if (Number.isNaN(dueDate.getTime())) {
    return normalizeShareText(todo.due_display || "");
  }

  return new Intl.DateTimeFormat(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(dueDate);
}

function buildInviteEmailDraft(todo) {
  const subject = prettifyTodoTitle(todo.title);
  const formattedDate = formatInviteDate(todo);
  const message = formattedDate
    ? `I'd like to invite you to the ${subject} on ${formattedDate}.`
    : `I'd like to invite you to the ${subject}.`;

  return { subject, message };
}

function parseRecipients(value) {
  return String(value || "")
    .split(/[\n,;]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function encodeMailtoComponent(value) {
  return encodeURIComponent(String(value || ""));
}

function buildMailtoUrl(recipients, subject, body) {
  const queryParts = [];
  if (subject) {
    queryParts.push(`subject=${encodeMailtoComponent(subject)}`);
  }
  if (body) {
    queryParts.push(`body=${encodeMailtoComponent(body)}`);
  }
  const query = queryParts.length ? `?${queryParts.join("&")}` : "";
  return `mailto:${recipients.map((recipient) => encodeMailtoComponent(recipient)).join(",")}${query}`;
}

const ACCESS_KEY_STORAGE_KEY = "todo.overlay.accessKey";

/*
 * Every API request needs the app's private key. The menu bar injects it into the panel.
 * `todo open` passes it to the browser page in the URL fragment, which is moved into
 * localStorage so reloads and bookmarks of the plain address keep working.
 */
function loadAccessKey() {
  if (window.ACCESS_KEY) return window.ACCESS_KEY;
  const keyFromUrl = new URLSearchParams(window.location.hash.slice(1)).get("key");
  try {
    if (keyFromUrl) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
      window.localStorage.setItem(ACCESS_KEY_STORAGE_KEY, keyFromUrl);
    }
    return keyFromUrl || window.localStorage.getItem(ACCESS_KEY_STORAGE_KEY) || "";
  } catch (error) {
    return keyFromUrl || "";
  }
}

const accessKey = loadAccessKey();

async function fetchJson(path, options = {}) {
  const url = (window.API_BASE || "") + path;
  const response = await fetch(url, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-Todo-Key": accessKey,
      ...(options.headers || {}),
    },
  });

  let payload = {};
  try {
    payload = await response.json();
  } catch (error) {
    payload = {};
  }

  if (!response.ok || payload.success === false) {
    const message = payload.error || `Request failed (${response.status})`;
    throw new Error(message);
  }

  return payload;
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function titleForMode(mode) {
  if (mode === "due") return "Due Today";
  if (mode === "completed") return "Completed Todos";
  return "Open Todos";
}

function updateCounts(counts) {
  state.counts = counts;
  elements.openCount.textContent = String(counts.open || 0);
  elements.dueCount.textContent = String(counts.due || 0);
  elements.completedCount.textContent = String(counts.completed || 0);
}

function cloneTodos(todos) {
  return todos.map((todo) => ({ ...todo }));
}

function optimisticCounts(todo, action) {
  const counts = { ...state.counts };

  if (action === "complete") {
    counts.open = Math.max(0, (counts.open || 0) - 1);
    counts.completed = (counts.completed || 0) + 1;
    if (state.currentMode === "due") {
      counts.due = Math.max(0, (counts.due || 0) - 1);
    }
  } else if (action === "reopen") {
    counts.open = (counts.open || 0) + 1;
    counts.completed = Math.max(0, (counts.completed || 0) - 1);
  } else if (action === "delete") {
    if (todo.completed) {
      counts.completed = Math.max(0, (counts.completed || 0) - 1);
    } else {
      counts.open = Math.max(0, (counts.open || 0) - 1);
      if (state.currentMode === "due") {
        counts.due = Math.max(0, (counts.due || 0) - 1);
      }
    }
  }

  return counts;
}

function optimisticTodos(todoId, action) {
  let todos = cloneTodos(state.currentTodos);

  if (action === "delete") {
    return todos.filter((todo) => todo.id !== todoId);
  }

  todos = todos.map((todo) => {
    if (todo.id !== todoId) return todo;
    return {
      ...todo,
      completed: action === "complete",
    };
  });

  if ((action === "complete" && state.currentMode !== "completed")
    || (action === "reopen" && state.currentMode === "completed")) {
    todos = todos.filter((todo) => todo.id !== todoId);
  }

  return todos;
}

function updateActiveMode() {
  elements.listHeading.textContent = titleForMode(state.currentMode);
  for (const tile of elements.summaryTiles) {
    tile.classList.toggle("is-active", tile.dataset.mode === state.currentMode);
  }
}

function toggleAddPanel(show) {
  const visible = typeof show === "boolean" ? show : elements.addPanel.classList.contains("hidden");
  if (visible) {
    elements.addGroupPanel.classList.add("hidden");
    elements.addGroupToggleButton.classList.remove("is-active");
    toggleLinearInbox(false);
  }
  elements.addPanel.classList.toggle("hidden", !visible);
  elements.addToggleButton.classList.toggle("is-active", visible);
  if (visible) {
    elements.createTitle.focus();
  }
}

function toggleAddGroupPanel(show) {
  const visible = typeof show === "boolean" ? show : elements.addGroupPanel.classList.contains("hidden");
  if (visible) {
    elements.addPanel.classList.add("hidden");
    elements.addToggleButton.classList.remove("is-active");
    toggleLinearInbox(false);
  }
  elements.addGroupPanel.classList.toggle("hidden", !visible);
  elements.addGroupToggleButton.classList.toggle("is-active", visible);
  if (visible) {
    elements.createGroupName.focus();
  }
}

const UNGROUPED_GROUP_KEY = "__ungrouped__";
const UNGROUPED_GROUP_LABEL = "Ungrouped";
const CALENDAR_GROUP_KEY = "__calendar__";
const CALENDAR_GROUP_LABEL = "Calendar";

const GROUP_TINT_HUES = [10, 35, 55, 95, 150, 195, 220, 265, 305, 335];

function groupTintForKey(key) {
  const source = String(key || "");
  let hash = 0;
  for (let i = 0; i < source.length; i += 1) {
    hash = (hash * 31 + source.charCodeAt(i)) >>> 0;
  }
  const hue = GROUP_TINT_HUES[hash % GROUP_TINT_HUES.length];
  return {
    soft: `hsla(${hue}, 55%, 70%, 0.09)`,
    accent: `hsla(${hue}, 55%, 70%, 0.45)`,
  };
}
const GROUP_ORDER_STORAGE_PREFIX = "homeassist.todo.groupOrder";
const COLLAPSED_GROUPS_STORAGE_KEY = "homeassist.todo.collapsedGroups";
const CUSTOM_GROUPS_STORAGE_PREFIX = "homeassist.todo.customGroups";

function uniqueGroupKeys(keys) {
  const seen = new Set();
  const unique = [];
  for (const key of keys || []) {
    const normalized = String(key || "").trim();
    if (!normalized || seen.has(normalized)) {
      continue;
    }
    seen.add(normalized);
    unique.push(normalized);
  }
  return unique;
}

function groupOrderStorageKey() {
  const userKey = String(state.defaultUser || "default")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "_");
  return `${GROUP_ORDER_STORAGE_PREFIX}:${userKey}`;
}

function customGroupsStorageKey() {
  const userKey = String(state.defaultUser || "default")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "_");
  return `${CUSTOM_GROUPS_STORAGE_PREFIX}:${userKey}`;
}

function loadGroupOrder() {
  state.groupOrder = [];
  try {
    const raw = window.localStorage.getItem(groupOrderStorageKey());
    if (!raw) {
      return;
    }
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return;
    }
    state.groupOrder = uniqueGroupKeys(parsed);
  } catch (_error) {
    state.groupOrder = [];
  }
}

function saveGroupOrder() {
  try {
    window.localStorage.setItem(groupOrderStorageKey(), JSON.stringify(uniqueGroupKeys(state.groupOrder)));
  } catch (_error) {
    // Ignore storage errors in restricted browser contexts.
  }
}

function loadCustomGroups() {
  state.customGroups = [];
  try {
    const raw = window.localStorage.getItem(customGroupsStorageKey());
    if (!raw) {
      return;
    }
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return;
    }
    state.customGroups = sortedUniqueGroupNames(parsed);
  } catch (_error) {
    state.customGroups = [];
  }
}

function clearStoredCustomGroups() {
  try {
    window.localStorage.removeItem(customGroupsStorageKey());
  } catch (_error) {
    // Ignore storage errors in restricted browser contexts.
  }
}

/**
 * One-time migration of categories that previously lived only in this browser's
 * localStorage. They are pushed to the server registry, which is now the single source of
 * truth, then dropped locally. Any category that fails to upload is left in localStorage
 * so the next load retries it.
 */
async function migrateLocalCustomGroups() {
  const pending = sortedUniqueGroupNames(state.customGroups);
  if (!pending.length) {
    return;
  }

  const failed = [];
  for (const name of pending) {
    try {
      await fetchJson("/api/todos/categories", {
        method: "POST",
        body: JSON.stringify({ name }),
      });
    } catch (_error) {
      failed.push(name);
    }
  }

  state.customGroups = failed;
  if (failed.length) {
    try {
      window.localStorage.setItem(customGroupsStorageKey(), JSON.stringify(failed));
    } catch (_error) {
      // Ignore storage errors in restricted browser contexts.
    }
  } else {
    clearStoredCustomGroups();
  }
}

function groupKeyFromName(name) {
  const normalized = normalizeGroupName(name);
  return normalized ? normalized.toLowerCase() : UNGROUPED_GROUP_KEY;
}

function sortedUniqueGroupNames(values) {
  const seen = new Map();
  for (const value of values || []) {
    const normalized = normalizeGroupName(value);
    if (!normalized) continue;
    const key = normalized.toLowerCase();
    if (!seen.has(key)) {
      seen.set(key, normalized);
    }
  }
  return Array.from(seen.values()).sort((left, right) => (
    left.localeCompare(right, undefined, { sensitivity: "base" })
  ));
}

function isGroupHidden(name) {
  const normalized = normalizeGroupName(name).toLowerCase();
  if (!normalized) return false;
  return (state.hiddenGroups || []).some((hidden) => hidden.toLowerCase() === normalized);
}

function upsertAvailableGroups(values) {
  // Categories are server-owned; `state.customGroups` only holds legacy localStorage
  // entries still awaiting migration (see migrateLocalCustomGroups).
  //
  // Removed categories are filtered out here rather than at the call sites, because
  // mergeGroupsFromTodos feeds groups back in from past todos -- which still legitimately
  // carry a removed category and would otherwise resurrect it in the pickers.
  state.availableGroups = sortedUniqueGroupNames([...(values || []), ...(state.customGroups || [])])
    .filter((name) => !isGroupHidden(name));
  renderGroupSuggestions();
}

function renderGroupSuggestions() {
  if (!elements.groupSuggestions) {
    return;
  }
  elements.groupSuggestions.innerHTML = "";
  for (const groupName of state.availableGroups) {
    const option = document.createElement("option");
    option.value = groupName;
    elements.groupSuggestions.appendChild(option);
  }
}

function mergeGroupsFromTodos(todos) {
  const merged = [...state.availableGroups];
  for (const todo of todos) {
    if (isExternalTodo(todo)) {
      continue;
    }
    const groupName = normalizeGroupName(todo.group);
    if (groupName) {
      merged.push(groupName);
    }
  }
  upsertAvailableGroups(merged);
}

async function addCustomGroup(groupName) {
  const normalized = normalizeGroupName(groupName);
  if (!normalized) {
    return { success: false, reason: "Group name cannot be empty." };
  }
  if (normalized.toLowerCase() === CALENDAR_GROUP_LABEL.toLowerCase()) {
    return { success: false, reason: "Calendar is reserved for synced calendar events." };
  }
  if (isReservedLinearGroupName(normalized)) {
    return { success: false, reason: `"${normalized}" is reserved for Linear.` };
  }

  const exists = state.availableGroups.some((group) => group.toLowerCase() === normalized.toLowerCase());

  // Persist server-side so the category is visible to the menubar and to MCP clients,
  // and survives clearing browser data.
  let payload;
  try {
    payload = await fetchJson("/api/todos/categories", {
      method: "POST",
      body: JSON.stringify({ name: normalized }),
    });
  } catch (error) {
    return { success: false, reason: error.message || "Unable to save group." };
  }

  upsertAvailableGroups(payload.categories || [...state.availableGroups, normalized]);

  const groupKey = groupKeyFromName(normalized);
  if (!state.groupOrder.includes(groupKey)) {
    const calendarIndex = state.groupOrder.indexOf(CALENDAR_GROUP_KEY);
    if (calendarIndex >= 0) {
      state.groupOrder.splice(calendarIndex, 0, groupKey);
    } else {
      state.groupOrder.push(groupKey);
    }
    saveGroupOrder();
  }

  return { success: true, reason: exists ? "exists" : "created", name: normalized };
}

function findGroupDeleteButton(groupKey) {
  return Array.from(elements.todoList.querySelectorAll("button.group-delete-button"))
    .find((button) => button.dataset.groupKey === groupKey) || null;
}

function clearGroupDeleteConfirmation() {
  const previousKey = state.confirmDeleteGroupKey;
  if (state.confirmDeleteGroupTimer) {
    window.clearTimeout(state.confirmDeleteGroupTimer);
    state.confirmDeleteGroupTimer = null;
  }
  state.confirmDeleteGroupKey = null;
  if (!previousKey) {
    return;
  }

  const button = findGroupDeleteButton(previousKey);
  if (button) {
    button.textContent = "Remove";
    button.classList.remove("is-confirming");
  }
}

function removeGroupFromOrder(groupKey) {
  const filtered = state.groupOrder.filter((key) => key !== groupKey);
  if (filtered.length === state.groupOrder.length) {
    return;
  }
  state.groupOrder = filtered;
  saveGroupOrder();
}

/**
 * Remove a folder from the folder list. This is deliberately visual only: todos already
 * filed under it keep their folder and keep displaying it, so a folder that still holds
 * todos stays on screen and simply stops being offered for new ones.
 */
async function deleteGroup(group, button) {
  if (state.confirmDeleteGroupKey !== group.key) {
    clearGroupDeleteConfirmation();
    state.confirmDeleteGroupKey = group.key;
    button.textContent = "Confirm";
    button.classList.add("is-confirming");
    state.confirmDeleteGroupTimer = window.setTimeout(() => {
      if (state.confirmDeleteGroupKey === group.key) {
        clearGroupDeleteConfirmation();
        setStatus("Folder removal cancelled.");
      }
    }, 5000);
    setStatus(`Remove "${group.label}" from the folder list? Existing todos keep it.`);
    return;
  }

  clearGroupDeleteConfirmation();
  const retainedCount = group.items.length;

  try {
    setButtonBusy(button, true, "...");
    const payload = await fetchJson(
      `/api/todos/categories?name=${encodeURIComponent(group.label)}`,
      { method: "DELETE" },
    );
    state.hiddenGroups = sortedUniqueGroupNames(payload.hidden || [group.label]);
    upsertAvailableGroups(payload.categories || []);
    removeGroupFromOrder(group.key);
    renderTodos(state.currentTodos);

    setStatus(
      retainedCount > 0
        ? `Removed "${group.label}" from the folder list. ${retainedCount} existing todo${retainedCount === 1 ? "" : "s"} keep it.`
        : `Removed "${group.label}" from the folder list.`,
    );
  } catch (error) {
    setStatus(error.message || "Unable to remove folder.", true);
  } finally {
    setButtonBusy(button, false);
  }
}

function groupForTodo(todo) {
  if ((todo.source_type || "").toLowerCase() === "calendar") {
    return {
      key: CALENDAR_GROUP_KEY,
      label: CALENDAR_GROUP_LABEL,
    };
  }
  if (isLinearTodo(todo)) {
    const info = todo.linear || {};
    if (linearGroupsByTime()) {
      const bucket = linearTimeBucket(todo);
      return { key: `${LINEAR_TIME_GROUP_KEY_PREFIX}${bucket.id}`, label: bucket.label };
    }
    return {
      key: `${LINEAR_GROUP_KEY_PREFIX}${info.team_key || ""}`,
      label: info.team_name || info.team_key || "Linear",
    };
  }
  const groupName = normalizeGroupName(todo.group);
  return {
    key: groupKeyFromName(groupName),
    label: groupName || UNGROUPED_GROUP_LABEL,
  };
}

function defaultGroupComparator(left, right, orderedGroups) {
  const leftIsLinear = isLinearGroupKey(left.key);
  const rightIsLinear = isLinearGroupKey(right.key);
  if (leftIsLinear !== rightIsLinear) return leftIsLinear ? 1 : -1;
  if (leftIsLinear) return linearGroupOrderIndex(left.key) - linearGroupOrderIndex(right.key);

  if (left.key === CALENDAR_GROUP_KEY && right.key !== CALENDAR_GROUP_KEY) return 1;
  if (right.key === CALENDAR_GROUP_KEY && left.key !== CALENDAR_GROUP_KEY) return -1;

  if (left.key === UNGROUPED_GROUP_KEY && right.key !== UNGROUPED_GROUP_KEY) return 1;
  if (right.key === UNGROUPED_GROUP_KEY && left.key !== UNGROUPED_GROUP_KEY) return -1;

  const leftOrder = orderedGroups.get(left.key);
  const rightOrder = orderedGroups.get(right.key);
  if (leftOrder !== undefined && rightOrder !== undefined) return leftOrder - rightOrder;
  if (leftOrder !== undefined) return -1;
  if (rightOrder !== undefined) return 1;
  return left.label.localeCompare(right.label, undefined, { sensitivity: "base" });
}

function buildGroupDisplayOrder(groups, orderedGroups) {
  const defaultOrder = groups
    .slice()
    .sort((left, right) => defaultGroupComparator(left, right, orderedGroups))
    .map((group) => group.key);

  if (!state.groupOrder.length) {
    state.groupOrder = [...defaultOrder];
    saveGroupOrder();
  }

  let changed = false;
  const known = new Set(state.groupOrder);
  for (const key of defaultOrder) {
    if (!known.has(key)) {
      state.groupOrder.push(key);
      known.add(key);
      changed = true;
    }
  }
  if (changed) {
    saveGroupOrder();
  }

  const present = new Set(defaultOrder);
  const orderedPresent = state.groupOrder.filter((key) => present.has(key));
  for (const key of defaultOrder) {
    if (!orderedPresent.includes(key)) {
      orderedPresent.push(key);
    }
  }
  return orderedPresent;
}

function moveGroupInOrder(draggedKey, targetKey) {
  const dragged = String(draggedKey || "").trim();
  const target = String(targetKey || "").trim();
  if (!dragged || !target || dragged === target) {
    return false;
  }
  // Linear teams reorder among themselves, and so do local folders, but neither crosses
  // the Linear strip: the sticky notes always come first.
  if (isLinearGroupKey(dragged) !== isLinearGroupKey(target)) {
    return false;
  }

  const order = uniqueGroupKeys(state.groupOrder);
  if (!order.includes(dragged)) {
    order.push(dragged);
  }
  if (!order.includes(target)) {
    order.push(target);
  }

  const fromIndex = order.indexOf(dragged);
  const toIndex = order.indexOf(target);
  if (fromIndex < 0 || toIndex < 0) {
    return false;
  }

  order.splice(fromIndex, 1);
  const insertIndex = fromIndex < toIndex ? toIndex - 1 : toIndex;
  order.splice(insertIndex, 0, dragged);

  state.groupOrder = order;
  saveGroupOrder();
  return true;
}

function clearDragIndicators() {
  for (const node of elements.todoList.querySelectorAll(".source-group.is-drop-target, .source-group.is-dragging")) {
    node.classList.remove("is-drop-target");
    node.classList.remove("is-dragging");
  }
}

function setDragOverGroup(groupKey) {
  state.dragOverGroupKey = groupKey;
  clearDragIndicators();
  if (!groupKey) {
    return;
  }
  for (const section of elements.todoList.querySelectorAll(".source-group")) {
    if (section.dataset.groupKey === groupKey) {
      section.classList.add("is-drop-target");
      break;
    }
  }
}

function resetGroupDragState() {
  state.draggedGroupKey = null;
  state.dragOverGroupKey = null;
  clearDragIndicators();
}

function groupByCustomGroup(todos, { includeEmptyGroups = false } = {}) {
  const grouped = new Map();
  const orderedGroups = new Map();
  state.availableGroups.forEach((name, index) => {
    orderedGroups.set(groupKeyFromName(name), index);
  });

  for (const todo of todos) {
    const group = groupForTodo(todo);
    const key = group.key;
    if (!grouped.has(key)) {
      grouped.set(key, {
        key,
        label: group.label,
        items: [],
      });
    }
    grouped.get(key).items.push(todo);
  }

  if (includeEmptyGroups) {
    for (const groupName of state.availableGroups) {
      const key = groupKeyFromName(groupName);
      if (!grouped.has(key)) {
        grouped.set(key, {
          key,
          label: groupName,
          items: [],
        });
      }
    }
  }

  const groupedList = Array.from(grouped.values());
  // Time buckets have one fixed order, so they stay out of the stored, draggable order.
  // Linear team keys (`__linear__:<KEY>`) do go in it, so a team's place survives a resync.
  const displayOrder = buildGroupDisplayOrder(
    groupedList.filter((group) => !isLinearTimeGroupKey(group.key)),
    orderedGroups,
  );
  const displayIndex = new Map(displayOrder.map((key, index) => [key, index]));

  const sorted = groupedList.sort((left, right) => (
    (displayIndex.get(left.key) ?? Number.MAX_SAFE_INTEGER)
    - (displayIndex.get(right.key) ?? Number.MAX_SAFE_INTEGER)
  ));
  // Stored order is one list, so keep the Linear block together below the local folders
  // whatever that list says.
  return [
    ...sorted.filter((group) => !isLinearGroupKey(group.key)),
    ...sorted.filter((group) => isLinearGroupKey(group.key) && !isLinearTimeGroupKey(group.key)),
    ...sorted
      .filter((group) => isLinearTimeGroupKey(group.key))
      .sort((left, right) => linearTimeBucketIndex(left.key) - linearTimeBucketIndex(right.key)),
  ];
}

/**
 * Collapsed groups persist in localStorage, so a reload (or the Linear block coming and
 * going between syncs) keeps them shut. Only collapsed keys are stored, and there are only
 * ever a handful of groups, so nothing is pruned.
 */
function loadCollapsedGroups() {
  state.collapsedGroups = {};
  try {
    const parsed = JSON.parse(window.localStorage.getItem(COLLAPSED_GROUPS_STORAGE_KEY) || "[]");
    if (Array.isArray(parsed)) {
      for (const key of uniqueGroupKeys(parsed)) state.collapsedGroups[key] = true;
    }
  } catch (_error) {
    state.collapsedGroups = {};
  }
}

function setGroupCollapsed(groupKey, collapsed) {
  if (collapsed) {
    state.collapsedGroups[groupKey] = true;
  } else {
    delete state.collapsedGroups[groupKey];
  }
  try {
    window.localStorage.setItem(COLLAPSED_GROUPS_STORAGE_KEY, JSON.stringify(Object.keys(state.collapsedGroups)));
  } catch (_error) {
    // Ignore storage errors in restricted browser contexts.
  }
}

function formatReminderTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function reminderTooltipLines(info) {
  const lines = ["Next reminders"];
  const upcoming = Array.isArray(info.upcoming) ? info.upcoming : [];
  upcoming.slice(0, 3).forEach((moment) => {
    lines.push(`${formatReminderTime(moment.at)} (${moment.label})`);
  });
  return lines;
}

function reminderBadge(todo) {
  const info = todo.reminder_info;
  if (!info) return "";
  const lines = reminderTooltipLines(info);
  // Custom CSS tooltip (shown on hover/focus) — native title tooltips do not
  // reliably render in the overlay window and cannot be styled.
  const body = lines
    .map((line, idx) =>
      `<span class="reminder-tooltip-line${idx === 0 ? " reminder-tooltip-title" : ""}">${escapeHtml(line)}</span>`
    )
    .join("");
  const aria = escapeHtml(lines.join(" · "));
  return `<span class="badge reminder-icon" tabindex="0" role="img" aria-label="${aria}">i<span class="reminder-tooltip" role="tooltip">${body}</span></span>`;
}

/* ── Linear (mirror with a few quick edits) ─────────────
 * Linear issues arrive from the overlay server already mapped to todo-card dicts
 * (`source_type: "linear"`, every local-todo `can_*` false, extra fields under
 * `todo.linear`). See tasks/linear-sync.md (D5-D10). The only writes are the six quick
 * edits further down, and they go through the overlay server, never straight to Linear.
 * Every Linear string is rendered through `textContent` or `escapeHtml`, because it is
 * other people's text.
 *
 * Everything here is switched off unless GET /api/linear/status says `enabled: true`.
 */

const LINEAR_GROUP_KEY_PREFIX = "__linear__:";
const LINEAR_URL_PREFIX = "https://linear.app/";
const LINEAR_SHOW_BACKLOG_STORAGE_KEY = "homeassist.todo.linear.showBacklog";
const LINEAR_FRESHNESS_TICK_MILLISECONDS = 1000;
// One fixed tint for every Linear team, so Linear groups read as one family and never
// pick up a hashed hue that a user folder also has.
const LINEAR_GROUP_TINT = {
  soft: "hsla(234, 62%, 68%, 0.10)",
  accent: "hsla(234, 72%, 74%, 0.62)",
};
// Linear priority numbers: 1 Urgent, 2 High, 3 Medium, 4 Low, 0 none. Only 1 and 2 get a chip.
const LINEAR_PRIORITY_CHIP_CLASS = { 1: "is-urgent", 2: "is-high" };

function isLinearTodo(todo) {
  return (todo.source_type || "").toLowerCase() === "linear";
}

/** Calendar events and Linear issues: owned elsewhere, read-only here, in reserved groups. */
function isExternalTodo(todo) {
  const sourceType = (todo.source_type || "").toLowerCase();
  return sourceType === "calendar" || sourceType === "linear";
}

function isLinearGroupKey(key) {
  return String(key || "").startsWith(LINEAR_GROUP_KEY_PREFIX);
}

function linearTeamKeyFromGroupKey(key) {
  return String(key || "").slice(LINEAR_GROUP_KEY_PREFIX.length);
}

/** The reserved key prefix, and (while Linear is on) a Linear team's name, are not folder names. */
function isReservedLinearGroupName(name) {
  const normalized = normalizeGroupName(name).toLowerCase();
  if (normalized.startsWith(LINEAR_GROUP_KEY_PREFIX)) return true;
  return state.linear.teams.some((team) => String(team.name || "").toLowerCase() === normalized);
}

/** The server can switch the quick edits off (status `can_edit: false`); the cards then read only. */
function linearCanEdit() {
  return Boolean(state.linear.enabled && state.linear.status && state.linear.status.can_edit !== false);
}

function linearGroupOrderIndex(groupKey) {
  return isLinearTimeGroupKey(groupKey) ? linearTimeBucketIndex(groupKey) : linearTeamOrderIndex(groupKey);
}

function linearTeamOrderIndex(groupKey) {
  const teamKey = linearTeamKeyFromGroupKey(groupKey);
  const index = state.linear.teams.findIndex((team) => team.key === teamKey);
  return index >= 0 ? index : Number.MAX_SAFE_INTEGER;
}

function loadLinearShowBacklog() {
  try {
    state.linear.showBacklog = window.localStorage.getItem(LINEAR_SHOW_BACKLOG_STORAGE_KEY) === "1";
  } catch (_error) {
    state.linear.showBacklog = false;
  }
}

function saveLinearShowBacklog() {
  try {
    window.localStorage.setItem(LINEAR_SHOW_BACKLOG_STORAGE_KEY, state.linear.showBacklog ? "1" : "0");
  } catch (_error) {
    // Ignore storage errors in restricted browser contexts.
  }
}

function createElement(tagName, className, text) {
  const node = document.createElement(tagName);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function localDateKey(date) {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

/** Linear due dates are dates, not times, so "overdue" is a plain date comparison. */
function isLinearOverdue(todo) {
  const dueDate = String(todo.due_at || "").slice(0, 10);
  return Boolean(dueDate) && !todo.completed && dueDate < localDateKey(new Date());
}

function formatAge(iso, { compact = false } = {}) {
  const then = new Date(iso);
  if (!iso || Number.isNaN(then.getTime())) return "";
  const seconds = Math.max(0, Math.round((Date.now() - then.getTime()) / 1000));
  if (seconds < 60) return compact ? "now" : `${seconds} s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return compact ? `${minutes}m` : `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return compact ? `${hours}h` : `${hours} h ago`;
  const days = Math.floor(hours / 24);
  return compact ? `${days}d` : `${days} d ago`;
}

function linearFreshnessText() {
  const status = state.linear.status || {};
  const age = formatAge(status.last_synced_at);
  if (status.state === "error") {
    return age ? `sync failing · last good ${age}` : "sync failing · nothing synced yet";
  }
  if (status.state === "syncing" && !age) return "syncing…";
  return age ? `synced ${age}` : "waiting for first sync";
}

function updateLinearFreshness() {
  const label = document.getElementById("linearFreshness");
  if (!label) return;
  label.textContent = linearFreshnessText();
}

function scrollToLinearBlock() {
  const strip = elements.todoList.querySelector(".linear-strip");
  const firstLinearGroup = elements.todoList.querySelector(".source-group.is-linear");
  if (!strip || !firstLinearGroup) return;
  // The strip is sticky, so aim at the first Linear group and leave room for the strip above it.
  const top = firstLinearGroup.getBoundingClientRect().top + window.scrollY - strip.offsetHeight - 16;
  window.scrollTo({ top, behavior: "smooth" });
}

/** The row that opens the Linear block: freshness on the left, backlog switch on the right. */
function buildLinearStrip() {
  const status = state.linear.status || {};
  const strip = createElement("div", `linear-strip${status.state === "error" ? " is-error" : ""}`);
  // The panel hides the status line, so the strip is where a sync error shows: the dot and
  // the text turn red, and the error itself is in the tooltip.
  if (status.state === "error" && status.last_error) {
    strip.title = `Linear sync error: ${status.last_error}`;
  }

  const source = createElement("button", "linear-strip-source");
  source.type = "button";
  source.title = "Jump to Linear issues";
  source.addEventListener("click", scrollToLinearBlock);
  source.appendChild(createElement("span", "linear-strip-dot"));
  source.appendChild(createElement("span", "linear-strip-name", "Linear"));
  source.appendChild(createElement("span", "linear-strip-separator", "·"));
  const freshness = createElement("span", "linear-strip-freshness", linearFreshnessText());
  freshness.id = "linearFreshness";
  source.appendChild(freshness);
  strip.appendChild(source);

  const controls = createElement("div", "linear-strip-controls");
  if (state.currentMode !== "completed") {
    controls.appendChild(buildLinearGroupBySwitch());
  }

  const toggle = createElement("button", `linear-backlog-toggle${state.linear.showBacklog ? " is-active" : ""}`);
  toggle.type = "button";
  toggle.id = "linearBacklogToggle";
  toggle.setAttribute("role", "switch");
  toggle.setAttribute("aria-checked", state.linear.showBacklog ? "true" : "false");
  toggle.title = "Show backlog issues";
  toggle.appendChild(createElement("span", "linear-backlog-label", "Backlog"));
  toggle.appendChild(createElement("span", "linear-switch"));
  toggle.addEventListener("click", () => {
    state.linear.showBacklog = !state.linear.showBacklog;
    saveLinearShowBacklog();
    fullRefresh();
  });
  controls.appendChild(toggle);
  strip.appendChild(controls);
  return strip;
}

/** The "↳" mark, drawn rather than typed: the system font's glyph for it is lopsided at chip size. */
function buildSubIssueIcon() {
  const namespace = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(namespace, "svg");
  icon.setAttribute("class", "linear-parent-icon");
  icon.setAttribute("viewBox", "0 0 10 10");
  icon.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(namespace, "path");
  path.setAttribute("d", "M2 1.5v4.5h6M6 3.8 8.2 6 6 8.2");
  icon.appendChild(path);
  return icon;
}

/** Only ever hands a linear.app URL to the browser. */
function openInLinear(url) {
  const target = String(url || "");
  if (!target.startsWith(LINEAR_URL_PREFIX)) {
    showToast("Blocked a link that does not point at Linear.", { error: true });
    return;
  }
  const panelBridge = window.webkit && window.webkit.messageHandlers
    ? window.webkit.messageHandlers.homeassistPanel
    : null;
  if (panelBridge) {
    panelBridge.postMessage({ action: "open_url", url: target });
  } else {
    window.open(target, "_blank", "noopener");
  }
}

function linearUnseenCount() {
  return state.linear.notifications.filter((item) => !item.seen).length;
}

function renderLinearInboxButton() {
  const unseen = linearUnseenCount();
  elements.linearInboxButton.classList.toggle("hidden", !state.linear.enabled);
  elements.linearInboxButton.classList.toggle("has-unseen", unseen > 0);
  elements.linearInboxCount.classList.toggle("hidden", unseen === 0);
  elements.linearInboxCount.textContent = unseen > 99 ? "99+" : String(unseen);
  elements.linearInboxButton.setAttribute(
    "aria-label",
    unseen ? `Linear inbox, ${unseen} unseen` : "Linear inbox",
  );
}

function renderLinearInbox() {
  const notifications = state.linear.notifications;
  const unseen = linearUnseenCount();
  elements.linearInboxSubtitle.textContent = `${unseen ? `${unseen} unseen` : "All seen"} · never marks read in Linear`;
  elements.linearInboxMarkSeenButton.disabled = unseen === 0;
  elements.linearInboxList.innerHTML = "";

  if (!notifications.length) {
    elements.linearInboxList.appendChild(createElement("p", "source-group-empty", "No Linear notifications."));
    return;
  }

  for (const item of notifications) {
    const row = createElement("button", `linear-inbox-item${item.seen ? "" : " is-unseen"}`);
    row.type = "button";
    row.dataset.notificationId = item.id;

    row.appendChild(createElement("span", "linear-inbox-dot"));

    const main = createElement("span", "linear-inbox-main");
    main.appendChild(createElement("span", "linear-inbox-title", item.title || "Linear notification"));
    const detail = createElement("span", "linear-inbox-detail");
    if (item.identifier) {
      detail.appendChild(createElement("span", "badge linear-id", item.identifier));
    }
    detail.appendChild(createElement("span", "linear-inbox-subtitle", item.subtitle || ""));
    main.appendChild(detail);
    row.appendChild(main);

    row.appendChild(createElement("span", "linear-inbox-time", formatAge(item.created_at, { compact: true })));
    elements.linearInboxList.appendChild(row);
  }
}

function toggleLinearInbox(show) {
  const visible = typeof show === "boolean" ? show : elements.linearInboxPanel.classList.contains("hidden");
  if (visible) {
    toggleAddPanel(false);
    toggleAddGroupPanel(false);
    renderLinearInbox();
  }
  elements.linearInboxPanel.classList.toggle("hidden", !visible);
  updateLinearStripPinned();
  elements.linearInboxButton.classList.toggle("is-active", visible);
  elements.linearInboxButton.setAttribute("aria-expanded", visible ? "true" : "false");
}

/** "Seen" is state the todo app keeps for itself. It is never sent to Linear. */
async function markLinearNotificationsSeen(notificationIds) {
  const ids = new Set(notificationIds);
  if (!ids.size) return;
  for (const item of state.linear.notifications) {
    if (ids.has(item.id)) item.seen = true;
  }
  renderLinearInboxButton();
  renderLinearInbox();
  try {
    await fetchJson("/api/linear/notifications/seen", {
      method: "POST",
      body: JSON.stringify({ ids: Array.from(ids) }),
    });
  } catch (error) {
    showToast(`Couldn't save the seen state. ${error.message}`, { error: true });
  }
}

function handleLinearInboxClick(event) {
  const row = event.target.closest(".linear-inbox-item");
  if (!row) return;
  const item = state.linear.notifications.find((entry) => entry.id === row.dataset.notificationId);
  if (!item) return;
  openInLinear(item.url);
  void markLinearNotificationsSeen([item.id]);
}

/**
 * Asks the server whether Linear is on. Off, or the route failing, means no Linear UI at
 * all and no further /api/linear/* calls until the next refresh asks again: the panel is
 * then exactly the sticky-note panel it was before Linear.
 */
async function refreshLinear() {
  let status = null;
  try {
    status = await fetchJson("/api/linear/status");
  } catch (_error) {
    status = null;
  }
  if (!status || !status.enabled) {
    disableLinear();
    return;
  }
  state.linear.enabled = true;
  state.linear.status = status;
  state.linear.teams = Array.isArray(status.teams) ? status.teams : [];
  startLinearFreshnessTicker();

  try {
    const inbox = await fetchJson("/api/linear/notifications");
    state.linear.notifications = Array.isArray(inbox.notifications) ? inbox.notifications : [];
  } catch (_error) {
    // Keep the last inbox we had; the strip already says whether sync is healthy.
  }
  renderLinearInboxButton();
  if (!elements.linearInboxPanel.classList.contains("hidden")) {
    renderLinearInbox();
  }
}

function disableLinear() {
  state.linear.enabled = false;
  state.linear.status = null;
  state.linear.teams = [];
  state.linear.notifications = [];
  if (state.linear.freshnessTimer) {
    window.clearInterval(state.linear.freshnessTimer);
    state.linear.freshnessTimer = null;
  }
  closeLinearPopover();
  toggleLinearInbox(false);
  renderLinearInboxButton();
}

/**
 * The strip is sticky. While it rides the bottom edge of the panel (Linear is still below
 * the fold) it gets a fade above it, so whatever it floats over does not read as part of it.
 */
function updateLinearStripPinned() {
  const strip = elements.todoList.querySelector(".linear-strip");
  if (!strip) return;
  const rect = strip.getBoundingClientRect();
  const pinnedToBottom = Math.abs(rect.bottom - window.innerHeight) < 1
    && window.scrollY + window.innerHeight < document.documentElement.scrollHeight - 1;
  strip.classList.toggle("is-pinned-bottom", pinnedToBottom);
}

function startLinearFreshnessTicker() {
  if (state.linear.freshnessTimer) {
    window.clearInterval(state.linear.freshnessTimer);
  }
  state.linear.freshnessTimer = window.setInterval(updateLinearFreshness, LINEAR_FRESHNESS_TICK_MILLISECONDS);
}

/* ── Linear cards: time-frame groups (D10), relative due dates (D7), the state-rail card (D9) ── */

const LINEAR_GROUP_BY_STORAGE_KEY = "homeassist.todo.linear.groupBy";
const LINEAR_TIME_GROUP_KEY_PREFIX = `${LINEAR_GROUP_KEY_PREFIX}time:`;
// Whole days from today to the due date. An issue lands in the first bucket whose
// `maxDays` it does not exceed, so each bucket excludes the ones before it.
const LINEAR_TIME_BUCKETS = [
  { id: "overdue", label: "Overdue", maxDays: -1 },
  { id: "today", label: "Today", maxDays: 0 },
  { id: "next3", label: "Next 3 days", maxDays: 3 },
  { id: "next7", label: "Next 7 days", maxDays: 7 },
  { id: "next30", label: "Next 30 days", maxDays: 30 },
  { id: "later", label: "Later", maxDays: Infinity },
  { id: "none", label: "No date", maxDays: null },
];
const LINEAR_STATE_SECTIONS = [
  { rank: 0, label: "In progress" },
  { rank: 1, label: "To do" },
  { rank: 2, label: "Backlog" },
];
// A bucket this big gets state sub-labels, so it reads as a list and not a junk drawer.
const LINEAR_SUBLABEL_MIN_CARDS = 7;
const SVG_NAMESPACE = "http://www.w3.org/2000/svg";

function loadLinearGroupBy() {
  try {
    state.linear.groupBy = window.localStorage.getItem(LINEAR_GROUP_BY_STORAGE_KEY) === "team" ? "team" : "time";
  } catch (_error) {
    state.linear.groupBy = "time";
  }
}

function saveLinearGroupBy() {
  try {
    window.localStorage.setItem(LINEAR_GROUP_BY_STORAGE_KEY, state.linear.groupBy);
  } catch (_error) {
    // Ignore storage errors in restricted browser contexts.
  }
}

/** Closed issues have no "when is it due" question left, so Completed stays grouped by team. */
function linearGroupsByTime() {
  return state.linear.groupBy === "time" && state.currentMode !== "completed";
}

function isLinearTimeGroupKey(key) {
  return String(key || "").startsWith(LINEAR_TIME_GROUP_KEY_PREFIX);
}

/**
 * Whole days from today (local) to a date-only due date. Negative is overdue, null is no
 * date. The "YYYY-MM-DD" string is read as a local calendar date, never through
 * `new Date(string)`, which would take it as UTC midnight and shift it a day west of UTC.
 */
function linearDaysUntilDue(todo) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(todo.due_at || ""));
  if (!match) return null;
  const now = new Date();
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const due = Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return Math.round((due - today) / 86400000);
}

function linearTimeBucket(todo) {
  const days = linearDaysUntilDue(todo);
  if (days === null) return LINEAR_TIME_BUCKETS[LINEAR_TIME_BUCKETS.length - 1];
  return LINEAR_TIME_BUCKETS.find((bucket) => bucket.maxDays !== null && days <= bucket.maxDays);
}

function linearTimeBucketIndex(groupKey) {
  const bucketId = String(groupKey || "").slice(LINEAR_TIME_GROUP_KEY_PREFIX.length);
  return LINEAR_TIME_BUCKETS.findIndex((bucket) => bucket.id === bucketId);
}

function plural(count, word) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

/** "Today", "Tomorrow", "Mon", "in 8 days", "3 weeks overdue". Never a time. */
function formatLinearRelativeDue(todo) {
  const days = linearDaysUntilDue(todo);
  if (days === null) return "";
  if (days < 0) {
    const late = -days;
    if (late < 14) return `${plural(late, "day")} overdue`;
    if (late < 60) return `${plural(Math.floor(late / 7), "week")} overdue`;
    return `${plural(Math.floor(late / 30), "month")} overdue`;
  }
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days < 7) {
    return linearDueDateObject(todo).toLocaleDateString(undefined, { weekday: "short" });
  }
  if (days < 14) return `in ${days} days`;
  if (days < 60) return `in ${plural(Math.floor(days / 7), "week")}`;
  return `in ${plural(Math.floor(days / 30), "month")}`;
}

function linearDueDateObject(todo) {
  const [year, month, day] = String(todo.due_at).slice(0, 10).split("-").map(Number);
  return new Date(year, month - 1, day);
}

function formatLinearAbsoluteDue(todo) {
  if (linearDaysUntilDue(todo) === null) return "";
  const date = linearDueDateObject(todo);
  const options = { weekday: "short", month: "short", day: "numeric" };
  if (date.getFullYear() !== new Date().getFullYear()) options.year = "numeric";
  return date.toLocaleDateString(undefined, options);
}

/** In progress, then to do (and triage), then backlog. */
function linearStateRank(todo) {
  // A card showing "Done · Undo" keeps the place it had, so it does not jump while you read it.
  const held = state.linear.justCompleted.get(todo.id);
  const stateType = held ? held.previousType : (todo.linear || {}).state_type;
  if (stateType === "started") return 0;
  if (stateType === "unstarted" || stateType === "triage") return 1;
  if (stateType === "backlog") return 2;
  return 3;
}

/**
 * State first, always. Inside a time bucket the dates are already close, so priority
 * breaks ties before date. Inside a team group the dates range widely, so date goes first
 * and an overdue issue is never buried under an undated one.
 */
function compareLinearTodos(left, right) {
  const priorityRank = (todo) => (todo.linear || {}).priority || 5;
  const dayRank = (todo) => {
    const days = linearDaysUntilDue(todo);
    return days === null ? Number.MAX_SAFE_INTEGER : days;
  };
  const byPriority = priorityRank(left) - priorityRank(right);
  const byDate = dayRank(left) - dayRank(right);
  return (linearStateRank(left) - linearStateRank(right))
    || (linearGroupsByTime() ? (byPriority || byDate) : (byDate || byPriority))
    || String((left.linear || {}).identifier).localeCompare(
      String((right.linear || {}).identifier), undefined, { numeric: true });
}

/** Teams name their backlog states freely ("Proposed", "Candidate"); the word Backlog always leads. */
function linearStateLabel(info) {
  const name = info.state_name || "";
  if (info.state_type === "backlog" && name.toLowerCase() !== "backlog") {
    return name ? `Backlog · ${name}` : "Backlog";
  }
  return name;
}

function createSvg(className, viewBox, shapes) {
  const svg = document.createElementNS(SVG_NAMESPACE, "svg");
  svg.setAttribute("class", className);
  svg.setAttribute("viewBox", viewBox);
  svg.setAttribute("aria-hidden", "true");
  for (const [tagName, attributes] of shapes) {
    const shape = document.createElementNS(SVG_NAMESPACE, tagName);
    for (const [name, value] of Object.entries(attributes)) {
      shape.setAttribute(name, value);
    }
    svg.appendChild(shape);
  }
  return svg;
}

/** Linear's own state marks: dashed ring = backlog, ring = to do, half disc = in progress, check = done. */
function buildLinearStateIcon(stateType) {
  const ring = { cx: "7", cy: "7", r: "5.25", fill: "none", stroke: "currentColor", "stroke-width": "1.5" };
  let shapes;
  if (stateType === "backlog") {
    shapes = [["circle", { ...ring, "stroke-dasharray": "1.7 2.42", "stroke-linecap": "round" }]];
  } else if (stateType === "started") {
    shapes = [["circle", ring], ["path", { d: "M7 3.6a3.4 3.4 0 0 1 0 6.8Z", fill: "currentColor" }]];
  } else if (stateType === "completed") {
    shapes = [
      ["circle", { cx: "7", cy: "7", r: "6", fill: "currentColor" }],
      ["path", { d: "M4.4 7.2 6.2 9l3.4-3.8", fill: "none", stroke: "#10141b", "stroke-width": "1.5", "stroke-linecap": "round", "stroke-linejoin": "round" }],
    ];
  } else if (stateType === "canceled") {
    shapes = [
      ["circle", { cx: "7", cy: "7", r: "6", fill: "currentColor" }],
      ["path", { d: "M4.9 4.9l4.2 4.2M9.1 4.9 4.9 9.1", fill: "none", stroke: "#10141b", "stroke-width": "1.5", "stroke-linecap": "round" }],
    ];
  } else {
    shapes = [["circle", ring]];
  }
  const icon = createSvg("linear-state-icon", "0 0 14 14", shapes);
  icon.dataset.stateType = stateType || "";
  return icon;
}

function buildLinearDue(todo, className) {
  const relative = formatLinearRelativeDue(todo);
  if (!relative) return null;
  const overdue = isLinearOverdue(todo);
  const due = createElement("span", `${className}${overdue ? " is-overdue" : ""}`);
  due.title = `Due ${formatLinearAbsoluteDue(todo)}`;
  due.appendChild(createSvg("linear-due-icon", "0 0 12 12", [
    ["rect", { x: "1.5", y: "2.5", width: "9", height: "8", rx: "1.8" }],
    ["path", { d: "M1.5 5.2h9M4 1.3v2.2M8 1.3v2.2" }],
  ]));
  due.appendChild(createElement("span", "", relative));
  return due;
}

/** One line of prose from the plain-text description, for the collapsed card. */
function linearExcerpt(todo) {
  // Headings and list items have no closing punctuation; a separator keeps
  // "Goals" + "Outline the plan" from reading as one sentence.
  const lines = String(todo.details || "")
    .split("\n")
    .map((line) => line.replace(/^\s*•\s*/, "").replace(/\s+/g, " ").trim())
    .filter(Boolean);
  return lines.reduce((text, line) => {
    if (!text) return line;
    return /[.!?:;…]$/.test(text) ? `${text} ${line}` : `${text} · ${line}`;
  }, "");
}

function isLinearCardExpanded(todo) {
  return state.linear.expandedIds.has(todo.id);
}

/** Muted one-line meta: state word, id, team, priority, parent, project, someone else's name. */
function buildLinearMetaLine(todo) {
  const info = todo.linear || {};
  const editable = linearCanEdit();
  const line = createElement("div", "linear-meta");
  const parts = [];

  // The state word. Backlog always reads "BACKLOG"; a team's own name for it ("Proposed")
  // is in the tooltip, the state menu and the expanded card, which keeps this to one line.
  let stateWord;
  if (info.state_type === "backlog") {
    stateWord = createElement("span", "linear-backlog-tag", "Backlog");
  } else {
    stateWord = createElement("span", "", info.state_name || "No state");
  }
  const statePart = editable
    ? buildLinearControl("state", todo, [stateWord], "linear-meta-state")
    : createElement("span", "linear-meta-state");
  if (!editable) statePart.appendChild(stateWord);
  statePart.dataset.stateType = info.state_type || "";
  statePart.title = editable ? `${linearStateLabel(info)}. Click to change state.` : linearStateLabel(info);
  parts.push(statePart);

  if (info.identifier) parts.push(createElement("span", "linear-meta-id", info.identifier));
  if (linearGroupsByTime() && info.team_name) parts.push(createElement("span", "", info.team_name));

  const priorityClass = LINEAR_PRIORITY_CHIP_CLASS[info.priority];
  if (priorityClass) {
    const priorityWord = createElement("span", "", info.priority_label);
    const priorityPart = editable
      ? buildLinearControl("priority", todo, [priorityWord], `linear-meta-priority ${priorityClass}`)
      : createElement("span", `linear-meta-priority ${priorityClass}`, info.priority_label);
    parts.push(priorityPart);
  }

  if (info.parent_identifier) {
    const parent = createElement("span", "linear-meta-parent");
    parent.title = `Sub-issue of ${info.parent_identifier}`;
    parent.appendChild(buildSubIssueIcon());
    parent.appendChild(createElement("span", "", info.parent_identifier));
    parts.push(parent);
  }

  const projectName = String(info.project_name || "").trim();
  if (projectName && projectName.toLowerCase() !== String(info.team_name || "").toLowerCase()) {
    parts.push(createElement("span", "", projectName));
  }
  // Mine and unassigned are the default view, so only somebody else's name is news.
  if (!info.assignee_is_me && info.assignee_name) parts.push(createElement("span", "", info.assignee_name));

  // The "·" between items is drawn in CSS, so a wrapped line never starts or ends with one.
  for (const part of parts) {
    part.classList.add("linear-meta-item");
    line.appendChild(part);
  }
  return line;
}

/** The expanded body: full description excerpt as plain text, then every field spelled out. */
function buildLinearCardDetails(todo) {
  const info = todo.linear || {};
  const editable = linearCanEdit();
  const body = createElement("div", "linear-details");

  const description = String(todo.details || "").trim();
  body.appendChild(createElement(
    "p",
    `linear-description${description ? "" : " is-empty"}`,
    description || "No description in Linear.",
  ));
  if (todo.details_truncated) {
    body.appendChild(createElement("p", "linear-description-more", "The description continues in Linear."));
  }

  const fields = createElement("dl", "linear-fields");
  const addField = (label, value) => {
    if (!value) return;
    fields.appendChild(createElement("dt", "", label));
    const cell = document.createElement("dd");
    if (typeof value === "string") {
      cell.textContent = value;
    } else {
      cell.appendChild(value);
    }
    fields.appendChild(cell);
  };
  const relativeDue = formatLinearRelativeDue(todo);
  const dueText = relativeDue ? `${formatLinearAbsoluteDue(todo)} (${relativeDue})` : "No due date";
  const priorityText = info.priority ? info.priority_label : "No priority";
  const assigneeText = info.assignee_is_me ? "Me" : (info.assignee_name || "Unassigned");

  if (editable) {
    const stateValue = [buildLinearStateIcon(info.state_type), createElement("span", "", linearStateLabel(info))];
    addField("State", buildLinearControl("state", todo, stateValue));
    const dueControl = buildLinearControl("due", todo, [createElement("span", "", dueText)]);
    if (isLinearOverdue(todo)) dueControl.classList.add("is-overdue");
    addField("Due", dueControl);
    addField("Priority", buildLinearControl(
      "priority", todo, [buildLinearPriorityIcon(info.priority), createElement("span", "", priorityText)]));
  } else {
    addField("State", linearStateLabel(info));
    addField("Due", dueText);
    addField("Priority", info.priority ? info.priority_label : "None");
  }
  addField("Issue", `${info.identifier} in ${info.team_name}`);
  addField("Project", info.project_name);
  addField("Parent", info.parent_identifier);

  if (editable) {
    const assignee = createElement("span", "linear-assignee");
    assignee.appendChild(createElement("span", "", assigneeText));
    const toggle = createElement(
      "button",
      `linear-assign-button${isLinearEditPending(todo.id, "assignee") ? " is-pending" : ""}`,
      info.assignee_is_me ? "Unassign" : "Assign to me",
    );
    toggle.type = "button";
    toggle.dataset.action = "linear-assign";
    toggle.dataset.todoId = todo.id;
    assignee.appendChild(toggle);
    addField("Assignee", assignee);
  } else {
    addField("Assignee", assigneeText);
  }
  body.appendChild(fields);
  return body;
}

function buildLinearOpenButton(todo, { compact = false } = {}) {
  const button = createElement(
    "button",
    compact ? "linear-open-link" : "badge info-badge linear-open-button",
    compact ? "Open ↗" : "Open in Linear ↗",
  );
  button.type = "button";
  button.title = "Open in Linear";
  button.dataset.action = "open-linear";
  button.dataset.todoId = todo.id;
  return button;
}

function createLinearCardShell(todo) {
  const info = todo.linear || {};
  const expanded = isLinearCardExpanded(todo);
  const card = createElement(
    "article",
    `todo-card is-linear linear-card-c${info.state_type === "backlog" ? " is-backlog" : ""}${expanded ? " is-expanded" : ""}`,
  );
  // The whole card toggles the details. The Open button sits nearer the click and wins.
  card.dataset.action = "toggle-linear";
  card.dataset.todoId = todo.id;
  card.setAttribute("aria-expanded", expanded ? "true" : "false");
  return card;
}

/**
 * The state-rail card (D9): two scanning columns. The state icon
 * leads every card and the due date ends the first line, so "is it live" reads down the
 * left edge and "when" reads down the right.
 *
 * When editing is on, the same four things you read are the things you click: the icon
 * completes, the state word, the date and the priority open a menu. No extra buttons.
 */
function buildLinearCardRail(todo) {
  const info = todo.linear || {};
  const editable = linearCanEdit();
  if (editable && state.linear.justCompleted.has(todo.id)) {
    return buildLinearCompletedCard(todo);
  }

  const expanded = isLinearCardExpanded(todo);
  const card = createLinearCardShell(todo);
  if (editable) card.classList.add("is-editable");
  if (state.linear.highlightId === todo.id) card.classList.add("is-moved");

  const head = createElement("div", "linear-c-head");
  // A closed issue has nothing to complete; its state menu is the way back.
  const completable = editable && !isLinearClosedType(info.state_type);
  head.appendChild(completable ? buildLinearCompleteButton(todo) : buildLinearStateIcon(info.state_type));

  const title = createElement("h3", "todo-title", todo.title || "Untitled issue");
  if (editable && expanded) {
    title.classList.add("is-editable");
    title.dataset.action = "linear-edit-title";
    title.dataset.todoId = todo.id;
    title.title = "Click to edit the title";
    if (isLinearEditPending(todo.id, "title")) title.classList.add("is-pending");
  }
  head.appendChild(title);

  const due = buildLinearDue(todo, "linear-due");
  if (due && editable) {
    const dueControl = buildLinearControl("due", todo, Array.from(due.childNodes), due.className);
    dueControl.title = `${due.title}. Click to change.`;
    head.appendChild(dueControl);
  } else if (due) {
    head.appendChild(due);
  }
  card.appendChild(head);

  const excerpt = linearExcerpt(todo);
  if (expanded) {
    card.appendChild(buildLinearCardDetails(todo));
  } else if (excerpt) {
    card.appendChild(createElement("p", "linear-excerpt", excerpt));
  }

  // Expanded, the field list above already says everything the meta line does.
  const foot = createElement("div", "linear-c-foot");
  foot.appendChild(expanded ? createElement("span", "linear-collapse-hint", "Click the card to collapse") : buildLinearMetaLine(todo));
  const actions = createElement("div", "linear-c-actions");
  if (editable && !due && !expanded) {
    // No date yet: the way to add one stays out of sight until the card is hovered.
    const addDate = buildLinearControl("due", todo, [createElement("span", "", "Add date")], "linear-add-date");
    addDate.title = "Set a due date";
    actions.appendChild(addDate);
  }
  actions.appendChild(buildLinearOpenButton(todo, { compact: !expanded }));
  foot.appendChild(actions);
  card.appendChild(foot);
  return card;
}

/* ── Linear quick edits (D5) ─────────────────────────────────────────────────────────
 * Complete, state, due date, priority, title, assign to me. Nothing else: this is a
 * sticky-note panel, not a Linear client. Every edit is optimistic. The card changes at
 * once, the control that was used pulses while the write is in flight, and a failed write
 * puts the old value back and says so in a toast.
 *
 * The write goes to the overlay server (`PATCH /api/linear/issues/<issue uuid>`), which
 * owns the allowlist and the Linear call. The browser never talks to Linear.
 */

const LINEAR_UNDO_MILLISECONDS = 5000;
const LINEAR_HIGHLIGHT_MILLISECONDS = 1800;
const TOAST_MILLISECONDS = 6000;
const LINEAR_PRIORITIES = [
  { value: 1, label: "Urgent" },
  { value: 2, label: "High" },
  { value: 3, label: "Medium" },
  { value: 4, label: "Low" },
  { value: 0, label: "No priority" },
];
// Menu order for a team's workflow states. "duplicate" is left out: it needs a target issue.
const LINEAR_STATE_TYPE_ORDER = [
  { type: "triage", label: "Triage" },
  { type: "backlog", label: "Backlog" },
  { type: "unstarted", label: "Todo" },
  { type: "started", label: "In Progress" },
  { type: "completed", label: "Done" },
  { type: "canceled", label: "Canceled" },
];
const LINEAR_EDIT_FIELD_NAMES = {
  state: "state",
  due_date: "due date",
  priority: "priority",
  title: "title",
  assignee: "assignee",
};
// Which in-flight field makes which control pulse.
const LINEAR_CONTROL_FIELDS = { state: "state", due: "due_date", priority: "priority" };

function findLinearTodo(todoId) {
  return state.currentTodos.find((item) => item.id === todoId) || null;
}

function linearTeamStates(todo) {
  const team = state.linear.teams.find((entry) => entry.key === (todo.linear || {}).team_key);
  return team && Array.isArray(team.states) ? team.states : [];
}

function isLinearClosedType(stateType) {
  return stateType === "completed" || stateType === "canceled";
}

function isLinearEditPending(todoId, field) {
  return (state.linear.pendingEdits.get(todoId) || []).some((changes) => field in changes);
}

/** A trigger that looks like the text it replaces and opens a menu. */
function buildLinearControl(kind, todo, children, className) {
  const control = createElement("button", `linear-control${className ? ` ${className}` : ""}`);
  control.type = "button";
  control.dataset.action = "linear-control";
  control.dataset.control = kind;
  control.dataset.todoId = todo.id;
  control.setAttribute("aria-haspopup", "menu");
  for (const child of children) control.appendChild(child);
  control.appendChild(createSvg("linear-control-caret", "0 0 8 8", [["path", { d: "M1.5 3 4 5.5 6.5 3" }]]));
  if (isLinearEditPending(todo.id, LINEAR_CONTROL_FIELDS[kind])) control.classList.add("is-pending");
  return control;
}

/** The state icon doubles as the complete button, the way the checkbox does on a paper list. */
function buildLinearCompleteButton(todo) {
  const info = todo.linear || {};
  const button = createElement("button", "linear-complete-button");
  button.type = "button";
  button.dataset.action = "linear-complete";
  button.dataset.todoId = todo.id;
  button.title = "Mark done";
  button.setAttribute("aria-label", `Mark ${info.identifier} done`);
  button.appendChild(buildLinearStateIcon(info.state_type));
  button.appendChild(createSvg("linear-complete-check", "0 0 14 14", [
    ["circle", { cx: "7", cy: "7", r: "5.25" }],
    ["path", { d: "M4.6 7.2 6.3 8.9l3.2-3.6" }],
  ]));
  return button;
}

/** What a card looks like for the few seconds after it is completed: "Done · Undo". */
function buildLinearCompletedCard(todo) {
  const info = todo.linear || {};
  const held = state.linear.justCompleted.get(todo.id);
  const card = createElement("article", "todo-card is-linear linear-card-c is-just-completed");
  card.dataset.todoId = todo.id;
  card.dataset.action = "linear-noop";

  const head = createElement("div", "linear-c-head");
  head.appendChild(buildLinearStateIcon(info.state_type));
  head.appendChild(createElement("h3", "todo-title", todo.title || "Untitled issue"));
  const result = createElement("span", "linear-done");
  result.appendChild(createElement("span", "linear-done-word", held.label));
  result.appendChild(createElement("span", "linear-done-separator", "·"));
  const undo = createElement("button", "linear-undo-button", "Undo");
  undo.type = "button";
  undo.dataset.action = "linear-undo";
  undo.dataset.todoId = todo.id;
  result.appendChild(undo);
  head.appendChild(result);
  card.appendChild(head);
  return card;
}

/** Linear's priority marks: an exclamation block, then three, two and one bars, then dashes. */
function buildLinearPriorityIcon(priority) {
  let shapes;
  if (priority === 1) {
    shapes = [
      ["rect", { x: "1", y: "1", width: "12", height: "12", rx: "3", fill: "currentColor" }],
      ["path", { d: "M7 3.8v3.9M7 9.9v.3", stroke: "#10141b", "stroke-width": "1.7", "stroke-linecap": "round", fill: "none" }],
    ];
  } else if (priority >= 2 && priority <= 4) {
    const filledBars = 5 - priority;
    shapes = [[1.5, 5], [5.5, 8], [9.5, 11]].map(([x, height], index) => ["rect", {
      x: String(x), y: String(12.5 - height), width: "3", height: String(height), rx: "1",
      fill: "currentColor", opacity: index < filledBars ? "1" : "0.28",
    }]);
  } else {
    shapes = [2, 6, 10].map((x) => ["rect", { x: String(x), y: "6.25", width: "2.4", height: "1.5", rx: "0.75", fill: "currentColor", opacity: "0.7" }]);
  }
  const icon = createSvg("linear-priority-icon", "0 0 14 14", shapes);
  icon.dataset.priority = String(priority || 0);
  return icon;
}

// ── Popover: one floating menu at a time, kept inside the panel ──

let linearPopover = null;

function closeLinearPopover({ restoreFocus = false } = {}) {
  if (!linearPopover) return;
  const { element, trigger } = linearPopover;
  linearPopover = null;
  element.remove();
  state.isEditing = false;
  if (trigger.isConnected) {
    trigger.classList.remove("is-open");
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus();
  }
}

function openLinearPopover(trigger, element) {
  closeLinearPopover();
  element.classList.add("linear-popover");
  document.body.appendChild(element);
  trigger.classList.add("is-open");
  trigger.setAttribute("aria-expanded", "true");
  linearPopover = { element, trigger };
  // The 30 s poll re-renders the list, which would pull the menu out from under the pointer.
  state.isEditing = true;

  // Open downward when it fits, upward when that side has more room, and scroll inside
  // whichever side was picked. Never wider than the panel.
  const EDGE = 8;
  const GAP = 5;
  const rect = trigger.getBoundingClientRect();
  const below = window.innerHeight - rect.bottom - GAP - EDGE;
  const above = rect.top - GAP - EDGE;
  const height = element.offsetHeight;
  const openUp = height > below && above > below;
  element.style.maxHeight = `${Math.max(120, Math.floor(openUp ? above : below))}px`;
  const shownHeight = Math.min(height, Math.max(120, openUp ? above : below));
  const top = openUp ? rect.top - GAP - shownHeight : rect.bottom + GAP;
  const left = Math.min(Math.max(EDGE, rect.left - 8), window.innerWidth - element.offsetWidth - EDGE);
  element.style.top = `${Math.round(top + window.scrollY)}px`;
  element.style.left = `${Math.round(left + window.scrollX)}px`;
  element.dataset.placement = openUp ? "above" : "below";

  const first = element.querySelector(".linear-menu-item.is-selected") || element.querySelector(".linear-menu-item");
  if (first) first.focus({ preventScroll: true });
}

function handleLinearPopoverKeydown(event) {
  if (!linearPopover) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeLinearPopover({ restoreFocus: true });
    return;
  }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  if (event.target instanceof HTMLInputElement) return;
  const items = Array.from(linearPopover.element.querySelectorAll(".linear-menu-item"));
  if (!items.length) return;
  event.preventDefault();
  const current = items.indexOf(document.activeElement);
  let next = event.key === "ArrowDown" ? current + 1 : current - 1;
  if (event.key === "Home") next = 0;
  if (event.key === "End") next = items.length - 1;
  items[(next + items.length) % items.length].focus();
}

function handleLinearPopoverPointerDown(event) {
  if (!linearPopover) return;
  if (linearPopover.element.contains(event.target) || linearPopover.trigger.contains(event.target)) return;
  closeLinearPopover();
}

function buildLinearMenuItem({ icon, label, hint, selected, danger, onPick }) {
  const item = createElement("button", `linear-menu-item${selected ? " is-selected" : ""}${danger ? " is-danger" : ""}`);
  item.type = "button";
  item.setAttribute("role", "menuitemradio");
  item.setAttribute("aria-checked", selected ? "true" : "false");
  if (icon) item.appendChild(icon);
  item.appendChild(createElement("span", "linear-menu-label", label));
  if (hint) item.appendChild(createElement("span", "linear-menu-hint", hint));
  if (selected) item.appendChild(createSvg("linear-menu-check", "0 0 12 12", [["path", { d: "M2.5 6.3 5 8.8l4.5-5.3" }]]));
  item.addEventListener("click", onPick);
  return item;
}

function buildLinearStateMenu(todo) {
  const info = todo.linear || {};
  const menu = createElement("div", "linear-menu linear-state-menu");
  menu.setAttribute("role", "menu");
  menu.setAttribute("aria-label", `State of ${info.identifier}`);
  const states = linearTeamStates(todo);
  for (const group of LINEAR_STATE_TYPE_ORDER) {
    const members = states
      .filter((entry) => entry.type === group.type)
      .sort((left, right) => left.position - right.position);
    if (!members.length) continue;
    menu.appendChild(createElement("div", "linear-menu-heading", group.label));
    for (const entry of members) {
      menu.appendChild(buildLinearMenuItem({
        icon: buildLinearStateIcon(entry.type),
        label: entry.name,
        selected: entry.id === info.state_id,
        onPick: () => {
          if (entry.id === info.state_id) {
            closeLinearPopover({ restoreFocus: true });
          } else if (isLinearClosedType(entry.type)) {
            void completeLinearIssue(todo.id, entry.id);
          } else {
            void updateLinearIssue(todo.id, { state: entry.id });
          }
        },
      }));
    }
  }
  return menu;
}

function linearDateKeyFromOffset(days) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return localDateKey(date);
}

function buildLinearDueMenu(todo) {
  const info = todo.linear || {};
  const current = String(todo.due_at || "").slice(0, 10);
  const menu = createElement("div", "linear-menu linear-due-menu");
  menu.setAttribute("role", "menu");
  menu.setAttribute("aria-label", `Due date of ${info.identifier}`);

  // "Next week" is the coming Monday, a full week away when today is Monday.
  const daysToMonday = ((8 - new Date().getDay()) % 7) || 7;
  // Listed soonest first, and a pick that lands on a date already listed is dropped
  // (on a Sunday, "Next week" is the same day as "Tomorrow").
  const picks = [["Today", 0], ["Tomorrow", 1], ["In 3 days", 3], ["Next week", daysToMonday], ["In 30 days", 30]]
    .sort((left, right) => left[1] - right[1])
    .filter(([, offset], index, sorted) => sorted.findIndex((entry) => entry[1] === offset) === index);
  for (const [label, offset] of picks) {
    const dateKey = linearDateKeyFromOffset(offset);
    const [year, month, day] = dateKey.split("-").map(Number);
    const hint = new Date(year, month - 1, day).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
    menu.appendChild(buildLinearMenuItem({
      label,
      hint,
      selected: dateKey === current,
      onPick: () => void updateLinearIssue(todo.id, { due_date: dateKey }),
    }));
  }

  menu.appendChild(createElement("div", "linear-menu-divider"));
  const other = createElement("label", "linear-menu-date");
  other.appendChild(createElement("span", "", "Other date"));
  const input = document.createElement("input");
  input.type = "date";
  input.value = current;
  input.addEventListener("change", () => {
    if (input.value && input.value !== current) void updateLinearIssue(todo.id, { due_date: input.value });
  });
  other.appendChild(input);
  menu.appendChild(other);

  if (current) {
    menu.appendChild(createElement("div", "linear-menu-divider"));
    menu.appendChild(buildLinearMenuItem({
      label: "Clear due date",
      danger: true,
      onPick: () => void updateLinearIssue(todo.id, { due_date: null }),
    }));
  }
  return menu;
}

function buildLinearPriorityMenu(todo) {
  const info = todo.linear || {};
  const menu = createElement("div", "linear-menu linear-priority-menu");
  menu.setAttribute("role", "menu");
  menu.setAttribute("aria-label", `Priority of ${info.identifier}`);
  for (const priority of LINEAR_PRIORITIES) {
    menu.appendChild(buildLinearMenuItem({
      icon: buildLinearPriorityIcon(priority.value),
      label: priority.label,
      selected: priority.value === (info.priority || 0),
      onPick: () => {
        if (priority.value === (info.priority || 0)) {
          closeLinearPopover({ restoreFocus: true });
        } else {
          void updateLinearIssue(todo.id, { priority: priority.value });
        }
      },
    }));
  }
  return menu;
}

function openLinearControl(control) {
  if (linearPopover && linearPopover.trigger === control) {
    closeLinearPopover({ restoreFocus: true });
    return;
  }
  const todo = findLinearTodo(control.dataset.todoId);
  if (!todo) return;
  const builders = { state: buildLinearStateMenu, due: buildLinearDueMenu, priority: buildLinearPriorityMenu };
  const build = builders[control.dataset.control];
  if (build) openLinearPopover(control, build(todo));
}

// ── Optimistic writes ──

/** Applies an edit to a card dict in place, the way the server's answer will. */
function applyLinearChanges(todo, changes) {
  const info = todo.linear;
  if ("state" in changes) {
    const next = linearTeamStates(todo).find((entry) => entry.id === changes.state);
    if (next) {
      info.state_id = next.id;
      info.state_name = next.name;
      info.state_type = next.type;
      todo.completed = isLinearClosedType(next.type);
    }
  }
  if ("due_date" in changes) {
    todo.due_at = changes.due_date || null;
    todo.due_display = changes.due_date || null;
  }
  if ("priority" in changes) {
    info.priority = changes.priority;
    info.priority_label = (LINEAR_PRIORITIES.find((entry) => entry.value === changes.priority) || {}).label || "No priority";
  }
  if ("title" in changes) todo.title = changes.title;
  if ("assignee" in changes) {
    info.assignee_is_me = changes.assignee === "me";
    info.assignee_name = null;
  }
}

/** The inverse of an edit: the same fields, with the values the card has right now. */
function captureLinearFields(todo, changes) {
  const info = todo.linear;
  const previous = {};
  if ("state" in changes) previous.state = info.state_id;
  if ("due_date" in changes) previous.due_date = String(todo.due_at || "").slice(0, 10) || null;
  if ("priority" in changes) previous.priority = info.priority || 0;
  if ("title" in changes) previous.title = todo.title;
  if ("assignee" in changes) previous.assignee = info.assignee_is_me ? "me" : null;
  return previous;
}

/**
 * A poll can land while a write is in flight, or while a completed card is still showing
 * "Done · Undo". The server's list is then one step behind what the user just did, so the
 * in-flight edits are laid back over it, and the held card is kept, before it is drawn.
 */
function applyPendingLinearEdits(todos) {
  for (const [todoId, edits] of state.linear.pendingEdits) {
    const todo = todos.find((item) => item.id === todoId);
    if (todo) edits.forEach((changes) => applyLinearChanges(todo, changes));
  }
  for (const todoId of state.linear.justCompleted.keys()) {
    if (!todos.some((item) => item.id === todoId)) {
      const held = findLinearTodo(todoId);
      if (held) todos.push(held);
    }
  }
  return todos;
}

async function updateLinearIssue(todoId, changes) {
  const todo = findLinearTodo(todoId);
  if (!todo) return false;
  closeLinearPopover();

  const previous = captureLinearFields(todo, changes);
  applyLinearChanges(todo, changes);
  const inFlight = state.linear.pendingEdits.get(todoId) || [];
  inFlight.push(changes);
  state.linear.pendingEdits.set(todoId, inFlight);
  if ("due_date" in changes || "state" in changes) flagLinearCardMoved(todoId);
  renderTodos(state.currentTodos);

  const settle = () => {
    const remaining = (state.linear.pendingEdits.get(todoId) || []).filter((entry) => entry !== changes);
    if (remaining.length) {
      state.linear.pendingEdits.set(todoId, remaining);
    } else {
      state.linear.pendingEdits.delete(todoId);
    }
  };

  try {
    const payload = await fetchJson(`/api/linear/issues/${encodeURIComponent(todo.linear.issue_id)}`, {
      method: "PATCH",
      body: JSON.stringify(changes),
    });
    settle();
    // Take the server's copy only when nothing else is in flight for this card, so a
    // slower, earlier answer cannot overwrite a later edit.
    if (payload.todo && !state.linear.pendingEdits.has(todoId)) {
      const index = state.currentTodos.findIndex((item) => item.id === todoId);
      if (index >= 0) state.currentTodos[index] = payload.todo;
    }
    renderTodos(state.currentTodos);
    void refreshSummary().catch(() => {});
    return true;
  } catch (error) {
    settle();
    const current = findLinearTodo(todoId);
    if (current) applyLinearChanges(current, previous);
    releaseLinearCompletedCard(todoId);
    renderTodos(state.currentTodos);
    const fields = Object.keys(changes).map((field) => LINEAR_EDIT_FIELD_NAMES[field] || field).join(" and ");
    showToast(`Couldn't change the ${fields} of ${todo.linear.identifier}. ${error.message} It's back as it was.`, { error: true });
    return false;
  }
}

function flagLinearCardMoved(todoId) {
  state.linear.highlightId = todoId;
  window.setTimeout(() => {
    if (state.linear.highlightId !== todoId) return;
    state.linear.highlightId = null;
    const card = elements.todoList.querySelector(".todo-card.is-moved");
    if (card) card.classList.remove("is-moved");
  }, LINEAR_HIGHLIGHT_MILLISECONDS);
}

function releaseLinearCompletedCard(todoId) {
  const held = state.linear.justCompleted.get(todoId);
  if (!held) return;
  window.clearTimeout(held.timer);
  state.linear.justCompleted.delete(todoId);
}

/**
 * One click on the state icon. The issue moves to its team's first completed state, the
 * card shows "Done · Undo" for a few seconds, then leaves the Open view.
 */
async function completeLinearIssue(todoId, targetStateId) {
  const todo = findLinearTodo(todoId);
  if (!todo || state.linear.justCompleted.has(todoId)) return;
  const states = linearTeamStates(todo);
  const target = targetStateId
    ? states.find((entry) => entry.id === targetStateId)
    : states.filter((entry) => entry.type === "completed").sort((left, right) => left.position - right.position)[0];
  if (!target) {
    showToast(`${todo.linear.team_name} has no completed state to move this to.`, { error: true });
    return;
  }

  state.linear.expandedIds.delete(todoId);
  state.linear.justCompleted.set(todoId, {
    previousStateId: todo.linear.state_id,
    previousType: todo.linear.state_type,
    label: target.name,
    timer: window.setTimeout(() => {
      state.linear.justCompleted.delete(todoId);
      if (state.currentMode !== "completed") {
        state.currentTodos = state.currentTodos.filter((item) => item.id !== todoId);
      }
      renderTodos(state.currentTodos);
    }, LINEAR_UNDO_MILLISECONDS),
  });
  await updateLinearIssue(todoId, { state: target.id });
}

async function undoLinearComplete(todoId) {
  const held = state.linear.justCompleted.get(todoId);
  if (!held) return;
  releaseLinearCompletedCard(todoId);
  await updateLinearIssue(todoId, { state: held.previousStateId });
}

function startLinearTitleEdit(todoId, heading) {
  const todo = findLinearTodo(todoId);
  if (!todo || heading.tagName !== "H3") return;
  const input = createElement("textarea", "linear-title-input");
  input.value = todo.title || "";
  input.rows = 1;
  input.maxLength = 255;
  input.dataset.action = "linear-noop";
  input.dataset.todoId = todoId;
  input.setAttribute("aria-label", `Title of ${todo.linear.identifier}`);
  heading.replaceWith(input);
  const fit = () => {
    input.style.height = "auto";
    input.style.height = `${input.scrollHeight}px`;
  };
  fit();
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
  state.isEditing = true;

  let finished = false;
  const finish = (save) => {
    if (finished) return;
    finished = true;
    state.isEditing = false;
    const value = input.value.replace(/\s+/g, " ").trim();
    if (save && value && value !== todo.title) {
      void updateLinearIssue(todoId, { title: value });
    } else {
      renderTodos(state.currentTodos);
    }
  };
  input.addEventListener("input", fit);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      finish(true);
    } else if (event.key === "Escape") {
      event.preventDefault();
      finish(false);
    }
  });
  input.addEventListener("blur", () => finish(true));
}

/** Clicks on Linear cards. Returns true when the click was one of these and is dealt with. */
function handleLinearAction(action, todoId, target) {
  if (!action.startsWith("linear-")) return false;
  if (action === "linear-control") {
    openLinearControl(target);
  } else if (action === "linear-complete") {
    void completeLinearIssue(todoId);
  } else if (action === "linear-undo") {
    void undoLinearComplete(todoId);
  } else if (action === "linear-edit-title") {
    startLinearTitleEdit(todoId, target);
  } else if (action === "linear-assign") {
    const todo = findLinearTodo(todoId);
    if (todo) void updateLinearIssue(todoId, { assignee: todo.linear.assignee_is_me ? null : "me" });
  }
  return true;
}

let toastTimer = null;

function showToast(message, { error = false } = {}) {
  let toast = document.getElementById("toast");
  if (!toast) {
    toast = createElement("div", "toast");
    toast.id = "toast";
    document.body.appendChild(toast);
  }
  toast.className = `toast${error ? " is-error" : ""}`;
  toast.setAttribute("role", error ? "alert" : "status");
  toast.textContent = message;
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.remove(), TOAST_MILLISECONDS);
}

function buildLinearCard(todo) {
  return buildLinearCardRail(todo);
}

function toggleLinearCard(todoId, card) {
  // Dragging to select text inside a card is not a click on it.
  if (String(window.getSelection ? window.getSelection() : "").trim()) return;
  const todo = state.currentTodos.find((item) => item.id === todoId);
  if (!todo) return;
  if (state.linear.expandedIds.has(todoId)) {
    state.linear.expandedIds.delete(todoId);
  } else {
    state.linear.expandedIds.add(todoId);
  }
  card.replaceWith(buildLinearCard(todo));
}

/** What a Linear group header shows after its name: the team key, or how much of it is live. */
function linearGroupHeaderExtras(group) {
  if (!isLinearGroupKey(group.key)) return "";
  if (!isLinearTimeGroupKey(group.key)) {
    return `<span class="linear-team-key">${escapeHtml(linearTeamKeyFromGroupKey(group.key))}</span>`;
  }
  const inProgress = group.items.filter((todo) => linearStateRank(todo) === 0).length;
  const backlog = group.items.filter((todo) => linearStateRank(todo) === 2).length;
  const hints = [];
  // Only "No date" needs it: there the date says nothing about what is live.
  if (inProgress && group.key === `${LINEAR_TIME_GROUP_KEY_PREFIX}none`) hints.push(`${inProgress} in progress`);
  if (backlog) hints.push(`${backlog} backlog`);
  return hints.length ? `<span class="linear-group-hint">${escapeHtml(hints.join(" · "))}</span>` : "";
}

function appendGroupCards(list, group) {
  const isLinearGroup = isLinearGroupKey(group.key);
  if (!isLinearGroup) {
    for (const todo of group.items) {
      list.appendChild(buildTodoCard(todo));
    }
    return;
  }

  const sorted = group.items.slice().sort(compareLinearTodos);
  const useSublabels = sorted.length >= LINEAR_SUBLABEL_MIN_CARDS;
  let currentRank = null;
  for (const todo of sorted) {
    const rank = linearStateRank(todo);
    if (useSublabels && rank !== currentRank) {
      const section = LINEAR_STATE_SECTIONS.find((entry) => entry.rank === rank);
      if (section) {
        const count = sorted.filter((item) => linearStateRank(item) === rank).length;
        const sublabel = createElement("div", "linear-sublabel");
        sublabel.dataset.stateRank = String(rank);
        sublabel.appendChild(createElement("span", "linear-sublabel-name", section.label));
        sublabel.appendChild(createElement("span", "linear-sublabel-count", count));
        list.appendChild(sublabel);
      }
      currentRank = rank;
    }
    list.appendChild(buildTodoCard(todo));
  }
}

function buildLinearGroupBySwitch() {
  const control = createElement("div", "linear-group-by");
  control.setAttribute("role", "group");
  control.setAttribute("aria-label", "Group Linear issues by");
  control.title = "Group Linear issues by";
  for (const [value, label] of [["time", "Time"], ["team", "Team"]]) {
    const option = createElement("button", `linear-group-by-option${state.linear.groupBy === value ? " is-active" : ""}`, label);
    option.type = "button";
    option.setAttribute("aria-pressed", state.linear.groupBy === value ? "true" : "false");
    option.addEventListener("click", () => {
      if (state.linear.groupBy === value) return;
      state.linear.groupBy = value;
      saveLinearGroupBy();
      renderTodos(state.currentTodos);
    });
    control.appendChild(option);
  }
  return control;
}

function buildTodoCard(todo) {
  if (isLinearTodo(todo)) {
    return buildLinearCard(todo);
  }

  const card = document.createElement("article");
  card.className = `todo-card${todo.readonly ? " is-readonly" : ""}`;

  const hasDetails = Boolean(String(todo.details || "").trim());
  const infoBadge = hasDetails
    ? `<button class="badge info-badge" type="button" data-action="info" data-todo-id="${escapeHtml(todo.id)}">Info</button>`
    : "";

  const chainBadge = todo.is_chain
    ? `<span class="badge chain" data-action="chain" data-todo-id="${escapeHtml(todo.id)}" title="View chain history">Step ${todo.chain_position || 1}</span>`
    : "";

  const reminderCorner = todo.reminder_info
    ? `<div class="reminder-corner">${reminderBadge(todo)}</div>`
    : "";

  const badges = [
    chainBadge,
    todo.due_display ? `<span class="badge due">${escapeHtml(todo.due_display)}</span>` : "",
    todo.readonly ? `<span class="badge readonly">Read-only</span>` : "",
    todo.calendar_linked ? `<span class="badge">On Calendar</span>` : "",
    infoBadge,
  ]
    .filter(Boolean)
    .join("");

  let actionsMarkup = "";
  if (todo.can_edit) {
    actionsMarkup += `<button class="ghost-button" type="button" data-action="edit" data-todo-id="${escapeHtml(todo.id)}">Edit</button>`;
    actionsMarkup += `<button class="ghost-button" type="button" data-action="move" data-todo-id="${escapeHtml(todo.id)}">Move</button>`;
  }
  if (todo.can_toggle_complete) {
    const action = todo.completed ? "reopen" : "complete";
    const label = todo.completed ? "Reopen" : "Complete";
    actionsMarkup += `<button class="${todo.completed ? "ghost-button" : "success-button"}" type="button" data-action="${action}" data-todo-id="${escapeHtml(todo.id)}">${label}</button>`;
  }
  if (todo.can_send_email) {
    actionsMarkup += `<button class="ghost-button" type="button" data-action="email" data-todo-id="${escapeHtml(todo.id)}">Send Email</button>`;
  }
  if (todo.can_add_to_calendar) {
    actionsMarkup += `<button class="ghost-button" type="button" data-action="calendar" data-todo-id="${escapeHtml(todo.id)}">Add to Calendar</button>`;
  }
  if (todo.can_create_invite) {
    actionsMarkup += `<button class="ghost-button" type="button" data-action="invite" data-todo-id="${escapeHtml(todo.id)}">Create Invite</button>`;
  }
  if (todo.can_advance) {
    actionsMarkup += `<button class="advance-button" type="button" data-action="advance" data-todo-id="${escapeHtml(todo.id)}">Next Step</button>`;
  }
  if (todo.can_delete) {
    actionsMarkup += `<button class="danger-button" type="button" data-action="delete" data-todo-id="${escapeHtml(todo.id)}">Delete</button>`;
  }

  card.innerHTML = `
    ${reminderCorner}
    <div class="todo-card-header">
      <div>
        <h3 class="todo-title">${escapeHtml(todo.title || "Untitled todo")}</h3>
      </div>
    </div>
    ${badges ? `<div class="todo-meta">${badges}</div>` : ""}
    <div class="todo-actions">${actionsMarkup || `<span class="subtle">No actions available</span>`}</div>
  `;
  return card;
}

function renderTodos(todos) {
  resetGroupDragState();
  clearDeleteConfirmation();
  clearGroupDeleteConfirmation();
  state.currentTodos = todos;
  elements.todoList.innerHTML = "";
  mergeGroupsFromTodos(todos);

  const groups = groupByCustomGroup(todos, { includeEmptyGroups: state.currentMode === "open" });
  elements.emptyState.classList.toggle("hidden", groups.length > 0);

  let linearStripPlaced = false;
  for (const group of groups) {
    const isLinearGroup = isLinearGroupKey(group.key);
    if (isLinearGroup && !linearStripPlaced) {
      elements.todoList.appendChild(buildLinearStrip());
      linearStripPlaced = true;
    }

    const section = document.createElement("details");
    section.className = `source-group${isLinearGroup ? " is-linear" : ""}`;
    section.dataset.groupKey = group.key;
    section.open = state.collapsedGroups[group.key] !== true;
    const tint = isLinearGroup ? LINEAR_GROUP_TINT : groupTintForKey(group.key);
    section.style.setProperty("--group-tint", tint.soft);
    section.style.setProperty("--group-tint-accent", tint.accent);

    // Ungrouped, Calendar and Linear are structural, not user-defined folders. A folder already
    // removed from the list still renders while past todos carry it, but offering
    // "Remove" again would be meaningless.
    const canRemoveGroup = group.key !== UNGROUPED_GROUP_KEY
      && group.key !== CALENDAR_GROUP_KEY
      && !isLinearGroup
      && !isGroupHidden(group.label);

    const summary = document.createElement("summary");
    summary.className = "source-group-header";
    summary.draggable = !isLinearTimeGroupKey(group.key);
    if (isLinearTimeGroupKey(group.key)) {
      section.dataset.timeBucket = group.key.slice(LINEAR_TIME_GROUP_KEY_PREFIX.length);
      summary.title = "Linear issues by due date.";
    } else {
      summary.title = isLinearGroup ? "Linear team. Drag to reorder Linear teams." : "Drag to reorder folders";
    }
    const linearHeaderExtras = linearGroupHeaderExtras(group);
    summary.innerHTML = `
      <span class="source-group-label">${escapeHtml(group.label)}${linearHeaderExtras}</span>
      <span class="source-group-count">${group.items.length}</span>
      ${canRemoveGroup ? `<button class="group-delete-button" type="button" data-group-key="${escapeHtml(group.key)}" title="Remove this folder from the list. Existing todos keep it.">Remove</button>` : ""}
    `;

    const groupDeleteButton = summary.querySelector(".group-delete-button");
    if (groupDeleteButton) {
      // The button lives inside a <summary>, so the click must not toggle the folder or
      // start a drag.
      groupDeleteButton.draggable = false;
      groupDeleteButton.addEventListener("mousedown", (event) => event.stopPropagation());
      groupDeleteButton.addEventListener("dragstart", (event) => {
        event.preventDefault();
        event.stopPropagation();
      });
      groupDeleteButton.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        deleteGroup(group, groupDeleteButton);
      });
    }

    summary.addEventListener("dragstart", (event) => {
      state.draggedGroupKey = group.key;
      section.classList.add("is-dragging");
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", group.key);
      }
    });

    summary.addEventListener("dragover", (event) => {
      const dragged = state.draggedGroupKey;
      if (!dragged || dragged === group.key) {
        return;
      }
      event.preventDefault();
      if (event.dataTransfer) {
        event.dataTransfer.dropEffect = "move";
      }
      setDragOverGroup(group.key);
    });

    summary.addEventListener("drop", (event) => {
      event.preventDefault();
      const dragged = state.draggedGroupKey
        || (event.dataTransfer ? event.dataTransfer.getData("text/plain") : "");
      const moved = moveGroupInOrder(dragged, group.key);
      resetGroupDragState();
      if (moved) {
        renderTodos(state.currentTodos);
      }
    });

    summary.addEventListener("dragend", () => {
      resetGroupDragState();
    });

    section.appendChild(summary);

    const list = document.createElement("div");
    list.className = "source-group-items";
    if (group.items.length === 0) {
      const emptyGroup = document.createElement("p");
      emptyGroup.className = "source-group-empty";
      emptyGroup.textContent = "No todos in this group yet.";
      list.appendChild(emptyGroup);
    } else {
      appendGroupCards(list, group);
    }
    section.appendChild(list);

    section.addEventListener("toggle", () => {
      setGroupCollapsed(group.key, !section.open);
    });

    elements.todoList.appendChild(section);
  }

  // No Linear cards match right now: keep the strip, so freshness and the backlog switch stay reachable.
  if (state.linear.enabled && !linearStripPlaced) {
    elements.todoList.appendChild(buildLinearStrip());
    elements.emptyState.classList.add("hidden");
  }
  updateLinearStripPinned();
}

async function loadConfig() {
  const payload = await fetchJson("/api/config");
  state.defaultUser = payload.default_user || "";
  loadCustomGroups();
  await migrateLocalCustomGroups();
  loadGroupOrder();
  state.calendarUsers = Array.isArray(payload.calendar_users) ? payload.calendar_users : [];
  state.defaultCalendarUser = payload.default_calendar_user || "";
  upsertAvailableGroups([]);
  elements.userLabel.textContent = payload.default_user
    ? `Showing todos for ${payload.default_user}`
    : "Showing current todos";
}

async function refreshSummary() {
  const payload = await fetchJson("/api/todos/summary");
  updateCounts(payload.counts || {});
}

async function refreshGroups() {
  const payload = await fetchJson("/api/todos/categories");
  state.hiddenGroups = sortedUniqueGroupNames(payload.hidden || []);
  upsertAvailableGroups(payload.categories || payload.groups || []);
}

async function refreshTodos() {
  updateActiveMode();
  const backlogParam = state.linear.enabled && state.linear.showBacklog ? "&linear_backlog=1" : "";
  const payload = await fetchJson(`/api/todos?mode=${encodeURIComponent(state.currentMode)}${backlogParam}`);
  let todos = payload.todos || [];
  if (!state.linear.enabled) {
    // Linear is off or its status route failed: no Linear UI, cards included.
    todos = todos.filter((todo) => !isLinearTodo(todo));
  }
  renderTodos(applyPendingLinearEdits(todos));
}

async function fullRefresh({ message } = {}) {
  if (state.isRefreshing) {
    return;
  }

  try {
    state.isRefreshing = true;
    setError("");
    if (message) {
      setStatus(message);
    }
    setButtonBusy(elements.refreshButton, true, "...");
    await Promise.all([refreshSummary(), refreshGroups(), refreshLinear()]);
    await refreshTodos();
  } catch (error) {
    setError(error.message);
    setStatus("Unable to load todos.", true);
  } finally {
    state.isRefreshing = false;
    setButtonBusy(elements.refreshButton, false);
  }
}

function openEditModal(todo) {
  state.isEditing = true;
  elements.editTodoId.value = todo.id;
  elements.editTitle.value = todo.title || "";
  elements.editDueAt.value = todo.due_at || "";
  elements.editGroup.value = todo.group || "";
  elements.editDetails.value = todo.details || "";
  elements.modalBackdrop.classList.remove("hidden");
}

function closeEditModal() {
  state.isEditing = false;
  elements.editForm.reset();
  elements.editTodoId.value = "";
  elements.modalBackdrop.classList.add("hidden");
}

function openInfoModal(todo) {
  state.isEditing = true;
  elements.infoModalSubtitle.textContent = todo.title || "Untitled todo";
  elements.infoModalBody.textContent = todo.details || "No additional details.";
  elements.infoModalBackdrop.classList.remove("hidden");
}

function closeInfoModal() {
  state.isEditing = false;
  elements.infoModalSubtitle.textContent = "More info for this todo.";
  elements.infoModalBody.textContent = "";
  elements.infoModalBackdrop.classList.add("hidden");
}

function openShareModal(todo, mode) {
  state.isEditing = true;
  elements.shareForm.reset();
  elements.shareTodoId.value = todo.id;
  elements.shareMode.value = mode;
  elements.shareRecipients.value = "";

  if (mode === "email") {
    const draft = buildInviteEmailDraft(todo);
    elements.shareRecipientsLabel.textContent = "To";
    elements.shareHelpText.textContent = "Opens your default mail app with a draft based on this todo.";
    elements.shareSubjectRow.classList.remove("hidden");
    elements.shareBodyRow.classList.remove("hidden");
    elements.shareSubject.value = draft.subject;
    elements.shareBody.value = draft.message;
    elements.shareSubmitButton.textContent = "Open Email Draft";
  } else {
    elements.shareRecipientsLabel.textContent = "Invite Emails";
    elements.shareHelpText.textContent = "Creates a Google Calendar event from this todo and sends invites to these attendees.";
    elements.shareSubjectRow.classList.add("hidden");
    elements.shareBodyRow.classList.add("hidden");
    elements.shareSubject.value = "";
    elements.shareBody.value = "";
    elements.shareSubmitButton.textContent = "Send Invite";
  }

  elements.shareModalBackdrop.classList.remove("hidden");
  elements.shareRecipients.focus();
}

function closeShareModal() {
  state.isEditing = false;
  elements.shareForm.reset();
  elements.shareTodoId.value = "";
  elements.shareMode.value = "";
  elements.shareSubjectRow.classList.remove("hidden");
  elements.shareBodyRow.classList.remove("hidden");
  elements.shareModalBackdrop.classList.add("hidden");
}

function openCalendarModal(todo) {
  state.isEditing = true;
  elements.calendarForm.reset();
  elements.calendarTodoId.value = todo.id;
  elements.calendarOptions.innerHTML = "";

  const missingUsers = Array.isArray(todo.missing_calendar_users) && todo.missing_calendar_users.length
    ? todo.missing_calendar_users
    : state.calendarUsers;
  const linkedUsers = Array.isArray(todo.linked_calendar_users) ? todo.linked_calendar_users : [];
  const defaultSelections = new Set(
    missingUsers.includes(state.defaultCalendarUser)
      ? [state.defaultCalendarUser]
      : missingUsers
  );

  for (const calendarUser of missingUsers) {
    const row = document.createElement("label");
    row.className = "calendar-option";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.name = "calendar_user";
    checkbox.value = calendarUser;
    checkbox.checked = defaultSelections.has(calendarUser);

    const text = document.createElement("div");
    text.className = "calendar-option-text";

    const title = document.createElement("span");
    title.className = "calendar-option-title";
    title.textContent = prettifyCalendarUser(calendarUser);

    const hint = document.createElement("span");
    hint.className = "calendar-option-hint";
    hint.textContent = linkedUsers.includes(calendarUser)
      ? "Already linked"
      : `Adds this todo to ${calendarUser}`;

    text.appendChild(title);
    text.appendChild(hint);
    row.appendChild(checkbox);
    row.appendChild(text);
    elements.calendarOptions.appendChild(row);
  }

  elements.calendarModalBackdrop.classList.remove("hidden");
}

function closeCalendarModal() {
  state.isEditing = false;
  elements.calendarForm.reset();
  elements.calendarTodoId.value = "";
  elements.calendarOptions.innerHTML = "";
  elements.calendarModalBackdrop.classList.add("hidden");
}

function openMoveModal(todo) {
  state.isEditing = true;
  elements.moveForm.reset();
  elements.moveTodoId.value = todo.id;
  elements.moveGroupSelect.innerHTML = "";

  const currentGroup = normalizeGroupName(todo.group);
  const options = sortedUniqueGroupNames([...(state.availableGroups || []), ...(currentGroup ? [currentGroup] : [])]);
  const groupsWithUngrouped = ["", ...options];

  for (const groupName of groupsWithUngrouped) {
    const option = document.createElement("option");
    option.value = groupName;
    option.textContent = groupName || "Ungrouped";
    option.selected = groupName === (currentGroup || "");
    elements.moveGroupSelect.appendChild(option);
  }

  elements.moveModalBackdrop.classList.remove("hidden");
  elements.moveGroupSelect.focus();
}

function closeMoveModal() {
  state.isEditing = false;
  elements.moveForm.reset();
  elements.moveTodoId.value = "";
  elements.moveGroupSelect.innerHTML = "";
  elements.moveModalBackdrop.classList.add("hidden");
}

async function submitMove(event) {
  event.preventDefault();
  const submitButton = event.submitter || elements.moveSubmitButton;
  const todoId = elements.moveTodoId.value;
  if (!todoId) {
    return;
  }

  const selectedGroup = normalizeGroupName(elements.moveGroupSelect.value);
  const payload = selectedGroup
    ? { group: selectedGroup }
    : { clear_group: true };

  try {
    setButtonBusy(submitButton, true, "Moving...");
    await fetchJson(`/api/todos/${encodeURIComponent(todoId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    closeMoveModal();
    await fullRefresh({ message: selectedGroup ? `Moved to "${selectedGroup}".` : "Moved to Ungrouped." });
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setButtonBusy(submitButton, false);
  }
}

function openAdvanceModal(todo) {
  state.isEditing = true;
  elements.advanceForm.reset();
  elements.advanceTodoId.value = todo.id;
  elements.advancePreviousTitle.textContent = todo.title || "Untitled todo";
  elements.advanceTitle.value = "";
  elements.advanceDueAt.value = "";
  elements.advanceDetails.value = "";
  elements.advanceModalBackdrop.classList.remove("hidden");
  elements.advanceTitle.focus();
}

function closeAdvanceModal() {
  state.isEditing = false;
  elements.advanceForm.reset();
  elements.advanceTodoId.value = "";
  elements.advanceModalBackdrop.classList.add("hidden");
}

async function submitAdvance(event) {
  event.preventDefault();
  const submitButton = event.submitter || elements.advanceSubmitButton;
  const todoId = elements.advanceTodoId.value;
  if (!todoId) return;

  const title = elements.advanceTitle.value.trim();
  if (!title) {
    setStatus("Title is required for the next step.", true);
    return;
  }

  const payload = {
    title,
    details: elements.advanceDetails.value.trim() || null,
    due_at: elements.advanceDueAt.value.trim() || null,
  };

  try {
    setButtonBusy(submitButton, true, "Advancing...");
    await fetchJson(`/api/todos/${encodeURIComponent(todoId)}/advance`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    closeAdvanceModal();
    await fullRefresh({ message: "Advanced to next step." });
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setButtonBusy(submitButton, false);
  }
}

async function openChainModal(todoId) {
  state.isEditing = true;
  elements.chainTimeline.innerHTML = '<p class="subtle" style="padding:12px;text-align:center;">Loading chain…</p>';
  elements.chainModalBackdrop.classList.remove("hidden");

  try {
    const payload = await fetchJson(`/api/todos/${encodeURIComponent(todoId)}/chain`);
    const chain = payload.chain || [];
    if (chain.length === 0) {
      elements.chainTimeline.innerHTML = '<p class="subtle" style="padding:12px;text-align:center;">No chain history found.</p>';
      return;
    }

    elements.chainModalSubtitle.textContent = `${chain.length} step${chain.length !== 1 ? "s" : ""} in this chain.`;
    elements.chainTimeline.innerHTML = "";

    for (const step of chain) {
      const metadata = step.source_metadata || {};
      const position = metadata.chain_position || step.chain_position || 1;
      const isCompleted = Boolean(step.completed);
      const isCurrent = !isCompleted && !metadata.advanced_to;
      const statusClass = isCurrent ? "is-current" : isCompleted ? "is-completed" : "";

      const stepEl = document.createElement("div");
      stepEl.className = `chain-step ${statusClass}`;

      const metaParts = [];
      if (step.completed_at) {
        const completedDate = new Date(step.completed_at);
        if (!Number.isNaN(completedDate.getTime())) {
          metaParts.push(`Completed ${completedDate.toLocaleDateString()}`);
        }
      } else if (step.due_display) {
        metaParts.push(`Due: ${escapeHtml(step.due_display)}`);
      }
      if (step.created_at) {
        const createdDate = new Date(step.created_at);
        if (!Number.isNaN(createdDate.getTime())) {
          metaParts.push(`Created ${createdDate.toLocaleDateString()}`);
        }
      }

      const statusLabel = isCurrent ? "Current" : isCompleted ? "Done" : "Pending";

      stepEl.innerHTML = `
        <div class="chain-step-indicator">
          <div class="chain-step-dot"></div>
          <div class="chain-step-line"></div>
        </div>
        <div class="chain-step-content">
          <span class="chain-step-position">Step ${position} · ${statusLabel}</span>
          <div class="chain-step-title">${escapeHtml(step.title || "Untitled")}</div>
          ${metaParts.length ? `<div class="chain-step-meta">${metaParts.map((p) => `<span>${p}</span>`).join("")}</div>` : ""}
        </div>
      `;
      elements.chainTimeline.appendChild(stepEl);
    }
  } catch (error) {
    elements.chainTimeline.innerHTML = `<p class="subtle" style="padding:12px;text-align:center;color:#ffb4ad;">${escapeHtml(error.message)}</p>`;
  }
}

function closeChainModal() {
  state.isEditing = false;
  elements.chainTimeline.innerHTML = "";
  elements.chainModalBackdrop.classList.add("hidden");
}

async function createTodo(event) {
  event.preventDefault();
  const submitButton = event.submitter || elements.createForm.querySelector('button[type="submit"]');
  const title = elements.createTitle.value.trim();
  if (!title) {
    setStatus("Title is required.", true);
    return;
  }

  const payload = {
    title,
    details: elements.createDetails.value.trim() || null,
    due_at: elements.createDueAt.value.trim() || null,
  };
  const groupName = normalizeGroupName(elements.createGroup.value);
  if (groupName) {
    payload.group = groupName;
  }

  try {
    setButtonBusy(submitButton, true, "Adding...");
    await fetchJson("/api/todos", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    elements.createForm.reset();
    toggleAddPanel(false);
    await fullRefresh({ message: `Added "${title}".` });
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setButtonBusy(submitButton, false);
  }
}

async function createGroup(event) {
  event.preventDefault();
  const submitButton = event.submitter || elements.createGroupForm.querySelector('button[type="submit"]');
  const proposedName = normalizeGroupName(elements.createGroupName.value);

  if (!proposedName) {
    setStatus("Group name is required.", true);
    return;
  }

  try {
    setButtonBusy(submitButton, true, "Creating...");
    const result = await addCustomGroup(proposedName);
    if (!result.success) {
      setStatus(result.reason || "Unable to create group.", true);
      return;
    }

    elements.createGroupForm.reset();
    toggleAddGroupPanel(false);
    renderTodos(state.currentTodos);
    if (result.reason === "exists") {
      setStatus(`"${result.name}" already exists.`);
    } else {
      setStatus(`Created group "${result.name}".`);
    }
  } finally {
    setButtonBusy(submitButton, false);
  }
}

async function submitEdit(event) {
  event.preventDefault();
  const submitButton = event.submitter || elements.editForm.querySelector('button[type="submit"]');
  const todoId = elements.editTodoId.value;
  if (!todoId) {
    return;
  }

  const payload = {
    title: elements.editTitle.value.trim(),
    details: elements.editDetails.value.trim(),
    due_at: elements.editDueAt.value.trim(),
    group: normalizeGroupName(elements.editGroup.value),
  };

  if (!payload.due_at) {
    payload.clear_due_at = true;
  }
  if (!payload.group) {
    payload.clear_group = true;
  }

  try {
    setButtonBusy(submitButton, true, "Saving...");
    await fetchJson(`/api/todos/${encodeURIComponent(todoId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    closeEditModal();
    await fullRefresh({ message: "Todo updated." });
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setButtonBusy(submitButton, false);
  }
}

async function handleListClick(event) {
  const button = event.target.closest("[data-action]");
  if (!button) {
    return;
  }

  const todoId = button.dataset.todoId;
  const action = button.dataset.action;
  if (!todoId || !action) {
    return;
  }

  if (handleLinearAction(action, todoId, button)) {
    return;
  }

  if (action === "toggle-linear") {
    toggleLinearCard(todoId, button);
    return;
  }

  if (action === "open-linear") {
    const todo = state.currentTodos.find((item) => item.id === todoId);
    if (todo) {
      openInLinear(todo.url);
    }
    return;
  }

  if (action === "edit") {
    clearDeleteConfirmation();
    const todo = state.currentTodos.find((item) => item.id === todoId);
    if (!todo) {
      setStatus("That todo is no longer available.", true);
      return;
    }
    openEditModal(todo);
    return;
  }

  if (action === "move") {
    clearDeleteConfirmation();
    const todo = state.currentTodos.find((item) => item.id === todoId);
    if (!todo) {
      setStatus("That todo is no longer available.", true);
      return;
    }
    openMoveModal(todo);
    return;
  }

  if (action === "info") {
    clearDeleteConfirmation();
    const todo = state.currentTodos.find((item) => item.id === todoId);
    if (!todo) {
      setStatus("That todo is no longer available.", true);
      return;
    }
    openInfoModal(todo);
    return;
  }

  if (action === "advance") {
    clearDeleteConfirmation();
    const todo = state.currentTodos.find((item) => item.id === todoId);
    if (!todo) {
      setStatus("That todo is no longer available.", true);
      return;
    }
    openAdvanceModal(todo);
    return;
  }

  if (action === "chain") {
    clearDeleteConfirmation();
    openChainModal(todoId);
    return;
  }

  if (action === "email" || action === "invite") {
    clearDeleteConfirmation();
    const todo = state.currentTodos.find((item) => item.id === todoId);
    if (!todo) {
      setStatus("That todo is no longer available.", true);
      return;
    }
    openShareModal(todo, action);
    return;
  }

  const todo = state.currentTodos.find((item) => item.id === todoId);
  if (!todo) {
    clearDeleteConfirmation();
    setStatus("That todo is no longer available.", true);
    return;
  }

  if (action === "delete" && state.confirmDeleteTodoId !== todoId) {
    clearDeleteConfirmation();
    state.confirmDeleteTodoId = todoId;
    button.textContent = "Confirm Delete";
    state.confirmDeleteTimer = window.setTimeout(() => {
      if (state.confirmDeleteTodoId === todoId) {
        clearDeleteConfirmation();
        setStatus("Delete cancelled.");
      }
    }, 5000);
    setStatus("Click delete again within 5 seconds to confirm.");
    return;
  }

  if (action !== "delete") {
    clearDeleteConfirmation();
  }

  const previousTodos = cloneTodos(state.currentTodos);
  const previousCounts = { ...state.counts };

  try {
    if (action === "complete" || action === "reopen") {
      renderTodos(optimisticTodos(todoId, action));
      updateCounts(optimisticCounts(todo, action));
      setStatus(action === "complete" ? "Completing..." : "Reopening...");
      await fetchJson(`/api/todos/${encodeURIComponent(todoId)}/${action}`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      setStatus(action === "complete" ? "Todo completed." : "Todo reopened.");
      void fullRefresh();
      return;
    }

    if (action === "calendar") {
      openCalendarModal(todo);
      return;
    }

    if (action === "delete") {
      clearDeleteConfirmation();
      renderTodos(optimisticTodos(todoId, action));
      updateCounts(optimisticCounts(todo, action));
      setStatus("Deleting...");
      await fetchJson(`/api/todos/${encodeURIComponent(todoId)}`, {
        method: "DELETE",
        body: JSON.stringify({}),
      });
      setStatus("Todo deleted.");
      void fullRefresh();
    }
  } catch (error) {
    clearDeleteConfirmation();
    renderTodos(previousTodos);
    updateCounts(previousCounts);
    setStatus(error.message, true);
  }
}

async function submitShare(event) {
  event.preventDefault();
  const submitButton = event.submitter || elements.shareSubmitButton;
  const todoId = elements.shareTodoId.value;
  const mode = elements.shareMode.value;
  const recipients = parseRecipients(elements.shareRecipients.value);

  if (!todoId || !mode) {
    return;
  }
  if (!recipients.length) {
    setStatus("Enter at least one email address.", true);
    return;
  }

  if (mode === "email") {
    const href = buildMailtoUrl(
      recipients,
      elements.shareSubject.value.trim(),
      elements.shareBody.value,
    );
    window.location.href = href;
    closeShareModal();
    setStatus("Opened your mail app.");
    return;
  }

  try {
    setButtonBusy(submitButton, true, "Sending...");
    await fetchJson(`/api/todos/${encodeURIComponent(todoId)}/invite`, {
      method: "POST",
      body: JSON.stringify({ attendees: recipients }),
    });
    closeShareModal();
    setStatus("Calendar invite sent.");
    void fullRefresh();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setButtonBusy(submitButton, false);
  }
}

async function submitCalendar(event) {
  event.preventDefault();
  const submitButton = event.submitter || elements.calendarSubmitButton;
  const todoId = elements.calendarTodoId.value;
  const selectedCalendars = Array.from(
    elements.calendarOptions.querySelectorAll('input[name="calendar_user"]:checked')
  ).map((input) => input.value);

  if (!todoId) {
    return;
  }
  if (!selectedCalendars.length) {
    setStatus("Select at least one calendar.", true);
    return;
  }

  try {
    setButtonBusy(submitButton, true, "Adding...");
    const payload = await fetchJson(`/api/todos/${encodeURIComponent(todoId)}/calendar`, {
      method: "POST",
      body: JSON.stringify({ calendar_users: selectedCalendars }),
    });
    closeCalendarModal();
    const created = Array.isArray(payload.calendar_events) ? payload.calendar_events : [];
    const createdUsers = created
      .map((item) => item && item.calendar_user)
      .filter(Boolean);
    const calendarText = createdUsers.length
      ? ` to ${createdUsers.join(", ")}`
      : ".";
    setStatus(`Added to Google Calendar${calendarText}`);
    void fullRefresh();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setButtonBusy(submitButton, false);
  }
}

function bindEvents() {
  elements.refreshButton.addEventListener("click", () => {
    fullRefresh({ message: "Refreshed." });
  });

  // Only shown inside the native menubar panel, where the bridge exists.
  const panelBridge = window.webkit && window.webkit.messageHandlers
    ? window.webkit.messageHandlers.homeassistPanel
    : null;
  if (panelBridge) {
    elements.panelCloseButton.classList.remove("hidden");
    elements.panelCloseButton.addEventListener("click", () => panelBridge.postMessage("hide"));
  }

  elements.addGroupToggleButton.addEventListener("click", () => toggleAddGroupPanel());
  elements.addGroupCancelButton.addEventListener("click", () => toggleAddGroupPanel(false));
  elements.addToggleButton.addEventListener("click", () => toggleAddPanel());
  elements.addCancelButton.addEventListener("click", () => toggleAddPanel(false));

  elements.createGroupForm.addEventListener("submit", createGroup);
  elements.createForm.addEventListener("submit", createTodo);
  elements.editForm.addEventListener("submit", submitEdit);
  elements.shareForm.addEventListener("submit", submitShare);
  elements.calendarForm.addEventListener("submit", submitCalendar);
  elements.moveForm.addEventListener("submit", submitMove);
  elements.advanceForm.addEventListener("submit", submitAdvance);
  elements.closeModalButton.addEventListener("click", closeEditModal);
  elements.closeInfoModalButton.addEventListener("click", closeInfoModal);
  elements.closeShareModalButton.addEventListener("click", closeShareModal);
  elements.closeCalendarModalButton.addEventListener("click", closeCalendarModal);
  elements.closeMoveModalButton.addEventListener("click", closeMoveModal);
  elements.closeAdvanceModalButton.addEventListener("click", closeAdvanceModal);
  elements.closeChainModalButton.addEventListener("click", closeChainModal);
  elements.shareCancelButton.addEventListener("click", closeShareModal);
  elements.calendarCancelButton.addEventListener("click", closeCalendarModal);
  elements.moveCancelButton.addEventListener("click", closeMoveModal);
  elements.advanceCancelButton.addEventListener("click", closeAdvanceModal);
  elements.clearDueButton.addEventListener("click", () => {
    elements.editDueAt.value = "";
  });
  elements.modalBackdrop.addEventListener("click", (event) => {
    if (event.target === elements.modalBackdrop) {
      closeEditModal();
    }
  });
  elements.infoModalBackdrop.addEventListener("click", (event) => {
    if (event.target === elements.infoModalBackdrop) {
      closeInfoModal();
    }
  });
  elements.shareModalBackdrop.addEventListener("click", (event) => {
    if (event.target === elements.shareModalBackdrop) {
      closeShareModal();
    }
  });
  elements.calendarModalBackdrop.addEventListener("click", (event) => {
    if (event.target === elements.calendarModalBackdrop) {
      closeCalendarModal();
    }
  });
  elements.moveModalBackdrop.addEventListener("click", (event) => {
    if (event.target === elements.moveModalBackdrop) {
      closeMoveModal();
    }
  });
  elements.advanceModalBackdrop.addEventListener("click", (event) => {
    if (event.target === elements.advanceModalBackdrop) {
      closeAdvanceModal();
    }
  });
  elements.chainModalBackdrop.addEventListener("click", (event) => {
    if (event.target === elements.chainModalBackdrop) {
      closeChainModal();
    }
  });

  for (const tile of elements.summaryTiles) {
    tile.addEventListener("click", async () => {
      state.currentMode = tile.dataset.mode || "open";
      await fullRefresh();
    });
  }

  elements.todoList.addEventListener("click", (event) => {
    handleListClick(event);
  });

  document.addEventListener("keydown", handleLinearPopoverKeydown);
  document.addEventListener("mousedown", handleLinearPopoverPointerDown);
  window.addEventListener("scroll", updateLinearStripPinned, { passive: true });
  window.addEventListener("resize", updateLinearStripPinned);
  elements.linearInboxButton.addEventListener("click", () => toggleLinearInbox());
  elements.linearInboxList.addEventListener("click", handleLinearInboxClick);
  elements.linearInboxMarkSeenButton.addEventListener("click", () => {
    void markLinearNotificationsSeen(
      state.linear.notifications.filter((item) => !item.seen).map((item) => item.id),
    );
  });
}

function startPolling() {
  if (state.refreshTimer) {
    window.clearInterval(state.refreshTimer);
  }

  state.refreshTimer = window.setInterval(() => {
    if (!state.isEditing) {
      fullRefresh();
    }
  }, 30000);
}

async function init() {
  bindEvents();
  try {
    await loadConfig();
    loadCollapsedGroups();
    loadLinearShowBacklog();
    loadLinearGroupBy();
    await fullRefresh();
    startPolling();
  } catch (error) {
    setError(error.message);
    setStatus("Unable to start the overlay.", true);
  }
}

init();
