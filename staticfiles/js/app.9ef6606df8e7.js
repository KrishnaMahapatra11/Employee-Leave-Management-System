const $ = (sel) => document.querySelector(sel);
const el = (tag, attrs = {}, children = []) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "className") node.className = v;
    else if (k === "dataset") Object.assign(node.dataset, v);
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, String(v));
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false || child === true) {
      // Avoid passing non-Nodes to appendChild (also fixes the runtime error shown).
      continue;
    }
    if (typeof child === "string" || typeof child === "number") {
      node.appendChild(document.createTextNode(String(child)));
      continue;
    }
    node.appendChild(child);
  }
  return node;
};

function getCsrfToken() {
  const tokenInput = $("#csrfForm input[name='csrfmiddlewaretoken']");
  return tokenInput ? tokenInput.value : "";
}

function showError(msg) {
  const banner = $("#errorBanner");
  if (!msg) {
    banner.classList.add("hidden");
    banner.textContent = "";
    return;
  }
  banner.textContent = msg;
  banner.classList.remove("hidden");
}

async function apiGet(url) {
  const res = await fetch(url, { credentials: "include" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

async function apiPost(url, body) {
  const res = await fetch(url, {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCsrfToken(),
    },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function monthLabel(year, month) {
  const dt = new Date(year, month - 1, 1);
  return dt.toLocaleString(undefined, { month: "long", year: "numeric" });
}

function toISODate(d) {
  return d.toISOString().slice(0, 10);
}

function parseISODate(iso) {
  const [y, m, day] = iso.split("-").map((x) => parseInt(x, 10));
  return new Date(y, m - 1, day);
}

function statusBadgeClass(status) {
  if (status === "pending") return "pending";
  if (status === "active") return "approved";
  if (status === "approved") return "approved";
  if (status === "completed") return "completed";
  if (status === "cancelled") return "cancelled";
  if (status === "rejected") return "rejected";
  return "";
}

function typeColorClass(typeName) {
  const t = (typeName || "").toLowerCase();
  if (t.includes("vac")) return "vacation";
  if (t.includes("earned")) return "vacation";
  if (t.includes("sick")) return "sick";
  return "other";
}

function renderRequestsTable(container, requests, { showEmployee = true, showActions = false, showManagerComment = false } = {}) {
  if (!requests || requests.length === 0) {
    container.innerHTML = `<div class="muted">No requests found.</div>`;
    return;
  }

  const table = el("table");
  const thead = el("thead");
  const trh = el("tr");
  if (showEmployee) trh.appendChild(el("th", { className: "" }, ["Employee"]));
  trh.appendChild(el("th", {}, ["Leave"]));
  trh.appendChild(el("th", {}, ["Start"]));
  trh.appendChild(el("th", {}, ["End"]));
  trh.appendChild(el("th", {}, ["Days"]));
  trh.appendChild(el("th", {}, ["Status"]));
  trh.appendChild(el("th", {}, ["Reason"]));
  if (showManagerComment) trh.appendChild(el("th", {}, ["Admin Comment"]));
  if (showActions) trh.appendChild(el("th", {}, ["Review"]));
  thead.appendChild(trh);
  table.appendChild(thead);

  const tbody = el("tbody");
  for (const r of requests) {
    const tr = el("tr");
    if (showEmployee) tr.appendChild(el("td", {}, [r.employee_username || ""]));
    tr.appendChild(el("td", {}, [`${r.leave_type_name || ""}`]));
    tr.appendChild(el("td", {}, [r.start_date || ""]));
    tr.appendChild(el("td", {}, [r.end_date || ""]));
    tr.appendChild(el("td", {}, [String(r.requested_days || "")]));
    tr.appendChild(el("td", {}, [
      (() => {
        const badge = el("span", { className: `status ${statusBadgeClass(r.status)}` });
        badge.textContent = r.status;
        return badge;
      })(),
    ]));
    tr.appendChild(el("td", {}, [r.reason || ""]));
    if (showManagerComment) tr.appendChild(el("td", {}, [r.admin_comment || ""]));

    if (showActions) {
      const td = el("td");
      const rowActions = el("div", { className: "row-actions" });

      const textarea = el("textarea", { className: "comment-box", rows: "2", placeholder: "Manager comment (optional)" });
      rowActions.appendChild(textarea);

      const approveBtn = el("button", { type: "button", dataset: { action: "approve", requestId: String(r.id) }, className: "primary" }, ["Approve"]);
      const rejectBtn = el("button", { type: "button", dataset: { action: "reject", requestId: String(r.id) }, className: "danger" }, ["Reject"]);

      rowActions.appendChild(approveBtn);
      rowActions.appendChild(rejectBtn);
      td.appendChild(rowActions);
      tr.appendChild(td);
    }

    tbody.appendChild(tr);
  }

  table.appendChild(tbody);
  container.innerHTML = "";
  container.appendChild(table);
}

function renderLegend(container, leaveTypes) {
  if (!container) return;
  container.innerHTML = "";
  if (!Array.isArray(leaveTypes) || leaveTypes.length === 0) return;

  for (const lt of leaveTypes) {
    const dotClass = typeColorClass(lt.name);
    const item = el("div", { className: "legend-item" });
    item.appendChild(el("div", { className: `legend-dot ${dotClass}` }));
    item.appendChild(el("span", {}, [lt.name]));
    container.appendChild(item);
  }
}

function renderCalendarGrid(calendarEl, year, month, events) {
  calendarEl.innerHTML = "";

  const weekdayHeaders = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  for (const h of weekdayHeaders) calendarEl.appendChild(el("div", { className: "cal-head" }, [h]));

  // Map of ISO date -> array of events (for quick lookups).
  const map = {};
  for (const ev of events || []) {
    const start = parseISODate(ev.start_date);
    const end = parseISODate(ev.end_date);
    const day = new Date(start.getFullYear(), start.getMonth(), start.getDate());

    while (day <= end) {
      const key = toISODate(day);
      map[key] = map[key] || [];
      map[key].push(ev);
      day.setDate(day.getDate() + 1);
    }
  }

  const first = new Date(year, month - 1, 1);
  // Convert JS day (Sun=0) to Mon=0..Sun=6
  const jsDay = first.getDay();
  const monBasedOffset = (jsDay + 6) % 7;

  const daysInMonth = new Date(year, month, 0).getDate();

  // Render 6 weeks for stable layout.
  const totalCells = 42;
  for (let i = 0; i < totalCells; i++) {
    const cellIndex = i - monBasedOffset;
    const isCurrentMonth = cellIndex >= 0 && cellIndex < daysInMonth;
    const dayNum = isCurrentMonth ? cellIndex + 1 : "";

    const dayIso = isCurrentMonth ? toISODate(new Date(year, month - 1, dayNum)) : null;
    const dayMarks = dayIso && map[dayIso] ? map[dayIso] : [];

    const dayCell = el("div", { className: `day ${isCurrentMonth ? "" : "dim"}` });
    const top = el("div", { className: "day-num" }, [dayNum || ""]);
    dayCell.appendChild(top);

    if (dayMarks.length > 0) {
      const marks = el("div", { className: "marks" });
      // One dot per event range (dedup lightly by leave_type name).
      const seen = new Set();
      for (const m of dayMarks) {
        const key = `${m.leave_type}:${m.employee_username}`;
        if (seen.has(key)) continue;
        seen.add(key);
        const dot = el("div", { className: `mark ${typeColorClass(m.leave_type)}` });
        dot.title = `${m.employee_username} - ${m.leave_type} (${m.start_date} to ${m.end_date})`;
        marks.appendChild(dot);
      }
      dayCell.appendChild(marks);
    }

    calendarEl.appendChild(dayCell);
  }
}

async function loadCalendar(year, month) {
  const monthParam = `${year}-${String(month).padStart(2, "0")}`;
  const data = await apiGet(`/leaves/api/calendar/?month=${monthParam}`);
  const calendarEl = $("#calendar");

  renderCalendarGrid(calendarEl, year, month, data.events || []);
  $("#monthLabel").textContent = monthLabel(year, month);
}

function showEmployeeUI() {
  $("#employeePanel").classList.remove("hidden");
}

function showManagerUI() {
  $("#managerPanel").classList.remove("hidden");
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    showError("");

    const bootstrap = await apiGet("/leaves/api/bootstrap/");
    const role = bootstrap.role;

    const leaveTypeSelect = $("#leaveTypeSelect");
    const { leave_types: leaveTypes } = bootstrap;

    if (Array.isArray(leaveTypes) && leaveTypeSelect) {
      leaveTypeSelect.innerHTML = "";
      for (const lt of leaveTypes) {
        const opt = el("option", { value: String(lt.id) }, [lt.name]);
        leaveTypeSelect.appendChild(opt);
      }
    }

    renderLegend($("#legend"), leaveTypes);

    if (role === "employee") {
      showEmployeeUI();
      const balancesContainer = $("#balancesContainer");
      if (balancesContainer) {
        const balances = bootstrap.balances || [];
        if (balances.length === 0) {
          balancesContainer.textContent = "No balances available.";
        } else {
          const table = el("table");
          table.appendChild(el("thead"));
          const tbody = el("tbody");
          for (const b of balances) {
            const tr = el("tr");
            let label = b.leave_type_name || "";
            const lower = label.toLowerCase();
            if (lower.includes("vac")) label = "Vacation";
            if (lower.includes("sick")) label = "Sick";
            tr.appendChild(el("td", {}, [label]));
            tr.appendChild(el("td", {}, [String(b.days_available)]));
            tbody.appendChild(tr);
          }
          table.appendChild(tbody);
          balancesContainer.innerHTML = "";
          balancesContainer.appendChild(table);
        }
      }
    } else {
      showManagerUI();

      // Admin dashboard top cards/stats (only update if elements exist).
      if (bootstrap.admin_stats) {
        const { total_employees, pending_requests, approved_by_type } = bootstrap.admin_stats;
        const totalEmployeesEl = $("#totalEmployees");
        if (totalEmployeesEl) totalEmployeesEl.textContent = String(total_employees ?? 0);

        const pendingCountEl = $("#pendingCount");
        if (pendingCountEl) pendingCountEl.textContent = String(pending_requests ?? 0);

        const statsContainer = $("#statsContainer");
        if (statsContainer && Array.isArray(approved_by_type)) {
          statsContainer.innerHTML = "";
          for (const item of approved_by_type) {
            statsContainer.appendChild(
              el("div", { className: "muted" }, [`${item.leave_type_name}: ${item.count}`])
            );
          }
        }
      }
    }

    // Requests rendering.
    const requestsData = await apiGet("/leaves/api/requests/");
    const requests = requestsData.requests || [];

    if (role === "employee") {
      renderRequestsTable($("#requestsContainer"), requests);
    } else {
      const pending = requests.filter((r) => r.status === "pending");
      renderRequestsTable($("#pendingContainer"), pending, { showEmployee: true, showActions: true, showManagerComment: true });
      const managerRequestsEl = $("#managerRequestsContainer");
      if (managerRequestsEl) {
        renderRequestsTable(managerRequestsEl, requests, { showEmployee: true, showManagerComment: true });
      }
    }

    // Calendar controls.
    const now = new Date();
    let year = now.getFullYear();
    let month = now.getMonth() + 1;

    await loadCalendar(year, month);

    $("#prevMonth").addEventListener("click", async () => {
      month -= 1;
      if (month < 1) {
        month = 12;
        year -= 1;
      }
      await loadCalendar(year, month);
    });

    $("#nextMonth").addEventListener("click", async () => {
      month += 1;
      if (month > 12) {
        month = 1;
        year += 1;
      }
      await loadCalendar(year, month);
    });

    // Employee: submit leave request.
    const requestForm = $("#requestForm");
    if (requestForm) {
      requestForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        showError("");

        const leaveTypeId = $("#leaveTypeSelect").value;
        const startDate = $("#startDate").value;
        const endDate = $("#endDate").value;
        const reason = $("#reason").value.trim();

        if (!leaveTypeId || !startDate || !endDate || !reason) {
          showError("Please fill all fields.");
          return;
        }

        const start = parseISODate(startDate);
        const end = parseISODate(endDate);
        if (end < start) {
          showError("End date must be on or after start date.");
          return;
        }

        try {
          await apiPost("/leaves/api/requests/create/", {
            leave_type_id: Number(leaveTypeId),
            start_date: startDate,
            end_date: endDate,
            // duration_type is required by the API; default to "long" for multi-day ranges.
            duration_type: "long",
            reason,
          });

          // Refresh after create.
          const data = await apiGet("/leaves/api/requests/");
          renderRequestsTable($("#requestsContainer"), data.requests || []);

          $("#reason").value = "";
          showError("");
        } catch (err) {
          showError(err.message || String(err));
        }
      });
    }

    // Manager: approve/reject actions.
    if (role !== "employee") {
      $("#pendingContainer").addEventListener("click", async (e) => {
        const btn = e.target.closest("button[data-action]");
        if (!btn) return;

        const requestId = btn.dataset.requestId;
        const action = btn.dataset.action;
        const row = btn.closest("tr");
        const commentBox = row ? row.querySelector(".comment-box") : null;
        const comment = commentBox ? commentBox.value : "";

        try {
          showError("");
          await apiPost(`/leaves/api/requests/${requestId}/review/`, { action, comment });

          const data = await apiGet("/leaves/api/requests/");
          const requests = data.requests || [];
          const pending = requests.filter((r) => r.status === "pending");
          renderRequestsTable($("#pendingContainer"), pending, { showEmployee: true, showActions: true, showManagerComment: true });
          const managerRequestsEl = $("#managerRequestsContainer");
          if (managerRequestsEl) {
            renderRequestsTable(managerRequestsEl, requests);
          }
          await loadCalendar(year, month);
        } catch (err) {
          showError(err.message || String(err));
        }
      });
    }
  } catch (err) {
    showError(err.message || String(err));
  }
});

