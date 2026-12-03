"use strict";

const TOKEN_KEY = "campuspulse_demo_token";
const USER_KEY = "campuspulse_demo_user";
const state = {
  token: sessionStorage.getItem(TOKEN_KEY),
  user: JSON.parse(sessionStorage.getItem(USER_KEY) || "null"),
  schoolSettings: null,
  center: null,
  plans: [],
  proxyStatuses: new Map(),
  pendingActions: [],
  liveEntries: [],
  attendanceTrend: null,
  teacherWorkspace: null,
  attendanceRoster: [],
  attendanceStatuses: new Map(),
  principalAttendanceRoster: [],
  principalAttendanceStatuses: new Map(),
  toastTimer: null,
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
const loginView = $("#login-view");
const appView = $("#application-view");
const toast = $("#toast");
const dateInput = $("#operating-date");

function localDateValue(value = new Date()) {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function element(tag, className = "", text = "") {
  const result = document.createElement(tag);
  if (className) result.className = className;
  if (text !== null && text !== undefined) result.textContent = String(text);
  return result;
}

function setToast(message, isError = false) {
  window.clearTimeout(state.toastTimer);
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("visible");
  state.toastTimer = window.setTimeout(() => toast.classList.remove("visible"), 4200);
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body !== undefined && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (state.token && options.auth !== false) {
    headers.set("Authorization", `Bearer ${state.token}`);
  }
  const response = await fetch(path, { ...options, headers });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401) signOut(false);
    throw new Error(payload.detail || `Request failed (${response.status})`);
  }
  return payload;
}

function setSession(login) {
  state.token = login.access_token;
  state.user = login.user;
  sessionStorage.setItem(TOKEN_KEY, state.token);
  sessionStorage.setItem(USER_KEY, JSON.stringify(state.user));
}

function signOut(showMessage = true) {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(USER_KEY);
  state.token = null;
  state.user = null;
  state.schoolSettings = null;
  state.center = null;
  state.plans = [];
  $("#session-controls").hidden = true;
  appView.hidden = true;
  loginView.hidden = false;
  if (showMessage) setToast("You have signed out.");
}

