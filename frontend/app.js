/*

 * Underwriting review console (proof of concept).

 * Renders with DOM APIs only (no innerHTML), because agent output is untrusted text.

 * Sign-in: dev headers locally, or Keycloak (OpenID Connect, Authorization Code with PKCE).

 * Mock data is labelled wherever it appears.

 */

(() => {

  "use strict";



  const DECISION_LABELS = { approve: "Approve", modify: "Modify", reject: "Reject" };

  const STATUS_LABELS = {

    uploaded: "Uploaded",

    processing: "Processing",

    review_ready: "Ready for review",

    partial_review_ready: "Partial: review with caution",

    failed: "Failed",

    decided: "Decision recorded",

  };

  const PENDING = new Set(["uploaded", "processing"]);

  const AGENTS = ["retrieval", "risk", "compliance", "synthesis"];

  const AGENT_LABELS = { retrieval: "Retrieval", risk: "Risk", compliance: "Compliance", synthesis: "Synthesis" };

  const DOC_TYPE_LABELS = { policy: "Policy", historical_case: "Historical case" };



  const state = {

    config: null,

    mode: "dev_headers",

    token: sessionStorage.getItem("uw.token") || "",

    reviewerId: sessionStorage.getItem("uw.reviewerId") || "",

    role: sessionStorage.getItem("uw.role") || "underwriter",

    who: null,

    dataOrigin: "unknown",

    timer: null,

  };

  const view = document.getElementById("view");

  const identity = document.getElementById("identity");



  // ---------- DOM helpers ----------

  function h(tag, attrs, ...children) {

    const node = document.createElement(tag);

    for (const [key, value] of Object.entries(attrs || {})) {

      if (value === null || value === undefined || value === false) continue;

      if (key === "class") node.className = value;

      else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);

      else node.setAttribute(key, value === true ? "" : String(value));

    }

    for (const child of children.flat()) {

      if (child === null || child === undefined || child === false) continue;

      node.append(child instanceof Node ? child : document.createTextNode(String(child)));

    }

    return node;

  }



  function setView(...nodes) {

    view.replaceChildren(...nodes.flat().filter(Boolean));

  }



  function badge(text, tone) {

    return h("span", { class: tone ? `badge ${tone}` : "badge" }, text);

  }



  function statusBadge(status) {

    const tones = { review_ready: "ok", partial_review_ready: "warn", failed: "bad", decided: "accent", processing: "muted", uploaded: "muted" };

    return badge(STATUS_LABELS[status] || status, tones[status]);

  }



  function agentBadge(status) {

    const tones = { succeeded: "ok", partial: "warn", failed: "bad", timed_out: "bad", malformed: "bad", not_run: "muted" };

    return badge(String(status || "not_run").replaceAll("_", " "), tones[status] || "muted");

  }



  function riskBadge(category) {

    const tones = { low: "ok", medium: "warn", high: "bad", undetermined: "muted" };

    return badge(category, tones[category] || "muted");

  }



  function severityBadge(severity) {

    const tones = { low: "muted", medium: "warn", high: "bad", critical: "bad" };

    return badge(severity, tones[severity] || "muted");

  }



  function formatDate(iso) {

    return iso ? new Date(iso).toLocaleString() : "not recorded";

  }



  function formatBytes(bytes) {

    if (bytes < 1024) return `${bytes} B`;

    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;

    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;

  }



  function notice(kind, title, body) {

    return h("div", { class: `notice ${kind}`, role: kind === "error" ? "alert" : "status" },

      h("p", { class: "notice-title" }, title),

      body ? h("p", {}, body) : null);

  }



  function loading(text) {

    return h("div", { class: "loading", role: "status" }, h("span", { class: "pulse", "aria-hidden": "true" }), text);

  }



  function section(title, ...children) {

    return h("section", { class: "panel" }, h("h2", {}, title), ...children);

  }



  function table(headers, rows) {

    return h("div", { class: "table-wrap" },

      h("table", {},

        h("thead", {}, h("tr", {}, headers.map((text) => h("th", { scope: "col" }, text)))),

        h("tbody", {}, rows)));

  }



  function showFeedback(node, kind, text) {

    node.replaceChildren(notice(kind, text));

  }



  function listBlock(title, items, render) {

    if (!items || !items.length) return null;

    return h("div", { class: "block" }, h("h3", {}, title), h("ul", { class: "plain" }, items.map(render)));

  }



  // ---------- API ----------

  class ApiError extends Error {

    constructor(status, code, message) {

      super(message);

      this.status = status;

      this.code = code;

    }

  }



  async function api(path, options = {}) {

    const headers = {};

    if (state.mode === "keycloak") {

      if (state.token) headers.Authorization = `Bearer ${state.token}`;

    } else {

      headers["X-Reviewer-Role"] = state.role;

      if (state.reviewerId) headers["X-Reviewer-Id"] = state.reviewerId;

    }

    let body;

    if (options.json !== undefined) {

      headers["Content-Type"] = "application/json";

      body = JSON.stringify(options.json);

    } else if (options.form) {

      body = options.form;

    }

    let response;

    try {

      response = await fetch(path, { method: options.method || "GET", headers, body });

    } catch (_error) {

      throw new ApiError(0, "NETWORK", "The backend could not be reached. Check that the server is running.");

    }

    if (response.status === 401 && state.mode === "keycloak") {

      // Session expired or revoked: drop the token and let the next load start a fresh sign-in.

      sessionStorage.removeItem("uw.token");

      location.reload();

      throw new ApiError(401, "UNAUTHENTICATED", "Your session has expired. Signing you in again.");

    }

    const text = await response.text();

    let data = null;

    if (text) {

      try { data = JSON.parse(text); } catch (_error) { data = null; }

    }

    if (!response.ok) {

      const info = (data && data.error) || {};

      throw new ApiError(response.status, info.code || "HTTP_ERROR", info.message || `Request failed (HTTP ${response.status}).`);

    }

    return data;

  }



  async function publicGet(path) {

    const response = await fetch(path);

    const data = await response.json();

    if (!response.ok) throw new ApiError(response.status, (data.error || {}).code, (data.error || {}).message);

    return data;

  }



  // ---------- Keycloak sign-in (Authorization Code with PKCE) ----------

  function base64url(bytes) {

    let text = "";

    for (const byte of bytes) text += String.fromCharCode(byte);

    return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

  }



  function randomString(byteLength) {

    const bytes = new Uint8Array(byteLength);

    crypto.getRandomValues(bytes);

    return base64url(bytes);

  }



  async function pkceChallenge(verifier) {

    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));

    return base64url(new Uint8Array(digest));

  }



  function keycloakBase(cfg) {

    return `${cfg.base_url.replace(/\/$/, "")}/realms/${encodeURIComponent(cfg.realm)}/protocol/openid-connect`;

  }



  async function beginLogin(cfg) {

    const verifier = randomString(48);

    const stateValue = randomString(16);

    sessionStorage.setItem("uw.pkce", verifier);

    sessionStorage.setItem("uw.state", stateValue);

    const params = new URLSearchParams({

      client_id: cfg.client_id,

      redirect_uri: cfg.redirect_uri,

      response_type: "code",

      scope: "openid profile email",

      code_challenge: await pkceChallenge(verifier),

      code_challenge_method: "S256",

      state: stateValue,

    });

    location.assign(`${keycloakBase(cfg)}/auth?${params.toString()}`);

  }



  async function completeLogin(cfg, code, returnedState) {

    if (!returnedState || returnedState !== sessionStorage.getItem("uw.state")) {

      throw new Error("The sign-in response did not match this browser session. Try signing in again.");

    }

    const body = new URLSearchParams({

      grant_type: "authorization_code",

      client_id: cfg.client_id,

      code,

      redirect_uri: cfg.redirect_uri,

      code_verifier: sessionStorage.getItem("uw.pkce") || "",

    });

    const response = await fetch(`${keycloakBase(cfg)}/token`, {

      method: "POST",

      headers: { "Content-Type": "application/x-www-form-urlencoded" },

      body,

    });

    if (!response.ok) throw new Error("Sign-in could not be completed. Try again.");

    const tokens = await response.json();

    state.token = tokens.access_token;

    sessionStorage.setItem("uw.token", state.token);

    sessionStorage.removeItem("uw.pkce");

    sessionStorage.removeItem("uw.state");

  }



  function signOut(cfg) {

    sessionStorage.removeItem("uw.token");

    const params = new URLSearchParams({ client_id: cfg.client_id, post_logout_redirect_uri: cfg.logout_uri });

    location.assign(`${keycloakBase(cfg)}/logout?${params.toString()}`);

  }



  // ---------- Identity bar ----------

  function renderIdentity() {

    identity.replaceChildren();

    if (state.mode === "keycloak") {

      const who = state.who;

      identity.append(

        h("div", { class: "who" },

          h("span", {}, "Signed in as ", h("strong", {}, who ? who.reviewer_id : "…")),

          badge(state.role === "underwriter" ? "Underwriter" : "Viewer", state.role === "underwriter" ? "accent" : "muted"),

          h("button", { class: "btn", type: "button", onclick: () => signOut(state.config.keycloak) }, "Sign out")));

      return;

    }

    const idInput = h("input", { type: "text", maxlength: "64", placeholder: "e.g. uw-001", autocomplete: "off", value: state.reviewerId, "aria-label": "Reviewer ID" });

    const roleSelect = h("select", { "aria-label": "Reviewer role" },

      h("option", { value: "underwriter", selected: state.role === "underwriter" }, "Underwriter"),

      h("option", { value: "viewer", selected: state.role === "viewer" }, "Viewer"));

    idInput.addEventListener("change", () => {

      state.reviewerId = idInput.value.trim();

      sessionStorage.setItem("uw.reviewerId", state.reviewerId);

      route();

    });

    roleSelect.addEventListener("change", () => {

      state.role = roleSelect.value;

      sessionStorage.setItem("uw.role", state.role);

      route();

    });

    identity.append(h("div", { class: "identity-dev" },

      h("label", {}, "Reviewer ID", idInput),

      h("label", {}, "Role", roleSelect)));

  }



  // ---------- Routing and polling ----------

  function stopPolling() {

    if (state.timer) {

      clearTimeout(state.timer);

      state.timer = null;

    }

  }



  function schedule(callback, ms = 1500) {

    stopPolling();

    state.timer = setTimeout(callback, ms);

  }



  function route() {

    stopPolling();

    const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);

    const active = parts[0] === "assessments" ? "assessments" : parts[0] === "knowledge" ? "knowledge" : "new";

    document.querySelectorAll("[data-nav]").forEach((link) => {

      link.classList.toggle("active", link.dataset.nav === active);

    });

    if (parts[0] === "assessments" && parts[1]) return showDetail(decodeURIComponent(parts[1]));

    if (parts[0] === "assessments") return showHistory();

    if (parts[0] === "knowledge") return showKnowledge();

    return showUpload();

  }



  // ---------- Upload page ----------



