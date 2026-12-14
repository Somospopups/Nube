/* Nube — interfaz. Sin frameworks: la lógica de negocio vive en la API. */
(() => {
  "use strict";

  const API_BASE = (window.NUBE_CONFIG?.apiBase || "http://localhost:8000").replace(/\/+$/, "");
  const TOKEN_KEY = "nube_token";
  const WORKSPACE_KEY = "nube_workspace";

  const state = {
    token: null,
    user: null,
    workspaces: [],
    workspaceId: null,
    notes: [],
    editingId: null,
    preview: null,
    previewText: "",
    busy: false,
  };

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const els = {
    authView: $("#authView"),
    appView: $("#appView"),
    registerForm: $("#registerForm"),
    loginForm: $("#loginForm"),
    registerMsg: $("#registerMsg"),
    loginMsg: $("#loginMsg"),
    tabRegister: $("#tabRegister"),
    tabLogin: $("#tabLogin"),
    workspaceSelect: $("#workspaceSelect"),
    workspaceName: $("#workspaceName"),
    userEmail: $("#userEmail"),
    logoutBtn: $("#logoutBtn"),
    newWorkspaceBtn: $("#newWorkspaceBtn"),
    workspaceDialog: $("#workspaceDialog"),
    workspaceForm: $("#workspaceForm"),
    workspaceNameInput: $("#workspaceNameInput"),
    workspaceMsg: $("#workspaceMsg"),
    workspaceCancel: $("#workspaceCancel"),
    noteForm: $("#noteForm"),
    noteText: $("#noteText"),
    patientSelect: $("#patientSelect"),
    analyzeBtn: $("#analyzeBtn"),
    saveBtn: $("#saveBtn"),
    composerTitle: $("#composerTitle"),
    editingBadge: $("#editingBadge"),
    cancelEditBtn: $("#cancelEditBtn"),
    previewState: $("#previewState"),
    previewEmpty: $("#previewEmpty"),
    previewContent: $("#previewContent"),
    previewTitleText: $("#previewTitleText"),
    previewPriority: $("#previewPriority"),
    previewTopics: $("#previewTopics"),
    previewDeadlines: $("#previewDeadlines"),
    previewSummary: $("#previewSummary"),
    actionList: $("#actionList"),
    noActions: $("#noActions"),
    confirmAllBtn: $("#confirmAllBtn"),
    clearAllBtn: $("#clearAllBtn"),
    notesList: $("#notesList"),
    notesCount: $("#notesCount"),
    toast: $("#toast"),
  };

  /* ---------- Utilidades ---------- */

  function apiPath(path) {
    return `${API_BASE}${path}`;
  }

  async function api(path, { method = "GET", body, workspaceId } = {}) {
    const headers = {};
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    if (workspaceId !== undefined && workspaceId !== null) {
      headers["X-Workspace-Id"] = String(workspaceId);
    }
    if (body !== undefined) headers["Content-Type"] = "application/json";

    let response;
    try {
      response = await fetch(apiPath(path), {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (error) {
      const networkError = new Error("No se pudo conectar con el servidor.");
      networkError.cause = error;
      throw networkError;
    }

    let data = null;
    if (response.status !== 204) {
      try {
        data = await response.json();
      } catch {
        data = null;
      }
    }

    if (!response.ok) {
      const error = new Error(data?.detail || `La operación falló (${response.status}).`);
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  function toast(message, isError = false) {
    els.toast.textContent = message;
    els.toast.classList.toggle("is-error", isError);
    els.toast.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => {
      els.toast.hidden = true;
    }, 3600);
  }

  function formatDate(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleDateString("es-AR", { day: "2-digit", month: "short" });
  }

  function priorityClass(priority) {
    const value = String(priority || "").toLowerCase();
    if (value.startsWith("alta") || value === "urgente") return "priority--alta";
    if (value.startsWith("media")) return "priority--media";
    if (value.startsWith("baja")) return "priority--baja";
    return "";
  }

  function firstLineTitle(text) {
    const line = text.split("\n").map((part) => part.trim()).find(Boolean) || "";
    return line.length > 90 ? `${line.slice(0, 87).trim()}…` : line;
  }

  /* ---------- Autenticación ---------- */

  function showAuth() {
    els.authView.hidden = false;
    els.appView.hidden = true;
    document.body.classList.remove("is-app");
  }

  function showApp() {
    els.authView.hidden = true;
    els.appView.hidden = false;
    document.body.classList.add("is-app");
  }

  function setMessage(element, message, ok = false) {
    element.textContent = message;
    element.classList.toggle("is-ok", ok);
  }

  async function boot() {
    state.token = sessionStorage.getItem(TOKEN_KEY);
    if (!state.token) {
      showAuth();
      return;
    }
    try {
      const data = await api("/api/auth/me");
      state.user = data.user;
      state.workspaces = data.workspaces;
      const saved = Number(localStorage.getItem(WORKSPACE_KEY));
      state.workspaceId = data.workspaces.some((w) => w.id === saved)
        ? saved
        : data.workspaces[0].id;
      showApp();
      renderWorkspace();
    } catch (error) {
      sessionStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(WORKSPACE_KEY);
      showAuth();
    }
  }

  function enterApp(payload) {
    state.token = payload.access_token;
    state.user = payload.user;
    state.workspaces = payload.workspaces;
    sessionStorage.setItem(TOKEN_KEY, payload.access_token);
    const saved = Number(localStorage.getItem(WORKSPACE_KEY));
    state.workspaceId = payload.workspaces.some((w) => w.id === saved)
      ? saved
      : payload.workspaces[0].id;
    els.userEmail.textContent = payload.user.email;
    showApp();
    renderWorkspace();
  }

  async function logout() {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      /* el token se descarta igualmente */
    }
    sessionStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(WORKSPACE_KEY);
    state.token = null;
    state.user = null;
    state.workspaces = [];
    state.notes = [];
    state.preview = null;
    state.editingId = null;
    resetComposer();
    showAuth();
  }

  /* ---------- Espacios ---------- */

  function renderWorkspace() {
    const current = state.workspaces.find((workspace) => workspace.id === state.workspaceId);
    if (!current) return;

    els.workspaceSelect.innerHTML = "";
    state.workspaces.forEach((workspace) => {
      const option = document.createElement("option");
      option.value = String(workspace.id);
      option.textContent = workspace.name;
      els.workspaceSelect.appendChild(option);
    });
    els.workspaceSelect.value = String(state.workspaceId);
    els.workspaceName.textContent = current.name;
    loadNotes();
  }

  async function changeWorkspace(workspaceId) {
    state.workspaceId = Number(workspaceId);
    localStorage.setItem(WORKSPACE_KEY, String(state.workspaceId));
    resetComposer();
    renderWorkspace();
  }

  async function createWorkspace(name) {
    const workspace = await api("/api/workspaces", {
      method: "POST",
      body: { name },
      workspaceId: state.workspaceId,
    });
    state.workspaces.push({ id: workspace.id, name: workspace.name, role: workspace.role });
    state.workspaces.sort((a, b) => a.name.localeCompare(b.name, "es"));
    state.workspaceId = workspace.id;
    localStorage.setItem(WORKSPACE_KEY, String(workspace.id));
    els.workspaceDialog.close();
    setMessage(els.workspaceMsg, "");
    renderWorkspace();
    toast(`Espacio “${workspace.name}” creado.`);
  }

  /* ---------- Notas ---------- */

  async function loadNotes() {
    if (!state.workspaceId) return;
    try {
      const notes = await api("/api/notes", { workspaceId: state.workspaceId });
      state.notes = notes;
      renderNotes();
    } catch (error) {
      toast(error.message, true);
    }
  }

  async function loadPatients() {
    if (!state.workspaceId) return;
    try {
      const patients = await api("/api/patients", { workspaceId: state.workspaceId });
      const previous = els.patientSelect.value;
      els.patientSelect.innerHTML = '<option value="">Sin paciente</option>';
      patients.forEach((patient) => {
        const option = document.createElement("option");
        option.value = String(patient.id);
        option.textContent = `${patient.first_name} ${patient.last_name}`;
        els.patientSelect.appendChild(option);
      });
      if (patients.some((p) => String(p.id) === previous)) {
        els.patientSelect.value = previous;
      }
    } catch (error) {
      toast(error.message, true);
    }
  }

  function renderNotes() {
    els.notesCount.textContent = String(state.notes.length);
    els.notesList.innerHTML = "";

    if (!state.notes.length) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = "Aún no hay notas. El primer dictado queda acá.";
      els.notesList.appendChild(empty);
      return;
    }

    state.notes.forEach((note) => {
      const card = document.createElement("article");
      card.className = "note-card";

      const top = document.createElement("div");
      top.className = "note-card__top";
      const priority = document.createElement("span");
      priority.className = `priority ${priorityClass(note.priority)}`;
      priority.innerHTML = "<i></i>";
      priority.append(document.createTextNode(note.priority || "normal"));
      const date = document.createElement("span");
      date.className = "note-card__date";
      date.textContent = formatDate(note.created_at);
      top.append(priority, date);

      const title = document.createElement("h3");
      title.textContent = note.title;

      const summary = document.createElement("p");
      summary.className = "note-card__summary";
      summary.textContent = note.summary || note.cleaned_text || "";

      const foot = document.createElement("div");
      foot.className = "note-card__foot";
      const tags = document.createElement("div");
      tags.className = "note-card__tags";
      (note.tags || []).slice(0, 4).forEach((tag) => {
        const chip = document.createElement("span");
        chip.className = "tag";
        chip.textContent = tag;
        tags.appendChild(chip);
      });
      if (!note.tags?.length) tags.remove();

      const actions = document.createElement("div");
      actions.className = "note-card__actions";
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "icon-btn";
      edit.dataset.action = "edit";
      edit.dataset.id = String(note.id);
      edit.textContent = "Editar";
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "icon-btn icon-btn--danger";
      remove.dataset.action = "delete";
      remove.dataset.id = String(note.id);
      remove.textContent = "Eliminar";
      actions.append(edit, remove);

      foot.append(tags, actions);
      card.append(top, title, summary, foot);
      els.notesList.appendChild(card);
    });
  }

  async function startEdit(noteId) {
    try {
      const note = await api(`/api/notes/${noteId}`, { workspaceId: state.workspaceId });
      state.editingId = note.id;
      els.noteText.value = note.cleaned_text || note.summary || "";
      els.patientSelect.value = note.patient_id ? String(note.patient_id) : "";
      renderPreview({
        title: note.title,
        summary: note.summary,
        priority: note.priority,
        topics: note.tags || [],
        deadlines: [],
        commands: note.commands || [],
      });
      els.composerTitle.textContent = "Editar nota";
      els.editingBadge.hidden = false;
      els.cancelEditBtn.hidden = false;
      els.saveBtn.textContent = "Actualizar nota";
      els.noteText.focus();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (error) {
      toast(error.message, true);
    }
  }

  function resetComposer() {
    state.editingId = null;
    state.preview = null;
    state.previewText = "";
    els.noteForm.reset();
    els.patientSelect.innerHTML = '<option value="">Sin paciente</option>';
    els.composerTitle.textContent = "Nueva nota";
    els.editingBadge.hidden = true;
    els.cancelEditBtn.hidden = true;
    els.saveBtn.textContent = "Guardar nota";
    els.saveBtn.disabled = true;
    els.previewState.textContent = "Sin analizar";
    els.previewState.className = "badge badge--muted";
    els.previewEmpty.hidden = false;
    els.previewContent.hidden = true;
    els.previewTitleText.textContent = "";
    els.previewSummary.textContent = "";
    els.previewTopics.innerHTML = "";
    els.previewDeadlines.textContent = "";
    els.previewPriority.textContent = "";
    els.actionList.innerHTML = "";
    els.noActions.hidden = true;
  }

  /* ---------- Análisis y acciones ---------- */

  function setPreviewState(text, variant = "badge--muted") {
    els.previewState.textContent = text;
    els.previewState.className = `badge ${variant}`;
  }

  function renderPreview(result) {
    state.preview = result;
    state.previewText = els.noteText.value.trim();

    els.previewEmpty.hidden = true;
    els.previewContent.hidden = false;
    setPreviewState("Listo para revisar", "badge");

    els.previewTitleText.textContent = result.title || "Sin título";
    els.previewPriority.textContent = result.priority || "normal";
    els.previewPriority.className = `priority ${priorityClass(result.priority)}`;
    els.previewPriority.prepend(document.createElement("i"));

    els.previewTopics.innerHTML = "";
    const topics = result.topics || [];
    if (topics.length) {
      topics.slice(0, 8).forEach((topic) => {
        const chip = document.createElement("span");
        chip.className = "tag";
        chip.textContent = topic;
        els.previewTopics.appendChild(chip);
      });
    } else {
      els.previewTopics.textContent = "—";
    }

    const deadlines = result.deadlines || [];
    els.previewDeadlines.textContent = deadlines.length ? deadlines.join(" · ") : "—";
    els.previewSummary.textContent = result.summary || "Sin resumen.";

    els.actionList.innerHTML = "";
    const commands = result.commands || [];
    if (commands.length) {
      commands.forEach((command, index) => {
        const item = document.createElement("li");
        item.className = "action-item";

        const input = document.createElement("input");
        input.type = "checkbox";
        input.checked = true;
        input.dataset.index = String(index);
        input.setAttribute("aria-label", `Confirmar: ${command.text || ""}`);

        const body = document.createElement("div");
        body.className = "action-body";
        const strong = document.createElement("strong");
        strong.textContent = command.text || "";
        body.appendChild(strong);

        const chips = document.createElement("div");
        chips.className = "action-chips";
        const verb = command.verb ? String(command.verb) : "";
        const object = command.object ? String(command.object) : "";
        const recipient = command.recipient ? String(command.recipient) : "";
        const value = command.value ? String(command.value) : "";
        if (verb) chips.appendChild(makeChip(verb));
        if (object) chips.appendChild(makeChip(object, true));
        if (value) chips.appendChild(makeChip(`= ${value}`));
        if (recipient) chips.appendChild(makeChip(`→ ${recipient}`, true));
        if (chips.childNodes.length) body.appendChild(chips);

        item.append(input, body);
        item.addEventListener("click", (event) => {
          if (event.target !== input) {
            input.checked = !input.checked;
            updateSaveLabel();
          }
        });
        els.actionList.appendChild(item);
      });
      els.noActions.hidden = true;
    } else {
      els.actionList.hidden = true;
      els.noActions.hidden = false;
    }
    els.saveBtn.disabled = false;
    updateSaveLabel();
  }

  function makeChip(text, accent = false) {
    const chip = document.createElement("span");
    chip.className = accent ? "chip chip--accent" : "chip";
    chip.textContent = text;
    return chip;
  }

  function checkedCommands() {
    if (!state.preview?.commands?.length) return [];
    return $$("#actionList input[type='checkbox']")
      .filter((input) => input.checked)
      .map((input) => state.preview.commands[Number(input.dataset.index)]);
  }

  function updateSaveLabel() {
    const count = $$("#actionList input[type='checkbox']").filter((input) => input.checked).length;
    const prefix = state.editingId ? "Actualizar nota" : "Guardar nota";
    els.saveBtn.textContent = count ? `${prefix} · ${count} ${count === 1 ? "acción" : "acciones"}` : prefix;
  }

  function setAllActions(checked) {
    $$("#actionList input[type='checkbox']").forEach((input) => {
      input.checked = checked;
    });
    updateSaveLabel();
  }

  async function analyze() {
    const text = els.noteText.value.trim();
    if (!text) {
      toast("Escribí o dictá una consulta antes de analizar.", true);
      return;
    }
    if (state.busy) return;
    state.busy = true;
    els.analyzeBtn.disabled = true;
    const originalLabel = els.analyzeBtn.textContent;
    els.analyzeBtn.textContent = "Analizando…";
    try {
      const result = await api("/api/process", { method: "POST", body: { text } });
      renderPreview(result);
    } catch (error) {
      toast(error.message, true);
    } finally {
      state.busy = false;
      els.analyzeBtn.disabled = false;
      els.analyzeBtn.textContent = originalLabel;
    }
  }

  async function saveNote(event) {
    event?.preventDefault();
    const text = els.noteText.value.trim();
    if (!text) {
      toast("La nota está vacía.", true);
      return;
    }
    const patientId = els.patientSelect.value || null;
    const payload = {
      cleaned_text: text,
      summary: state.preview?.summary || "",
      priority: state.preview?.priority || "normal",
      tags: state.preview?.topics || [],
      commands: checkedCommands(),
      patient_id: patientId,
      title: state.preview?.title || firstLineTitle(text),
    };

    const editingId = state.editingId;
    els.saveBtn.disabled = true;
    try {
      if (editingId) {
        await api(`/api/notes/${editingId}`, { method: "PATCH", body: payload, workspaceId: state.workspaceId });
        toast("Nota actualizada.");
      } else {
        await api("/api/notes", { method: "POST", body: payload, workspaceId: state.workspaceId });
        toast("Nota guardada.");
      }
      resetComposer();
      await loadNotes();
      await loadPatients();
    } catch (error) {
      toast(error.message, true);
      els.saveBtn.disabled = false;
    }
  }

  async function deleteNote(noteId) {
    const note = state.notes.find((item) => item.id === noteId);
    if (!note) return;
    if (!window.confirm(`¿Eliminar la nota “${note.title}”? Esta acción no se puede deshacer.`)) return;
    try {
      await api(`/api/notes/${noteId}`, { method: "DELETE", workspaceId: state.workspaceId });
      if (state.editingId === noteId) resetComposer();
      await loadNotes();
      toast("Nota eliminada.");
    } catch (error) {
      toast(error.message, true);
    }
  }

  /* ---------- Formularios ---------- */

  function switchTab(which) {
    const isRegister = which === "register";
    els.tabRegister.classList.toggle("is-active", isRegister);
    els.tabLogin.classList.toggle("is-active", !isRegister);
    els.tabRegister.setAttribute("aria-selected", String(isRegister));
    els.tabLogin.setAttribute("aria-selected", String(!isRegister));
    els.registerForm.hidden = !isRegister;
    els.loginForm.hidden = isRegister;
    setMessage(els.registerMsg, "");
    setMessage(els.loginMsg, "");
    (isRegister ? els.registerForm : els.loginForm).querySelector("input")?.focus();
  }

  async function handleRegister(event) {
    event.preventDefault();
    const button = els.registerForm.querySelector("button[type='submit']");
    button.disabled = true;
    setMessage(els.registerMsg, "");
    try {
      const payload = await api("/api/auth/register", {
        method: "POST",
        body: {
          full_name: $("#regName").value.trim(),
          email: $("#regEmail").value.trim(),
          password: $("#regPassword").value,
        },
      });
      els.registerForm.reset();
      enterApp(payload);
    } catch (error) {
      setMessage(els.registerMsg, error.message);
    } finally {
      button.disabled = false;
    }
  }

  async function handleLogin(event) {
    event.preventDefault();
    const button = els.loginForm.querySelector("button[type='submit']");
    button.disabled = true;
    setMessage(els.loginMsg, "");
    try {
      const payload = await api("/api/auth/login", {
        method: "POST",
        body: {
          email: $("#loginEmail").value.trim(),
          password: $("#loginPassword").value,
        },
      });
      els.loginForm.reset();
      enterApp(payload);
    } catch (error) {
      setMessage(els.loginMsg, error.message);
    } finally {
      button.disabled = false;
    }
  }

  function openWorkspaceDialog() {
    els.workspaceMsg.textContent = "";
    els.workspaceForm.querySelector("button[type='submit']").disabled = false;
    els.workspaceNameInput.value = "";
    els.workspaceDialog.showModal();
    els.workspaceNameInput.focus();
  }

  async function handleWorkspaceSubmit(event) {
    event.preventDefault();
    const name = els.workspaceNameInput.value.trim();
    if (name.length < 2) {
      setMessage(els.workspaceMsg, "Indica un nombre para el espacio.");
      return;
    }
    els.workspaceForm.querySelector("button[type='submit']").disabled = true;
    try {
      await createWorkspace(name);
    } catch (error) {
      setMessage(els.workspaceMsg, error.message);
      els.workspaceForm.querySelector("button[type='submit']").disabled = false;
    }
  }

  /* ---------- Eventos ---------- */

  function bindEvents() {
    els.tabRegister.addEventListener("click", () => switchTab("register"));
    els.tabLogin.addEventListener("click", () => switchTab("login"));
    els.registerForm.addEventListener("submit", handleRegister);
    els.loginForm.addEventListener("submit", handleLogin);

    $("#heroRegister").addEventListener("click", () => {
      switchTab("register");
      $("#signin").scrollIntoView({ behavior: "smooth", block: "start" });
      setTimeout(() => $("#regName").focus(), 350);
    });
    $("#signin").addEventListener("click", (event) => {
      if (event.target === event.currentTarget) switchTab("login");
    });

    els.workspaceSelect.addEventListener("change", (event) => changeWorkspace(event.target.value));
    els.logoutBtn.addEventListener("click", logout);
    els.newWorkspaceBtn.addEventListener("click", openWorkspaceDialog);
    els.workspaceCancel.addEventListener("click", () => els.workspaceDialog.close());
    els.workspaceForm.addEventListener("submit", handleWorkspaceSubmit);

    els.noteText.addEventListener("input", () => {
      if (!state.editingId) els.saveBtn.disabled = els.noteText.value.trim().length === 0;
    });
    els.analyzeBtn.addEventListener("click", analyze);
    els.cancelEditBtn.addEventListener("click", () => {
      resetComposer();
      loadPatients();
    });
    els.noteForm.addEventListener("submit", saveNote);
    els.confirmAllBtn.addEventListener("click", () => setAllActions(true));
    els.clearAllBtn.addEventListener("click", () => setAllActions(false));

    els.notesList.addEventListener("click", (event) => {
      const button = event.target.closest("button[data-action]");
      if (!button) return;
      const noteId = Number(button.dataset.id);
      if (button.dataset.action === "edit") startEdit(noteId);
      if (button.dataset.action === "delete") deleteNote(noteId);
    });
  }

  /* ---------- Arranque ---------- */

  function init() {
    bindEvents();
    resetComposer();
    boot();
  }

  init();
})();