async function signInAs(role) {
  const buttons = $$(`[data-role="${role}"]`);
  buttons.forEach((button) => { button.disabled = true; });
  try {
    const login = await api("/api/v1/auth/demo-login", {
      method: "POST",
      auth: false,
      body: JSON.stringify({ role }),
    });
    setSession(login);
    await openWorkspace();
  } catch (error) {
    setToast(error.message, true);
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

async function resetDemoData() {
  if (!window.confirm("Reset all demo activity and restore the showcase data?")) return;
  const button = $("#reset-demo");
  button.disabled = true;
  try {
    const result = await api("/api/v1/demo/reset", { method: "POST" });
    signOut(false);
    await signInAs("PRINCIPAL");
    setToast(`${result.school_name} reset with ${result.student_count} students.`);
  } catch (error) {
    setToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function showWorkspaceShell() {
  loginView.hidden = true;
  appView.hidden = false;
  $("#session-controls").hidden = false;
  $("#reset-demo").hidden = state.user.role !== "PRINCIPAL";
  $$(".role-switcher [data-role]").forEach((button) => {
    const active = button.dataset.role === state.user.role;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  const titleMap = {
    PRINCIPAL: ["SCHOOL COMMAND CENTER", "Good morning", "A clear view of today's school."],
    TEACHER: ["TEACHER WORKSPACE", `Welcome, ${state.user.full_name.split(" ")[0]}`, "Your classes, schedule, and student check-in."],
    PARENT: ["FAMILY PORTAL", "Your family, in sync", "A thoughtful view of your children's school day."],
  };
  const [kicker, title, description] = titleMap[state.user.role];
  $("#workspace-kicker").textContent = kicker;
  $("#workspace-title").textContent = title;
  $("#workspace-description").textContent = description;
  activateTab("principal-overview");
  $("#principal-view").hidden = state.user.role !== "PRINCIPAL";
  $("#teacher-view").hidden = state.user.role !== "TEACHER";
  $("#parent-view").hidden = state.user.role !== "PARENT";
}

async function openWorkspace() {
  if (!state.user || !state.token) {
    signOut(false);
    return;
  }
  showWorkspaceShell();
  try {
    await loadSchoolBranding();
    if (state.user.role === "PRINCIPAL") await loadPrincipalWorkspace();
    else if (state.user.role === "TEACHER") await loadTeacherWorkspace();
    else if (state.user.role === "PARENT") await loadParentWorkspace();
  } catch (error) {
    setToast(error.message, true);
  }
}

function renderSchoolIdentity(settings) {
  $("#school-name").textContent = `${settings.name}, ${settings.city}`;
  $("#parent-school-name").textContent = settings.name;
  const tagline = $("#school-tagline");
  tagline.replaceChildren(
    element("i", "live-dot"),
    document.createTextNode(settings.tagline || "School operations"),
  );
  const logo = $("#school-logo");
  const mark = $("#school-logo-mark");
  logo.onerror = () => {
    logo.hidden = true;
    mark.hidden = false;
  };
  if (settings.logo_url) {
    logo.src = settings.logo_url;
    logo.hidden = false;
    mark.hidden = true;
  } else {
    logo.removeAttribute("src");
    logo.hidden = true;
    mark.hidden = false;
  }
}

async function loadSchoolBranding() {
  const settings = await api("/api/v1/school/settings");
  state.schoolSettings = settings;
  renderSchoolIdentity(settings);
  $("#branding-name").value = settings.name;
  $("#branding-city").value = settings.city;
  $("#branding-tagline").value = settings.tagline || "";
  $("#branding-principal").value = settings.principal_name || "";
  $("#branding-logo").value = settings.logo_url || "";
  $("#branding-language").value = settings.default_whatsapp_lang;
  $("#campaign-language").value = settings.default_whatsapp_lang;
}

async function saveSchoolBranding(event) {
  event.preventDefault();
  const button = $("#branding-form button[type=submit]");
  const fields = new FormData(event.currentTarget);
  button.disabled = true;
  $("#branding-feedback").textContent = "";
  try {
    const settings = await api("/api/v1/school/settings", {
      method: "PUT",
      body: JSON.stringify({
        name: fields.get("name"),
        city: fields.get("city"),
        tagline: fields.get("tagline") || null,
        principal_name: fields.get("principal_name") || null,
        logo_url: fields.get("logo_url") || null,
        default_whatsapp_lang: fields.get("default_whatsapp_lang"),
      }),
    });
    state.schoolSettings = settings;
    renderSchoolIdentity(settings);
    $("#campaign-language").value = settings.default_whatsapp_lang;
    $("#branding-feedback").textContent = "Branding saved.";
    setToast("School branding updated.");
  } catch (error) {
    $("#branding-feedback").textContent = error.message;
    setToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function makeBadge(label, className = "") {
  return element("span", `badge ${className}`, label);
}

function statusBadge(status) {
  const classes = {
    PENDING_APPROVAL: "badge-pending",
    APPROVED: "badge-approved",
    SENT: "badge-sent",
    DISMISSED: "badge-rejected",
    REJECTED: "badge-rejected",
    PAID: "badge-paid",
    PENDING: "badge-pending",
    OVERDUE: "badge-overdue",
    PRESENT: "badge-present",
    ABSENT: "badge-absent",
    LATE: "badge-late",
  };
  return makeBadge(status.replaceAll("_", " "), classes[status] || "");
}

function formatDate(value, options = { weekday: "short", day: "numeric", month: "short" }) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? String(value) : new Intl.DateTimeFormat("en-PK", options).format(parsed);
}

function dateQuery() {
  return encodeURIComponent(dateInput.value || localDateValue());
}

function renderKpis(center) {
  const metrics = [
    { icon: "♙", label: "Total students", value: center.student_count, note: "Across all classrooms" },
    {
      icon: "✓",
      label: "Present today",
      value: center.present_today_percent === null ? "—" : `${center.present_today_percent}%`,
      note: center.present_today_percent === null ? "Attendance not marked yet" : `${center.present_student_count} marked present or late`,
    },
    {
      icon: "◉",
      label: "Active / absent teachers",
      value: `${center.active_teacher_count} / ${center.absent_teacher_count}`,
      note: `${center.total_teacher_count} teacher profiles`,
    },
    { icon: "▤", label: "Pending approvals", value: center.pending_approval_count, note: "Messages awaiting review", warning: true },
    { icon: "◷", label: "Overdue fee accounts", value: center.overdue_fee_count, note: "Families to follow up", danger: true },
  ];
  const root = $("#principal-kpis");
  root.replaceChildren();
  for (const metric of metrics) {
    const card = element("article", `kpi-card${metric.warning ? " warning" : ""}${metric.danger ? " danger" : ""}`);
    card.append(element("span", "kpi-icon", metric.icon));
    const copy = element("div", "kpi-copy");
    copy.append(element("small", "", metric.label), element("strong", "", metric.value), element("em", "", metric.note));
    card.append(copy);
    root.append(card);
  }
}

function renderTeacherPulse(teachers) {
  const root = $("#teacher-pulse");
  root.replaceChildren();
  for (const teacher of teachers) {
    const card = element("article", "teacher-card");
    const top = element("div", "teacher-card-top");
    const identity = element("div");
    identity.append(element("h3", "", teacher.full_name), element("p", "teacher-subject", teacher.primary_subject));
    top.append(identity, statusBadge(teacher.is_active ? (teacher.is_present_today ? "PRESENT" : "ABSENT") : "INACTIVE"));
    card.append(top);
    const meta = element("div", "teacher-meta");
    meta.append(
      element("span", "teacher-rating", `★ ${teacher.star_rating.toFixed(1)}`),
      makeBadge(teacher.wing_eligibility, "badge-proxy"),
      element("span", "teacher-load", `${teacher.daily_periods}/${teacher.max_daily_periods} periods`),
    );
    card.append(meta);
    const absentButton = element(
      "button",
      `button ${teacher.is_present_today && teacher.is_active ? "button-primary" : "unavailable"}`,
      teacher.is_present_today ? "Mark absent & assign proxy" : "Marked absent",
    );
    absentButton.type = "button";
    absentButton.disabled = !teacher.is_present_today || !teacher.is_active;
    absentButton.addEventListener("click", () => markTeacherAbsent(teacher, absentButton));
    card.append(absentButton);
    root.append(card);
  }
}

async function markTeacherAbsent(teacher, button) {
  button.disabled = true;
  try {
    const plan = await api("/api/v1/proxies/mark-teacher-absent", {
      method: "POST",
      body: JSON.stringify({
        target_date: dateInput.value || localDateValue(),
        absent_teacher_id: teacher.teacher_id,
      }),
    });
    state.plans.unshift({ teacher, plan });
    setToast(`${teacher.full_name} marked absent. ${plan.covered_count} periods received proxy recommendations.`);
    await loadPrincipalWorkspace();
    renderProxyPlans();
  } catch (error) {
    setToast(error.message, true);
    button.disabled = false;
  }
}

function renderProxyPlans() {
  const root = $("#proxy-plans");
  root.replaceChildren();
  if (!state.plans.length) {
    root.append(element("div", "empty-state", "Choose a present teacher above to build an explainable proxy plan for the selected date."));
    return;
  }
  for (const { teacher, plan } of state.plans) {
    const card = element("article", "plan-card");
    const heading = element("div", "plan-header");
    const identity = element("div");
    identity.append(
      element("h3", "", `${teacher.full_name} · ${teacher.primary_subject}`),
      element("p", "", `${formatDate(plan.target_date, { weekday: "long", day: "numeric", month: "long" })} · ${plan.covered_count} covered · ${plan.uncovered_count} uncovered`),
    );
    heading.append(identity, makeBadge("AI MATCH REVIEW", "badge-proxy"));
    card.append(heading);
    for (const period of plan.periods) {
      const row = element("div", "period-recommendation");
      const details = element("div");
      details.append(
        element("h4", "", `Period ${period.period_number} · Grade ${period.grade_level}-${period.section} · ${period.subject_name}`),
        element("p", "", `${period.room_number} · ${period.match_reason || period.uncovered_reason || "No assignment"}`),
      );
      const candidates = period.candidate_scores.filter((item) => item.eligible).slice(0, 3);
      if (candidates.length) {
        details.append(element(
          "p",
          "candidate-line",
          `Ranked: ${candidates.map((item) => `${item.teacher_name} (${item.score.toFixed(0)})`).join(" · ")}`,
        ));
      }
      const actions = element("div", "period-actions");
      const status = period.assignment_id
        ? state.proxyStatuses.get(period.assignment_id) || period.status
        : null;
      if (period.assignment_id && status === "PENDING_APPROVAL") {
        const approve = element("button", "button button-primary button-small", "Approve & send");
        approve.type = "button";
        approve.addEventListener("click", () => approveProxy(period.assignment_id));
        const reject = element("button", "button button-danger button-small", "Reject");
        reject.type = "button";
        reject.addEventListener("click", () => rejectProxy(period.assignment_id));
        actions.append(approve, reject);
      } else if (status) {
        actions.append(statusBadge(status));
      }
      row.append(details, actions);
      card.append(row);
    }
    root.append(card);
  }
}

async function approveProxy(proxyId) {
  try {
    const result = await api(`/api/v1/proxies/${proxyId}/approve`, { method: "POST" });
    state.proxyStatuses.set(proxyId, result.proxy.status);
    setToast("Proxy approved. The substitute teacher was notified.");
    await loadPrincipalWorkspace();
    renderProxyPlans();
  } catch (error) {
    setToast(error.message, true);
  }
}

async function rejectProxy(proxyId) {
  try {
    await api(`/api/v1/proxies/${proxyId}/reject`, { method: "POST", body: JSON.stringify({}) });
    state.proxyStatuses.set(proxyId, "REJECTED");
    setToast("Proxy rejected. Its pending notice was dismissed.");
    await loadPrincipalWorkspace();
    renderProxyPlans();
  } catch (error) {
    setToast(error.message, true);
  }
}

function createActionCard(action) {
  const card = element("article", "action-card");
  const header = element("div", "action-card-header");
  const title = element("div");
  title.append(
    element("h3", "", action.action_type.replaceAll("_", " ")),
    element("span", "action-recipient", `${action.recipient_name} · ${action.recipient_whatsapp}`),
  );
  header.append(title, statusBadge(action.status));
  const editor = document.createElement("textarea");
  editor.setAttribute("aria-label", `Edit message for ${action.recipient_name}`);
  editor.maxLength = 2000;
  editor.value = action.message_body;
  const footer = element("div", "action-footer");
  footer.append(element("small", "", `Drafted ${formatDate(action.created_at, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}`));
  const buttons = element("div", "action-buttons");
  const dismiss = element("button", "button button-danger button-small", "Dismiss");
  dismiss.type = "button";
  dismiss.addEventListener("click", async () => {
    try {
      await api(`/api/v1/actions/${action.id}/dismiss`, { method: "POST" });
      setToast("Draft dismissed.");
      await loadPrincipalWorkspace();
    } catch (error) {
      setToast(error.message, true);
    }
  });
  const approve = element("button", "button button-primary button-small", "Approve & send");
  approve.type = "button";
  approve.addEventListener("click", async () => {
    approve.disabled = true;
    try {
      await api(`/api/v1/actions/${action.id}/approve`, {
        method: "POST",
        body: JSON.stringify({ message_body: editor.value }),
      });
      setToast("Approved and sent to the WhatsApp outbox.");
      await loadPrincipalWorkspace();
    } catch (error) {
      setToast(error.message, true);
      approve.disabled = false;
    }
  });
  buttons.append(dismiss, approve);
  footer.append(buttons);
  card.append(header, editor, footer);
  return card;
}

function renderActions(actions) {
  const root = $("#pending-actions");
  root.replaceChildren();
  state.pendingActions = actions;
  if (!actions.length) {
    root.append(element("div", "empty-state", "The approval queue is clear. New absence, proxy, PTM, and fee drafts will appear here."));
    return;
  }
  for (const action of actions) root.append(createActionCard(action));
}

function renderOutbox(actions) {
  const root = $("#sent-outbox");
  root.replaceChildren();
  $("#outbox-count").textContent = `${actions.length} message${actions.length === 1 ? "" : "s"}`;
  if (!actions.length) {
    root.append(element("div", "empty-state", "Approved WhatsApp messages will appear here with their delivery receipts."));
    return;
  }
  for (const action of actions) {
    const card = element("article", "outbox-card");
    const top = element("div", "outbox-top");
    const recipient = element("div", "outbox-recipient");
    recipient.append(element("b", "", action.recipient_name), element("small", "", action.recipient_whatsapp));
    top.append(recipient, element("span", "outbox-time", formatDate(action.sent_at, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })));
    const bubble = element("div", "phone-preview", action.message_body);
    const receipt = element("div", "receipt-row");
    receipt.append(makeBadge(action.delivery_status || action.status, "badge-sent"));
    receipt.append(element("code", "", `${action.delivery_provider || "provider"} · ${action.provider_message_id || "receipt pending"}`));
    card.append(top, bubble, receipt);
    root.append(card);
  }
}

function refreshClassroomFilters(classrooms) {
  const gradeSelect = $("#grade-filter");
  const sectionSelect = $("#section-filter");
  const oldGrade = gradeSelect.value;
  const oldSection = sectionSelect.value;
  const grades = [...new Set(classrooms.map((room) => room.grade_level))].sort((a, b) => a - b);
  gradeSelect.replaceChildren(new Option("All grades", ""));
  for (const grade of grades) gradeSelect.add(new Option(`Grade ${grade}`, String(grade)));
  if (grades.includes(Number(oldGrade))) gradeSelect.value = oldGrade;
  updateSectionFilter(classrooms, oldSection);

  const checklist = $("#campaign-classes");
  const selectedIds = new Set($$(".class-check input:checked", checklist).map((input) => Number(input.value)));
  checklist.replaceChildren();
  for (const room of classrooms) {
    const label = element("label", "class-check");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.value = String(room.classroom_id);
    checkbox.checked = selectedIds.size === 0 || selectedIds.has(room.classroom_id);
    label.append(checkbox, element("span", "", `Grade ${room.grade_level}-${room.section}`));
    checklist.append(label);
  }
}

function updateSectionFilter(classrooms, selectedSection = "") {
  const grade = $("#grade-filter").value;
  const current = classrooms.filter((room) => !grade || room.grade_level === Number(grade));
  const sections = [...new Set(current.map((room) => room.section))].sort();
  const select = $("#section-filter");
  select.replaceChildren(new Option("All sections", ""));
  for (const section of sections) select.add(new Option(`Section ${section}`, section));
  if (sections.includes(selectedSection)) select.value = selectedSection;
}

function renderSchedule(root, entries, applyPrincipalFilters = false) {
  root.replaceChildren();
  if (!entries.length) {
    root.append(element("div", "empty-state", "No timetable entries are available for this date."));
    return;
  }
  const grade = applyPrincipalFilters ? $("#grade-filter").value : "";
  const section = applyPrincipalFilters ? $("#section-filter").value : "";
  const filtered = entries.filter((entry) =>
    (!grade || entry.grade_level === Number(grade))
    && (!section || entry.section === section));
  if (!filtered.length) {
    root.append(element("div", "empty-state", "No classes match these filters."));
    return;
  }
  for (let periodNumber = 1; periodNumber <= 8; periodNumber += 1) {
    const periodEntries = filtered.filter((entry) => entry.period_number === periodNumber);
    const row = element("section", "period-row");
    const label = element("div", "period-label");
    label.append(element("strong", "", `Period ${periodNumber}`));
    if (periodEntries.length) {
      const first = periodEntries[0];
      label.append(element("small", "", `${first.start_time.slice(0, 5)}–${first.end_time.slice(0, 5)}`));
    } else {
      label.append(element("small", "", "No class"));
    }
    const cells = element("div", "period-entries");
    if (!periodEntries.length) cells.append(element("span", "schedule-empty", "Free period / break"));
    for (const entry of periodEntries) {
      const item = element("article", `schedule-class${entry.is_proxy ? " is-proxy" : ""}`);
      const heading = element("h4", "", `Grade ${entry.grade_level}-${entry.section} · ${entry.subject_name}`);
      if (entry.is_proxy) heading.append(makeBadge("AI PROXY ACTIVE", "badge-proxy"));
      item.append(
        heading,
        element("p", entry.is_proxy ? "proxy-teacher" : "", entry.teacher_name + teacherRating(entry.teacher_id)),
        element("p", "", `Room ${entry.room_number}`),
      );
      cells.append(item);
    }
    row.append(label, cells);
    root.append(row);
  }
}

function teacherRating(teacherId) {
  const teacher = state.center?.teachers?.find((item) => item.teacher_id === teacherId);
  return teacher ? ` · ★ ${teacher.star_rating.toFixed(1)}` : "";
}

function formatAttendancePercent(value) {
  if (value === null || value === undefined) return "—";
  return `${Number.isInteger(value) ? value.toFixed(0) : value.toFixed(1)}%`;
}

function attendanceStatCard(title, badge, percentage, summary, metrics) {
  const card = element("article", "attendance-stat-card");
  const heading = element("div", "attendance-stat-heading");
  heading.append(element("h3", "", title), makeBadge(badge));
  card.append(
    heading,
    element("strong", "attendance-stat-percent", formatAttendancePercent(percentage)),
    element("p", "attendance-stat-summary", summary),
  );
  const rows = element("div", "attendance-stat-metrics");
  for (const [label, value] of metrics) {
    const row = element("div", "attendance-stat-metric");
    row.append(element("span", "", label), element("strong", "", value));
    rows.append(row);
  }
  card.append(rows);
  return card;
}

function renderMonthlyAttendanceStatistics(statistics) {
  const root = $("#monthly-attendance-statistics");
  const student = statistics.students;
  const teacher = statistics.teachers;
  root.replaceChildren(
    attendanceStatCard(
      "Student attendance",
      "STUDENTS",
      student.attendance_percentage,
      `${student.recorded_student_days} recorded student-days`,
      [
        ["Present", student.present_count],
        ["Late", student.late_count],
        ["Absent", student.absent_count],
      ],
    ),
    attendanceStatCard(
      "Teacher attendance",
      "TEACHERS",
      teacher.attendance_percentage,
      `${teacher.school_days_elapsed} weekdays · ${teacher.active_teacher_count} active teachers`,
      [
        ["Present teacher-days", teacher.present_teacher_days],
        ["Absent teacher-days", teacher.absent_teacher_days],
        ["Expected teacher-days", teacher.expected_teacher_days],
      ],
    ),
  );
}

function svgElement(tag, attributes = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value));
  return node;
}

function renderAttendanceTrend(trend) {
  const root = $("#attendance-trend-chart");
  const legend = $("#attendance-trend-legend");
  root.replaceChildren();
  legend.replaceChildren();
  const points = trend.points.filter((point) => point.recorded_student_days > 0);
  if (!points.length) {
    root.append(element("div", "chart-empty", "No classroom attendance has been submitted in this range."));
    $("#attendance-trend-caption").textContent = `No records from ${trend.start_date} to ${trend.end_date}.`;
    $("#export-attendance-trend").disabled = true;
    return;
  }
  $("#export-attendance-trend").disabled = false;
  $("#attendance-trend-caption").textContent =
    `${points.length} day${points.length === 1 ? "" : "s"} with submitted registers · unmarked students are not counted.`;

  const width = 760;
  const height = 260;
  const margin = { top: 18, right: 18, bottom: 38, left: 44 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const maxCount = Math.max(5, Math.ceil(Math.max(...points.map((point) => point.recorded_student_days)) / 5) * 5);
  const svg = svgElement("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": `Student attendance status by day, from ${trend.start_date} through ${trend.end_date}`,
    preserveAspectRatio: "none",
  });
  const title = svgElement("title");
  title.textContent = "Recorded student attendance by day";
  svg.append(title);
  for (let tick = 0; tick <= 4; tick += 1) {
    const value = maxCount * tick / 4;
    const y = margin.top + plotHeight - plotHeight * tick / 4;
    svg.append(svgElement("line", {
      x1: margin.left,
      x2: width - margin.right,
      y1: y,
      y2: y,
      class: "chart-gridline",
    }));
    const label = svgElement("text", {
      x: margin.left - 9,
      y: y + 4,
      "text-anchor": "end",
      class: "chart-axis-label",
    });
    label.textContent = String(Math.round(value));
    svg.append(label);
  }

  const slotWidth = plotWidth / trend.points.length;
  const barWidth = Math.max(3, Math.min(28, slotWidth * 0.56));
  trend.points.forEach((point, index) => {
    const x = margin.left + slotWidth * index + (slotWidth - barWidth) / 2;
    const categories = [
      { key: "present_count", className: "chart-bar-present", label: "Present" },
      { key: "late_count", className: "chart-bar-late", label: "Late" },
      { key: "absent_count", className: "chart-bar-absent", label: "Absent" },
    ];
    let stackedHeight = 0;
    for (const category of categories) {
      const count = point[category.key];
      if (!count) continue;
      const segmentHeight = plotHeight * count / maxCount;
      const rect = svgElement("rect", {
        x,
        y: margin.top + plotHeight - stackedHeight - segmentHeight,
        width: barWidth,
        height: Math.max(segmentHeight, 1),
        rx: 3,
        class: category.className,
      });
      rect.append(svgElement("title"));
      rect.firstChild.textContent = `${point.date}: ${category.label.toLowerCase()} ${count}`;
      svg.append(rect);
      stackedHeight += segmentHeight;
    }
    if (!point.recorded_student_days) {
      svg.append(svgElement("rect", {
        x,
        y: margin.top + plotHeight - 3,
        width: barWidth,
        height: 3,
        rx: 2,
        class: "chart-bar-empty",
      }));
    }
    const showLabel = trend.points.length <= 14 || index % 5 === 0 || index === trend.points.length - 1;
    if (showLabel) {
      const label = svgElement("text", {
        x: x + barWidth / 2,
        y: height - 12,
        "text-anchor": "middle",
        class: "chart-axis-label",
      });
      label.textContent = point.date.slice(5).replace("-", "/");
      svg.append(label);
    }
  });
  root.append(svg);

  const latest = [...points].reverse().find((point) => point.attendance_percentage !== null);
  const latestText = latest
    ? `${latest.attendance_percentage}% attended on ${latest.date} · ${latest.recorded_student_days} records`
    : "Attendance rate unavailable";
  legend.append(element("strong", "trend-summary", latestText));
  for (const [label, className] of [
    ["Present", "chart-bar-present"],
    ["Late", "chart-bar-late"],
    ["Absent", "chart-bar-absent"],
  ]) {
    const item = element("span", "trend-legend-item");
    item.append(element("i", `trend-legend-swatch ${className}`), document.createTextNode(label));
    legend.append(item);
  }
}

function renderOverview(center) {
  $("#overview-date").textContent = `Selected date · ${center.date}`;
  const attention = $("#overview-attention");
  attention.replaceChildren();
  const items = [];
  if (center.present_today_percent === null) {
    items.push({
      title: "Class attendance is not marked",
      detail: "Start a classroom register; alerts will wait for principal review.",
      tab: "principal-attendance",
      icon: "◷",
    });
  }
  if (center.absent_teacher_count > 0) {
    items.push({
      title: `${center.absent_teacher_count} teacher${center.absent_teacher_count === 1 ? "" : "s"} marked absent`,
      detail: "Review coverage recommendations to keep classes on schedule.",
      tab: "principal-proxies",
      icon: "↗",
    });
  }
  if (center.pending_approval_count > 0) {
    items.push({
      title: `${center.pending_approval_count} message${center.pending_approval_count === 1 ? "" : "s"} need review`,
      detail: "Edit, approve, or dismiss drafts before they reach families.",
      tab: "principal-actions",
      icon: "✉",
    });
  }
  if (center.overdue_fee_count > 0) {
    items.push({
      title: `${center.overdue_fee_count} overdue fee account${center.overdue_fee_count === 1 ? "" : "s"}`,
      detail: "Prepare a courteous reminder for principal approval.",
      tab: "principal-campaigns",
      icon: "◷",
    });
  }
  if (!items.length) {
    attention.append(element("div", "attention-clear", "Everything is in good shape. No urgent follow-ups for this date."));
  } else {
    for (const item of items) {
      const button = element("button", "attention-item");
      button.type = "button";
      button.dataset.openTab = item.tab;
      button.append(
        element("span", "attention-icon", item.icon),
        element("span", "attention-copy", ""),
      );
      const copy = button.lastElementChild;
      copy.append(element("b", "", item.title), element("small", "", item.detail));
      button.append(element("span", "attention-arrow", "→"));
      attention.append(button);
    }
  }

  const pulse = $("#overview-pulse");
  pulse.replaceChildren();
  const metrics = [
    {
      label: "Student attendance",
      value: center.present_today_percent === null ? "Not marked" : `${center.present_today_percent}%`,
      detail: center.present_today_percent === null
        ? `${center.student_count} enrolled students`
        : `${center.present_student_count} attended · submitted records only`,
      progress: center.present_today_percent,
      color: "pulse-green",
    },
    {
      label: "Staff available",
      value: `${Math.max(0, center.active_teacher_count - center.absent_teacher_count)} / ${center.active_teacher_count}`,
      detail: `${center.absent_teacher_count} marked absent`,
      progress: center.active_teacher_count
        ? 100 * Math.max(0, center.active_teacher_count - center.absent_teacher_count) / center.active_teacher_count
        : null,
      color: "pulse-blue",
    },
    {
      label: "Families to follow up",
      value: String(center.overdue_fee_count),
      detail: "Overdue fee accounts",
      progress: null,
      color: "pulse-amber",
    },
  ];
  for (const metric of metrics) {
    const row = element("div", "pulse-metric");
    const head = element("div", "pulse-metric-head");
    head.append(element("span", "", metric.label), element("strong", "", metric.value));
    row.append(head, element("small", "", metric.detail));
    if (metric.progress !== null) {
      const track = element("div", "pulse-track");
      const bar = element("span", `pulse-fill ${metric.color}`);
      bar.style.width = `${Math.max(0, Math.min(100, metric.progress))}%`;
      track.append(bar);
      row.append(track);
    }
    pulse.append(row);
  }
}

async function loadAttendanceTrend() {
  const days = $("#attendance-trend-range").value;
  const trend = await api(`/api/v1/principal/attendance-trend?date=${dateQuery()}&days=${encodeURIComponent(days)}`);
  state.attendanceTrend = trend;
  renderAttendanceTrend(trend);
}

function exportAttendanceTrend() {
  if (!state.attendanceTrend) return;
  const rows = [
    ["Date", "Present", "Late", "Absent", "Recorded students", "Attendance percentage"],
    ...state.attendanceTrend.points.map((point) => [
      point.date,
      point.present_count,
      point.late_count,
      point.absent_count,
      point.recorded_student_days,
      point.attendance_percentage ?? "",
    ]),
  ];
  const csv = rows.map((row) => row.map((value) => `"${String(value).replaceAll('"', '""')}"`).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = element("a");
  link.href = url;
  link.download = `campuspulse-attendance-${state.attendanceTrend.start_date}-to-${state.attendanceTrend.end_date}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

function fetchMonthlyAttendanceStatistics() {
  const month = encodeURIComponent($("#attendance-stats-month").value || localDateValue().slice(0, 7));
  return api(`/api/v1/principal/attendance-statistics?month=${month}`);
}

async function loadMonthlyAttendanceStatistics() {
  renderMonthlyAttendanceStatistics(await fetchMonthlyAttendanceStatistics());
}

async function loadPrincipalWorkspace() {
  const date = dateQuery();
  const [center, pending, sent, timetable, proxies, attendanceStatistics, attendanceTrend] = await Promise.all([
    api(`/api/v1/principal/command-center?date=${date}`),
    api("/api/v1/actions?status=PENDING_APPROVAL&limit=500"),
    api("/api/v1/actions?status=SENT&limit=100"),
    api(`/api/v1/timetable/live?date=${date}`),
    api(`/api/v1/proxies?date=${date}`),
    fetchMonthlyAttendanceStatistics(),
    api(`/api/v1/principal/attendance-trend?date=${date}&days=${encodeURIComponent($("#attendance-trend-range").value)}`),
  ]);
  state.center = center;
  state.proxyStatuses = new Map(proxies.map((proxy) => [proxy.id, proxy.status]));
  state.liveEntries = timetable.entries;
  state.attendanceTrend = attendanceTrend;
  $("#school-name").textContent = center.school_name;
  $("#workspace-title").textContent = `Good morning, ${state.user.full_name.split(" ")[0]}`;
  renderKpis(center);
  renderOverview(center);
  renderAttendanceTrend(attendanceTrend);
  renderTeacherPulse(center.teachers);
  renderActions(pending);
  renderOutbox(sent);
  renderMonthlyAttendanceStatistics(attendanceStatistics);
  refreshClassroomFilters(center.classrooms);
  refreshPrincipalAttendanceClassrooms(center.classrooms);
  renderSchedule($("#live-timetable"), state.liveEntries, true);
}

function refreshPrincipalAttendanceClassrooms(classrooms) {
  const select = $("#principal-attendance-classroom");
  const previous = select.value;
  select.replaceChildren(new Option("Choose a classroom", ""));
  for (const room of classrooms) {
    select.add(
      new Option(`Grade ${room.grade_level}-${room.section} · Room ${room.room_number}`, String(room.classroom_id)),
    );
  }
  if (classrooms.some((room) => String(room.classroom_id) === previous)) {
    select.value = previous;
  }
}

function selectedClassroomIds() {
  return $$("#campaign-classes input:checked").map((input) => Number(input.value));
}

function selectedCampaignClassrooms() {
  const selected = selectedClassroomIds();
  return selected.length ? selected : null;
}

async function approveAllActions(actionIds) {
  if (!actionIds.length) {
    setToast("There are no pending messages to approve.");
    return;
  }
  try {
    const response = await api("/api/v1/actions/bulk-approve", {
      method: "POST",
      body: JSON.stringify({ action_ids: actionIds }),
    });
    setToast(`${response.approved_count} message${response.approved_count === 1 ? "" : "s"} approved and sent.`);
    await loadPrincipalWorkspace();
    renderProxyPlans();
  } catch (error) {
    setToast(error.message, true);
  }
}

async function loadLiveTimetable() {
  const response = await api(`/api/v1/timetable/live?date=${dateQuery()}`);
  state.liveEntries = response.entries;
  renderSchedule($("#live-timetable"), response.entries, true);
}

async function loadTeacherWorkspace() {
  const workspace = await api("/api/v1/teacher/my-workspace");
  state.teacherWorkspace = workspace;
  $("#workspace-title").textContent = `Welcome, ${workspace.full_name.split(" ")[0]}`;
  $("#teacher-summary").replaceChildren();
  const identity = element("div");
  identity.append(
    element("h2", "", workspace.full_name),
    element("p", "", `${workspace.primary_subject} · Teacher workspace`),
  );
  const stats = element("div", "teacher-summary-stats");
  const rating = element("div", "teacher-stat");
  rating.append(element("b", "", `★ ${workspace.star_rating.toFixed(1)}`), element("small", "", "STAR RATING"));
  const load = element("div", "teacher-stat");
  load.append(element("b", "", `${workspace.workload_count}/${workspace.max_daily_periods}`), element("small", "", "TODAY'S PERIODS"));
  stats.append(rating, load);
  $("#teacher-summary").append(identity, stats);
  renderSchedule($("#teacher-timetable"), workspace.timetable);

  const classroomSelect = $("#attendance-classroom");
  classroomSelect.replaceChildren(new Option("Choose a classroom", ""));
  for (const room of workspace.assigned_classrooms) {
    classroomSelect.add(
      new Option(`Grade ${room.grade_level}-${room.section} · Room ${room.room_number}`, String(room.classroom_id)),
    );
  }
  if (!workspace.assigned_classrooms.length) {
    $("#attendance-roster").replaceChildren(
      element("div", "empty-state", "No assigned classrooms are on your schedule today."),
    );
  } else {
    await loadAttendanceRoster();
  }
}

async function loadPrincipalAttendanceRoster() {
  const classroomId = $("#principal-attendance-classroom").value;
  const root = $("#principal-attendance-roster");
  root.replaceChildren();
  state.principalAttendanceRoster = [];
  state.principalAttendanceStatuses.clear();
  $("#submit-principal-attendance").disabled = !classroomId;
  if (!classroomId) {
    root.append(element("div", "empty-state", "Choose a classroom to load its complete student register."));
    return;
  }
  try {
    const response = await api(
      `/api/v1/attendance/classroom/${classroomId}?date=${dateQuery()}`,
    );
    state.principalAttendanceRoster = response.students;
    for (const student of response.students) {
      state.principalAttendanceStatuses.set(student.student_id, student.status || "PRESENT");
    }
    renderAttendanceRosterInto(
      root,
      state.principalAttendanceRoster,
      state.principalAttendanceStatuses,
    );
  } catch (error) {
    root.append(element("div", "empty-state", error.message));
    setToast(error.message, true);
  }
}

async function loadAttendanceRoster() {
  const classroomId = $("#attendance-classroom").value;
  const root = $("#attendance-roster");
  root.replaceChildren();
  state.attendanceRoster = [];
  state.attendanceStatuses.clear();
  $("#submit-attendance").disabled = !classroomId;
  if (!classroomId) {
    root.append(element("div", "empty-state", "Select one of your assigned classrooms to load its roster."));
    return;
  }
  try {
    const response = await api(
      `/api/v1/attendance/classroom/${classroomId}?date=${dateQuery()}`,
    );
    state.attendanceRoster = response.students;
    for (const student of response.students) {
      state.attendanceStatuses.set(student.student_id, student.status || "PRESENT");
    }
    renderAttendanceRosterInto(root, state.attendanceRoster, state.attendanceStatuses);
  } catch (error) {
    root.append(element("div", "empty-state", error.message));
    setToast(error.message, true);
  }
}

function renderAttendanceRosterInto(root, roster, statuses) {
  root.replaceChildren();
  for (const student of roster) {
    const row = element("div", "student-attendance");
    const identity = element("div", "student-name");
    identity.append(element("b", "", student.full_name), element("small", "", `Roll ${student.roll_number}`));
    const choices = element("div", "attendance-toggle");
    for (const status of ["PRESENT", "ABSENT", "LATE"]) {
      const button = element("button", "", status[0] + status.slice(1).toLowerCase());
      button.type = "button";
      button.dataset.studentId = String(student.student_id);
      button.dataset.status = status;
      button.setAttribute("aria-pressed", String(statuses.get(student.student_id) === status));
      choices.append(button);
    }
    row.append(identity, choices);
    root.append(row);
  }
}

async function submitAttendance(audience = "teacher") {
  const principal = audience === "principal";
  const classroomSelect = $(principal ? "#principal-attendance-classroom" : "#attendance-classroom");
  const classroomId = classroomSelect.value;
  const roster = principal ? state.principalAttendanceRoster : state.attendanceRoster;
  const statuses = principal ? state.principalAttendanceStatuses : state.attendanceStatuses;
  if (!classroomId || !roster.length) return;
  const button = $(principal ? "#submit-principal-attendance" : "#submit-attendance");
  button.disabled = true;
  try {
    const response = await api("/api/v1/attendance/bulk", {
      method: "POST",
      body: JSON.stringify({
        classroom_id: Number(classroomId),
        target_date: dateInput.value || localDateValue(),
        records: roster.map((student) => ({
          student_id: student.student_id,
          status: statuses.get(student.student_id),
        })),
      }),
    });
    const confirmation = element(
      "div",
      "attendance-confirmation",
      `Attendance saved · ${response.created_count} new, ${response.updated_count} updated · ${response.alerts_queued} absence WhatsApp draft${response.alerts_queued === 1 ? "" : "s"} queued for principal review.`,
    );
    setToast("Attendance submitted successfully.");
    if (principal) {
      await loadPrincipalWorkspace();
      await loadPrincipalAttendanceRoster();
      $("#principal-attendance-roster").prepend(confirmation);
    } else {
      await loadAttendanceRoster();
      $("#attendance-roster").prepend(confirmation);
    }
  } catch (error) {
    setToast(error.message, true);
  } finally {
    button.disabled = !classroomSelect.value;
  }
}

async function loadParentWorkspace() {
  const dashboard = await api("/api/v1/parent/my-dashboard");
  $("#parent-children").replaceChildren();
  $("#parent-attendance").replaceChildren();
  $("#parent-notifications").replaceChildren();
  if (!dashboard.children.length) {
    $("#parent-children").append(element("div", "empty-state", "No linked students were found for this account."));
  }
  const attendanceItems = [];
  for (const child of dashboard.children) {
    const card = element("article", "parent-child");
    const top = element("div", "child-top");
    const initials = child.full_name.split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase();
    top.append(element("span", "child-avatar", initials), statusBadge(child.fee_status));
    card.append(
      top,
      element("h3", "", child.full_name),
      element("p", "", `Roll ${child.roll_number} · Grade ${child.grade_level}-${child.section} · Room ${child.room_number}`),
    );
    const metrics = element("div", "child-metrics");
    const attendanceMetric = element("div", "child-metric");
    attendanceMetric.append(element("small", "", "ATTENDANCE"), element("b", "", `${child.attendance_percentage}%`));
    const feeMetric = element("div", "child-metric");
    feeMetric.append(element("small", "", "FEE STATUS"), statusBadge(child.fee_status));
    metrics.append(attendanceMetric, feeMetric);
    card.append(metrics);
    $("#parent-children").append(card);
    for (const record of child.attendance_history) {
      attendanceItems.push({ child: child.full_name, record });
    }
  }
  attendanceItems.sort((a, b) => new Date(b.record.date) - new Date(a.record.date));
  for (const { child, record } of attendanceItems.slice(0, 25)) {
    const item = element("div", "attendance-log-item");
    const details = element("span");
    details.append(element("b", "", child), element("small", "", formatDate(record.date, { weekday: "short", day: "numeric", month: "short", year: "numeric" })));
    item.append(details, statusBadge(record.status));
    $("#parent-attendance").append(item);
  }
  if (!attendanceItems.length) $("#parent-attendance").append(element("div", "empty-state", "Attendance updates will appear here."));
  for (const notification of dashboard.recent_notifications) {
    const card = element("article", "parent-message");
    const header = element("div", "parent-message-top");
    header.append(makeBadge(notification.action_type.replaceAll("_", " ")), statusBadge(notification.delivery_status || "SENT"));
    card.append(
      header,
      element("p", "", notification.message_body),
      element("small", "", `${formatDate(notification.sent_at, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })} · ${notification.provider_message_id || "delivery receipt saved"}`),
    );
    $("#parent-notifications").append(card);
  }
  if (!dashboard.recent_notifications.length) {
    $("#parent-notifications").append(element("div", "empty-state", "There are no sent school notifications yet."));
  }
}

async function draftPtmCampaign() {
  const date = $("#ptm-date").value || dateInput.value || localDateValue();
  const timeWindow = $("#ptm-time").value.trim();
  if (!timeWindow) {
    setToast("Add a meeting time window before drafting invitations.", true);
    return;
  }
  try {
    const response = await api("/api/v1/campaigns/ptm", {
      method: "POST",
      body: JSON.stringify({
        target_date: date,
        time_window: timeWindow,
        classroom_ids: selectedCampaignClassrooms(),
        language: $("#campaign-language").value,
      }),
    });
    setToast(`${response.queued_count} PTM invitation drafts added to the approval queue.`);
    await loadPrincipalWorkspace();
    activateTab("principal-actions");
  } catch (error) {
    setToast(error.message, true);
  }
}

async function draftOverdueFees() {
  try {
    const response = await api("/api/v1/campaigns/fee-reminders", {
      method: "POST",
      body: JSON.stringify({
        fee_statuses: ["OVERDUE"],
        language: $("#campaign-language").value,
      }),
    });
    setToast(`${response.queued_count} overdue fee reminders added to the approval queue.`);
    await loadPrincipalWorkspace();
    activateTab("principal-actions");
  } catch (error) {
    setToast(error.message, true);
  }
}

function renderImportSummary(kind, summary) {
  const root = $(`#${kind}-import-result`);
  root.replaceChildren();
  root.append(element(
    "div",
    "import-result-summary",
    `${summary.created} created · ${summary.updated} updated · ${summary.errors.length} row error${summary.errors.length === 1 ? "" : "s"}`,
  ));
  if (summary.errors.length) {
    const list = element("ul", "import-row-errors");
    for (const error of summary.errors) {
      list.append(element("li", ``, `Row ${error.row}: ${error.message}`));
    }
    root.append(list);
  }
}

async function downloadCsvTemplate(kind) {
  try {
    const response = await fetch(`/api/v1/imports/templates/${kind}`, {
      headers: { Authorization: `Bearer ${state.token}` },
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      if (response.status === 401) signOut(false);
      throw new Error(payload.detail || `Template download failed (${response.status})`);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = element("a");
    link.href = url;
    link.download = `${kind}_template.csv`;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    setToast(error.message, true);
  }
}

async function uploadCsv(kind, form) {
  const fileInput = form.querySelector('input[type="file"]');
  if (!fileInput.files.length) {
    setToast("Choose a CSV file to upload.", true);
    return;
  }
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const summary = await api(`/api/v1/imports/${kind}`, {
      method: "POST",
      body: new FormData(form),
    });
    renderImportSummary(kind, summary);
    form.reset();
    setToast(
      `${summary.created} created, ${summary.updated} updated, ${summary.errors.length} row errors.`,
      summary.errors.length > 0,
    );
    try {
      await loadPrincipalWorkspace();
    } catch (error) {
      setToast(`Import completed, but the dashboard could not refresh: ${error.message}`, true);
    }
  } catch (error) {
    setToast(error.message, true);
    $(`#${kind}-import-result`).replaceChildren(element("div", "import-row-errors", error.message));
  } finally {
    button.disabled = false;
  }
}

function activateTab(panelId) {
  $$(".tab").forEach((tab) => {
    const active = tab.dataset.tab === panelId;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  $$(".tab-panel").forEach((panel) => { panel.hidden = panel.id !== panelId; });
}

document.addEventListener("click", (event) => {
  const roleButton = event.target.closest("[data-role]");
  if (roleButton) {
    signInAs(roleButton.dataset.role);
    return;
  }
  const shortcut = event.target.closest("[data-open-tab]");
  if (shortcut) {
    activateTab(shortcut.dataset.openTab);
    $(`[data-tab="${shortcut.dataset.openTab}"]`)?.focus();
    return;
  }
  const tab = event.target.closest("[data-tab]");
  if (tab) activateTab(tab.dataset.tab);
  const attendanceButton = event.target.closest(".attendance-toggle button");
  if (attendanceButton) {
    const studentId = Number(attendanceButton.dataset.studentId);
    const principalRoster = attendanceButton.closest("#principal-attendance-roster");
    const statuses = principalRoster
      ? state.principalAttendanceStatuses
      : state.attendanceStatuses;
    const roster = principalRoster
      ? state.principalAttendanceRoster
      : state.attendanceRoster;
    statuses.set(studentId, attendanceButton.dataset.status);
    renderAttendanceRosterInto(
      principalRoster || $("#attendance-roster"),
      roster,
      statuses,
    );
  }
});

$("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try {
    const login = await api("/api/v1/auth/login", {
      method: "POST",
      auth: false,
      body: JSON.stringify({
        email: form.get("email"),
        password: form.get("password"),
      }),
    });
    setSession(login);
    await openWorkspace();
  } catch (error) {
    setToast(error.message, true);
  }
});

$("#sign-out").addEventListener("click", () => signOut());
$("#reset-demo").addEventListener("click", resetDemoData);
$("#refresh-view").addEventListener("click", () => openWorkspace().catch((error) => setToast(error.message, true)));
$("#attendance-stats-month").addEventListener("change", () => {
  loadMonthlyAttendanceStatistics().catch((error) => setToast(error.message, true));
});
$("#attendance-trend-range").addEventListener("change", () => {
  loadAttendanceTrend().catch((error) => setToast(error.message, true));
});
$("#export-attendance-trend").addEventListener("click", exportAttendanceTrend);
$("#attendance-classroom").addEventListener("change", loadAttendanceRoster);
$("#principal-attendance-classroom").addEventListener("change", loadPrincipalAttendanceRoster);
$("#submit-attendance").addEventListener("click", submitAttendance);
$("#submit-principal-attendance").addEventListener("click", () => submitAttendance("principal"));
$("#draft-ptm").addEventListener("click", draftPtmCampaign);
$("#draft-fees").addEventListener("click", draftOverdueFees);
$("#branding-form").addEventListener("submit", saveSchoolBranding);
$("#student-template-download").addEventListener("click", () => downloadCsvTemplate("students"));
$("#teacher-template-download").addEventListener("click", () => downloadCsvTemplate("teachers"));
$("#student-import-form").addEventListener("submit", (event) => {
  event.preventDefault();
  uploadCsv("students", event.currentTarget);
});
$("#teacher-import-form").addEventListener("submit", (event) => {
  event.preventDefault();
  uploadCsv("teachers", event.currentTarget);
});
$("#grade-filter").addEventListener("change", () => {
  updateSectionFilter(state.center?.classrooms || []);
  renderSchedule($("#live-timetable"), state.liveEntries, true);
});
$("#section-filter").addEventListener("change", () => {
  renderSchedule($("#live-timetable"), state.liveEntries, true);
});
dateInput.addEventListener("change", async () => {
  if (state.user.role === "PRINCIPAL") {
    try {
      await loadPrincipalWorkspace();
      renderProxyPlans();
      if ($("#principal-attendance-classroom").value) {
        await loadPrincipalAttendanceRoster();
      }
    } catch (error) {
      setToast(error.message, true);
    }
  } else if (state.user.role === "TEACHER") {
    await loadAttendanceRoster();
  }
});
$("#actions-bulk-approve").addEventListener("click", () => {
  approveAllActions(state.pendingActions.map((action) => action.id));
});
$("#proxy-bulk-approve").addEventListener("click", () => {
  const proxyActionIds = state.pendingActions
    .filter((action) => action.action_type === "PROXY_NOTICE")
    .map((action) => action.id);
  approveAllActions(proxyActionIds);
});

dateInput.value = localDateValue();
$("#ptm-date").value = localDateValue();
$("#attendance-stats-month").value = localDateValue().slice(0, 7);

async function restoreSession() {
  if (!state.token || !state.user) {
    signOut(false);
    return;
  }
  try {
    state.user = await api("/api/v1/auth/me");
    sessionStorage.setItem(USER_KEY, JSON.stringify(state.user));
    await openWorkspace();
  } catch (error) {
    signOut(false);
    setToast(error.message, true);
  }
}

restoreSession();