function showUpload() {

  const feedback = h("div", { class: "feedback", role: "status" });



  const applicationInput = h("input", {

    type: "file", id: "application", name: "application",

    accept: ".pdf,.txt,.json", required: true

  });



  const supportingInput = h("input", {

    type: "file", id: "supporting", name: "supporting",

    accept: ".pdf,.txt,.json", multiple: true

  });



  const policyStartDate = h("input", {

    type: "date", id: "policy-start-date", required: true

  });



  const treatmentDate = h("input", {

    type: "date", id: "treatment-date", required: true

  });



  const coverageMonths = h("input", {

    type: "number", id: "coverage-months",

    min: "0", step: "any", required: true,

    placeholder: "e.g. 12"

  });



  const accidentSelect = h("select", {

    id: "is-accident", required: true

  },

    h("option", { value: "", selected: true, disabled: true }, "Select an option"),

    h("option", { value: "true" }, "Yes"),

    h("option", { value: "false" }, "No")

  );



  const hospitalizationDays = h("input", {

    type: "number", id: "hospitalization-days",

    min: "0", step: "1", required: true,

    placeholder: "e.g. 5"

  });



  const recoverySelect = h("select", {

    id: "recovery-benefit", required: true

  },

    h("option", { value: "", selected: true, disabled: true }, "Select an option"),

    h("option", { value: "true" }, "Yes"),

    h("option", { value: "false" }, "No")

  );



  const submit = h("button", {

    type: "submit", class: "btn primary"

  }, "Submit for analysis");



  async function onSubmit(event) {

    event.preventDefault();

    feedback.replaceChildren();



    const file = applicationInput.files[0];



    if (!file) {

      return showFeedback(feedback, "error", "Choose an application file first.");

    }



    if (

      !policyStartDate.value ||

      !treatmentDate.value ||

      coverageMonths.value === "" ||

      accidentSelect.value === "" ||

      hospitalizationDays.value === "" ||

      recoverySelect.value === ""

    ) {

      return showFeedback(feedback, "error", "Please complete all six applicant fields.");

    }



    if (

      Number(coverageMonths.value) < 0 ||

      !Number.isFinite(Number(coverageMonths.value)) ||

      !Number.isInteger(Number(hospitalizationDays.value)) ||

      Number(hospitalizationDays.value) < 0

    ) {

      return showFeedback(feedback, "error", "Enter valid coverage months and hospitalization days.");

    }



    const formData = new FormData();

    formData.append("application", file);



    for (const item of supportingInput.files) {

      formData.append("supporting", item);

    }



    formData.append("policy_start_date", policyStartDate.value);

    formData.append("treatment_date", treatmentDate.value);

    formData.append("continuous_coverage_months", coverageMonths.value);

    formData.append("is_accident", accidentSelect.value);

    formData.append("hospitalization_days", hospitalizationDays.value);

    formData.append("recovery_benefit_opted", recoverySelect.value);



    submit.disabled = true;

    showFeedback(feedback, "info", "Uploading and creating the assessment...");



    try {

      const created = await api("/applications/upload", {

        method: "POST",

        form: formData

      });



      location.hash = `#/assessments/${encodeURIComponent(created.assessment_id)}`;

    } catch (error) {

      showFeedback(feedback, "error", error.message);

      submit.disabled = false;

    }

  }



  setView(

    h("header", { class: "page-head" },

      h("p", { class: "eyebrow" }, "Underwriting workspace"),

      h("h1", {}, "New application"),

      h("p", { class: "lede" },

        "Upload an application, enter applicant details, and generate an AI-assisted underwriting assessment for human review.")

    ),



    notice(

      "warn",

      "Synthetic or approved data only",

      "Do not upload real customer or policyholder information unless authorised for this environment."

    ),



    h("form", {

      class: "panel",

      onsubmit: onSubmit,

      novalidate: true

    },



      h("h2", {}, "Applicant information"),



      h("div", { class: "field" },

        h("label", { for: "policy-start-date" }, "Policy start date"),

        policyStartDate

      ),



      h("div", { class: "field" },

        h("label", { for: "treatment-date" }, "Treatment date"),

        treatmentDate

      ),



      h("div", { class: "field" },

        h("label", { for: "coverage-months" }, "Continuous coverage (months)"),

        coverageMonths

      ),



      h("div", { class: "field" },

        h("label", { for: "is-accident" }, "Is this an accident case?"),

        accidentSelect

      ),



      h("div", { class: "field" },

        h("label", { for: "hospitalization-days" }, "Hospitalization days"),

        hospitalizationDays

      ),



      h("div", { class: "field" },

        h("label", { for: "recovery-benefit" }, "Recovery benefit opted?"),

        recoverySelect

      ),



      h("hr", {}),



      h("h2", {}, "Documents"),



      h("div", { class: "field" },

        h("label", { for: "application" }, "Application document"),

        applicationInput,

        h("p", { class: "hint" }, "Required. PDF, TXT, or JSON. Up to 10 MB.")

      ),



      h("div", { class: "field" },

        h("label", { for: "supporting" }, "Supporting documents"),

        supportingInput,

        h("p", { class: "hint" }, "Optional. Up to 5 files.")

      ),



      feedback,

      h("div", {}, submit)

    )

  );

}



  // ---------- History page ----------

  async function showHistory() {

    setView(

      h("header", { class: "page-head" }, h("p", { class: "eyebrow" }, "Review queue"), h("h1", {}, "Assessments")),

      loading("Loading assessments…"));

    try {

      const data = await api("/assessments?limit=50");

      if (!data.items.length) {

        return setView(

          h("header", { class: "page-head" }, h("p", { class: "eyebrow" }, "Review queue"), h("h1", {}, "Assessments")),

          h("div", { class: "empty" },

            h("p", { class: "lede" }, "No assessments yet."),

            h("p", { class: "muted" }, "Upload an application to create the first one."),

            h("a", { href: "#/new" }, "Start a new application")));

      }

      const rows = data.items.map((item) =>

        h("tr", {},

          h("td", {}, h("a", { href: `#/assessments/${encodeURIComponent(item.assessment_id)}`, class: "mono" }, item.assessment_id)),

          h("td", {}, statusBadge(item.status)),

          h("td", {}, String(item.documents.length)),

          h("td", {}, String(item.report_versions.length)),

          h("td", {}, formatDate(item.created_at)),

          h("td", {}, item.decision ? DECISION_LABELS[item.decision.decision] : "—")));

      setView(

        h("header", { class: "page-head" }, h("p", { class: "eyebrow" }, "Review queue"), h("h1", {}, "Assessments")),

        section("Recent assessments", table(["Assessment ID", "Status", "Documents", "Report versions", "Created", "Decision"], rows)));

    } catch (error) {

      setView(notice("error", "Could not load assessments.", error.message));

    }

  }



  // ---------- Knowledge page ----------

  async function showKnowledge() {

    setView(

      h("header", { class: "page-head" }, h("p", { class: "eyebrow" }, "Retrieval sources"), h("h1", {}, "Approved knowledge files")),

      loading("Loading knowledge files…"));

    let files = [];

    try {

      files = (await api("/knowledge/files")).items;

    } catch (error) {

      return setView(notice("error", "Could not load knowledge files.", error.message));

    }

    const rows = files.map((file) =>

      h("tr", {},

        h("td", {}, file.original_filename),

        h("td", {}, DOC_TYPE_LABELS[file.document_type] || file.document_type),

        h("td", {}, file.approval_reference),

        h("td", {}, file.approved_by),

        h("td", {}, formatBytes(file.size_bytes)),

        h("td", {}, h("span", { class: "mono" }, `${file.sha256.slice(0, 16)}…`)),

        h("td", {}, formatDate(file.uploaded_at))));

    const listing = files.length

      ? table(["File", "Type", "Approval reference", "Approved by", "Size", "SHA-256", "Registered"], rows)

      : h("p", { class: "muted" }, "No knowledge files have been registered yet.");



    const feedback = h("div", { class: "feedback", role: "status" });

    const fileInput = h("input", { type: "file", id: "kb-file", name: "file", accept: ".pdf,.txt,.json", required: true });

    const typeSelect = h("select", { id: "kb-type", name: "document_type", "aria-label": "Document type" },

      h("option", { value: "policy" }, "Policy"),

      h("option", { value: "historical_case" }, "Historical case"));

    const approvalInput = h("input", { type: "text", id: "kb-approval", name: "approval_reference", maxlength: "100", placeholder: "e.g. GOV-2026-014", required: true });

    const approverInput = h("input", { type: "text", id: "kb-approver", name: "approved_by", maxlength: "64", placeholder: "e.g. governance.lead", value: state.reviewerId, required: true });

    const submit = h("button", { type: "submit", class: "btn primary" }, "Register approved file");



    async function onSubmit(event) {

      event.preventDefault();

      feedback.replaceChildren();

      if (!fileInput.files[0]) return showFeedback(feedback, "error", "Choose a file first.");

      const formData = new FormData();

      formData.append("file", fileInput.files[0]);

      formData.append("document_type", typeSelect.value);

      formData.append("approval_reference", approvalInput.value.trim());

      formData.append("approved_by", approverInput.value.trim());

      submit.disabled = true;

      try {

        await api("/knowledge/files", { method: "POST", form: formData });

        showKnowledge();

      } catch (error) {

        showFeedback(feedback, "error", error.message);

        submit.disabled = false;

      }

    }



    const canUpload = state.role === "underwriter";

    setView(

      h("header", { class: "page-head" }, h("p", { class: "eyebrow" }, "Retrieval sources"), h("h1", {}, "Approved knowledge files")),

      notice("info", "Only approved material", "Register policies and historical cases only after governance approval. Each file records its approval reference and approver."),

      section("Registered files", listing),

      canUpload

        ? section("Register an approved file",

            h("form", { onsubmit: onSubmit, novalidate: true },

              h("div", { class: "field" }, h("label", { for: "kb-file" }, "File"), fileInput),

              h("div", { class: "field" }, h("label", { for: "kb-type" }, "Document type"), typeSelect),

              h("div", { class: "field" }, h("label", { for: "kb-approval" }, "Approval reference"), approvalInput),

              h("div", { class: "field" }, h("label", { for: "kb-approver" }, "Approved by"), approverInput),

              feedback,

              h("div", {}, submit)))

        : notice("info", "Read-only", "Your role is viewer. Only underwriters can register knowledge files."));

  }



  // ---------- Detail page ----------

  function detailHeader(a) {

    return h("header", { class: "page-head" },

      h("p", { class: "eyebrow" }, "Assessment"),

      h("h1", {}, h("span", { class: "mono" }, a.assessment_id)),

      h("div", { class: "meta-row" },

        statusBadge(a.status),

        a.data_origin === "mock" ? badge("MOCK DATA", "mock") : null,

        h("span", { class: "muted" }, `Created ${formatDate(a.created_at)} · Updated ${formatDate(a.updated_at)}`)),

      h("a", { href: "#/assessments", class: "back" }, "← All assessments"));

  }



  function versionsBar(a, selected) {

    if (!a.report_versions.length) return null;

    return h("div", { class: "version-bar", role: "group", "aria-label": "Report versions" },

      h("span", { class: "muted" }, "Report version:"),

      a.report_versions.map((version) =>

        h("button", {

          type: "button",

          class: "version-btn",

          "aria-pressed": String(version.version === selected),

          onclick: () => showDetail(a.assessment_id, { version: version.version }),

        }, `v${version.version} · ${version.report_status}`)));

  }



  function runControl(a) {

    if (state.role !== "underwriter") return null;

    if (a.status === "decided") return null;

    const button = h("button", { type: "button", class: "btn" }, a.report_versions.length ? "Run analysis again" : "Run analysis");

    button.addEventListener("click", async () => {

      button.disabled = true;

      try {

        await api(`/assessments/${encodeURIComponent(a.assessment_id)}/runs`, { method: "POST" });

        showDetail(a.assessment_id, { flash: "A new analysis run has started. The page refreshes automatically." });

      } catch (error) {

        button.disabled = false;

        setView(notice("error", "The analysis could not be started.", error.message));

      }

    });

    return h("div", { class: "actions" }, button, h("p", { class: "hint" }, "Runs create a new report version. Earlier versions stay available."));

  }



  function documentsSection(documents) {

    const rows = documents.map((doc) =>

      h("tr", {},

        h("td", {}, doc.original_filename),

        h("td", {}, doc.role),

        h("td", {}, formatBytes(doc.size_bytes)),

        h("td", {}, h("span", { class: "mono" }, `${doc.sha256.slice(0, 16)}…`)),

        h("td", {}, formatDate(doc.uploaded_at))));

    return section("Documents", table(["File", "Role", "Size", "SHA-256", "Uploaded"], rows));

  }



  function agentsStrip(statuses) {

    return h("div", { class: "agent-strip", "aria-label": "Agent status" },

      AGENTS.map((name) =>

        h("div", { class: "agent-card" },

          h("span", { class: "eyebrow" }, AGENT_LABELS[name]),

          agentBadge(statuses[name] || "not_run"))));

  }



  function riskBody(risk) {

    if (!risk) return notice("warn", "Risk analysis unavailable", "The Risk Agent did not return a result. Do not rely on a score for this assessment.");

    return h("div", {},

      h("div", { class: "score-row" },

        h("div", { class: "score", "aria-label": "Risk score" }, risk.score === null ? "—" : String(risk.score)),

        h("div", {}, riskBadge(risk.category), " ",

          risk.calibrated ? badge("Calibrated", "ok") : badge("Not calibrated", "muted"))),

      listBlock("Reasons", risk.reasons, (reason) =>

        h("li", {},

          h("span", { class: "mono" }, reason.rule_id), " ", reason.description,

          reason.evidence_refs.length ? h("p", { class: "hint" }, `Evidence: ${reason.evidence_refs.join(", ")}`) : null)));

  }



  function complianceBody(compliance) {

    if (!compliance) return notice("warn", "Compliance findings unavailable", "The Compliance Agent did not return a result.");

    const tones = { compliant: "ok", non_compliant: "bad", incomplete: "warn", undetermined: "muted" };

    return h("div", {},

      h("p", {}, "Outcome: ", badge(compliance.outcome.replaceAll("_", " "), tones[compliance.outcome] || "muted")),

      listBlock("Missing documents", compliance.missing_documents, (item) => h("li", {}, item)),

      listBlock("Missing fields", compliance.missing_fields, (item) => h("li", {}, item)),

      compliance.violations.length

        ? table(["Rule", "Severity", "Rationale", "Remediation"],

            compliance.violations.map((v) =>

              h("tr", {},

                h("td", {}, h("span", { class: "mono" }, v.rule_id)),

                h("td", {}, severityBadge(v.severity)),

                h("td", {}, v.rationale),

                h("td", {}, v.remediation || "—"))))

        : h("p", { class: "muted" }, "No rule violations were reported."));

  }



  function evidenceBody(passages) {

    if (!passages.length) return notice("info", "No evidence passages", "No passages were returned for this report version.");

    return h("div", {},

      h("p", { class: "hint" }, "Each passage shows the source document and location it came from. Passages marked MOCK are synthetic placeholders."),

      passages.map((passage) =>

        h("article", { class: "passage" },

          h("p", { class: "hint" },

            h("span", { class: "mono" }, passage.citation.source_document_id),

            ` · page ${passage.citation.page ?? "n/a"}`,

            passage.citation.section ? ` · ${passage.citation.section}` : "",

            passage.relevance_score !== null ? ` · relevance ${passage.relevance_score}` : ""),

          h("p", { class: "text" }, passage.text),

          passage.text.startsWith("MOCK") ? badge("MOCK", "mock") : null)));

  }



  function issuesBody(report) {

    const nodes = [];

    if (report.unresolved_issues.length) {

      nodes.push(listBlock("Unresolved issues", report.unresolved_issues, (issue) =>

        h("li", {}, h("span", { class: "badge muted" }, issue.source), " ", issue.description)));

    } else {

      nodes.push(h("p", { class: "muted" }, "No unresolved issues were reported."));

    }

    nodes.push(listBlock("Limitations", report.limitations, (item) => h("li", {}, item)));

    nodes.push(listBlock("Disagreements between agents", report.disagreements, (item) => h("li", {}, item)));

    return h("div", {}, nodes);

  }



  function reportSections(report) {

    const nodes = [];

    if (report.status === "partial") {

      nodes.push(notice("warn", "Partial report", "One or more analysis steps did not complete or cited unmatched evidence. Read the unresolved issues before deciding."));

    }

    if (report.data_origin === "mock") {

      nodes.push(notice("info", "Mock report", "Every output in this report was generated by mock agents for development."));

    }

    nodes.push(

      section("Summary and findings",

        h("p", { class: "lede" }, report.executive_summary),

        report.findings.length

          ? h("div", {}, report.findings.map((finding) =>

              h("article", { class: "passage" },

                h("h3", {}, finding.title),

                h("p", {}, finding.detail),

                h("p", { class: "hint" }, finding.evidence_refs.length ? `Evidence: ${finding.evidence_refs.join(", ")}` : "No evidence linked."))))

          : h("p", { class: "muted" }, "No findings were reported."),

        h("p", {}, h("strong", {}, "Recommendation for review: "), report.recommendation_for_review),

        h("p", { class: "hint" }, report.disclaimer)),

      section("Risk analysis", riskBody(report.risk)),

      section("Compliance findings", complianceBody(report.compliance)),

      section("Evidence and citations", evidenceBody(report.evidence)),

      section("Unresolved issues and limitations", issuesBody(report)));

    return nodes;

  }



  function decisionCard(decision) {

    return h("div", { class: "decided" },

      h("p", { class: "lede" }, `${DECISION_LABELS[decision.decision]} recorded`),

      h("p", {}, decision.rationale),

      decision.modified_recommendation ? h("p", {}, h("strong", {}, "Replacement recommendation: "), decision.modified_recommendation) : null,

      h("p", { class: "hint" }, `By ${decision.reviewer_id} · ${formatDate(decision.decided_at)} · Report v${decision.report_version}`));

  }



  function decisionForm(a) {

    const feedback = h("div", { class: "feedback", role: "status" });

    const submit = h("button", { type: "submit", class: "btn primary" }, "Record decision");

    const modified = h("textarea", { name: "modified_recommendation", rows: 3, maxlength: 2000, hidden: true, "aria-label": "Replacement recommendation", placeholder: "The replacement recommendation for this file" });

    const rationale = h("textarea", { name: "rationale", rows: 4, maxlength: 2000, "aria-label": "Rationale", placeholder: "Your reasoning. This is stored in the audit trail." });

    const acknowledge = h("input", { type: "checkbox", name: "acknowledge_limitations", id: "ack" });



    const choices = Object.keys(DECISION_LABELS).map((value) =>

      h("label", { class: "choice" },

        h("input", {

          type: "radio", name: "decision", value,

          onchange: () => {

            const needsText = value === "modify";

            modified.hidden = !needsText;

            modified.toggleAttribute("required", needsText);

          },

        }),

        DECISION_LABELS[value]));



    const form = h("form", {

      class: "decision-form", novalidate: true,

      onsubmit: async (event) => {

        event.preventDefault();

        feedback.replaceChildren();

        const selected = form.querySelector('input[name="decision"]:checked');

        if (!selected) return showFeedback(feedback, "error", "Choose approve, modify, or reject.");

        const text = rationale.value.trim();

        if (text.length < 5) return showFeedback(feedback, "error", "Enter a rationale of at least five characters.");

        const decision = selected.value;

        const replacement = modified.value.trim();

        if (decision === "modify" && replacement.length < 5) return showFeedback(feedback, "error", "Modify requires a replacement recommendation.");

        if (a.status === "partial_review_ready" && !acknowledge.checked) return showFeedback(feedback, "error", "Confirm that you have read the unresolved issues and limitations.");

        submit.disabled = true;

        try {

          await api(`/assessments/${encodeURIComponent(a.assessment_id)}/decision`, {

            method: "POST",

            json: {

              decision,

              rationale: text,

              modified_recommendation: decision === "modify" ? replacement : null,

              acknowledge_limitations: acknowledge.checked,

            },

          });

          showDetail(a.assessment_id, { flash: "Decision recorded in the audit trail." });

        } catch (error) {

          showFeedback(feedback, "error", error.message);

          submit.disabled = false;

        }

      },

    },

      h("fieldset", { class: "field" }, h("legend", {}, "Decision"), h("div", {}, choices)),

      h("div", { class: "field" }, h("label", {}, "Rationale", rationale)),

      h("div", { class: "field" }, modified),

      a.status === "partial_review_ready"

        ? h("div", { class: "field" }, h("label", {}, acknowledge, " I have read the unresolved issues and limitations in this report."))

        : null,

      feedback,

      h("div", {}, submit));

    return form;

  }



  function decisionSection(a, report) {

    if (a.status === "decided" && a.decision) return section("Human decision", decisionCard(a.decision));

    if (!report) return section("Human decision", notice("info", "No decision yet", "A decision can be recorded once a report is available."));

    if (state.role !== "underwriter") return section("Human decision", notice("info", "Read-only", "Your role is viewer. Only underwriters can record decisions."));

    return section("Human decision",

      h("p", { class: "hint" }, "The platform supports your review. The decision and reasoning are yours and are recorded with your reviewer ID and the time."),

      decisionForm(a));

  }



  function auditSection(events) {

    if (!events.length) return section("Audit trail", h("p", { class: "muted" }, "No audit events are available."));

    const rows = events.map((event) =>

      h("tr", {},

        h("td", {}, formatDate(event.occurred_at)),

        h("td", {}, event.event_type.replaceAll("_", " ")),

        h("td", {}, event.actor),

        h("td", {}, Object.entries(event.details || {}).map(([key, value]) => `${key}: ${value}`).join(", ") || "—")));

    return section("Audit trail", table(["When", "Event", "Actor", "Details"], rows));

  }



  async function showDetail(id, options = {}) {

    setView(loading("Loading assessment…"));

    let assessment;

    try {

      assessment = await api(`/assessments/${encodeURIComponent(id)}`);

    } catch (error) {

      return setView(notice("error", "Could not load this assessment.", error.message));

    }



    if (PENDING.has(assessment.status)) {

      setView(

        detailHeader(assessment),

        notice("info", "Analysis in progress", "The agents are running. This page refreshes automatically."),

        loading("Waiting for results…"));

      schedule(() => showDetail(id));

      return;

    }



    const selected = options.version || (assessment.report_versions.length ? assessment.report_version : null);

    let report = null;

    let reportError = null;

    if (assessment.report_available) {

      try {

        report = await api(`/assessments/${encodeURIComponent(id)}/report${options.version ? `?version=${options.version}` : ""}`);

      } catch (error) {

        reportError = error;

      }

    }

    let events = [];

    try {

      events = (await api(`/assessments/${encodeURIComponent(id)}/audit`)).events;

    } catch (_error) {

      events = [];

    }



    const nodes = [];

    if (options.flash) nodes.push(notice("success", options.flash));

    nodes.push(detailHeader(assessment));

    if (assessment.status === "failed") {

      nodes.push(notice("error", `Analysis failed (${assessment.failure_code || "unknown"})`, assessment.failure_message || "No further detail was recorded."));

    }

    nodes.push(runControl(assessment), versionsBar(assessment, selected));

    nodes.push(documentsSection(assessment.documents), agentsStrip(assessment.agent_statuses));

    if (report) nodes.push(...reportSections(report));

    else if (reportError) nodes.push(notice("error", "The report could not be loaded.", reportError.message));

    nodes.push(decisionSection(assessment, report), auditSection(events));

    setView(...nodes.filter(Boolean));

  }



  // ---------- Bootstrap ----------

  async function loadHealth() {

    try {

      state.dataOrigin = (await publicGet("/health")).data_origin;

    } catch (_error) {

      state.dataOrigin = "unknown";

    }

    document.getElementById("mock-banner").hidden = state.dataOrigin !== "mock";

  }



  async function boot() {

    try {

      state.config = await publicGet("/config");

    } catch (error) {

      return setView(notice("error", "The backend is not reachable.", error.message || "Check that the server is running."));

    }

    state.mode = state.config.auth_mode;



    if (state.mode === "keycloak") {

      const cfg = state.config.keycloak;

      const params = new URLSearchParams(location.search);

      if (params.has("code")) {

        try {

          await completeLogin(cfg, params.get("code"), params.get("state"));

        } catch (error) {

          return setView(notice("error", "Sign-in failed.", error.message));

        }

        history.replaceState(null, "", location.pathname + location.hash);

      }

      if (!state.token) {

        return beginLogin(cfg);

      }

      try {

        state.who = await api("/me");

        state.role = state.who.role;

        state.reviewerId = state.who.reviewer_id;

      } catch (error) {

        return setView(notice("error", "Your session could not be verified.", error.message));

      }

    }



    renderIdentity();

    window.addEventListener("hashchange", route);

    loadHealth();

    route();

  }



  boot();

})();