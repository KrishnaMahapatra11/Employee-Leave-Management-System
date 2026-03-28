(function () {
  function $(sel) {
    return document.querySelector(sel);
  }

  function getCsrfToken() {
    const scopedTokenInput = $("#csrfForm input[name='csrfmiddlewaretoken']");
    if (scopedTokenInput && scopedTokenInput.value) return scopedTokenInput.value;

    const anyTokenInput = document.querySelector("input[name='csrfmiddlewaretoken']");
    if (anyTokenInput && anyTokenInput.value) return anyTokenInput.value;

    const cookieMatch = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return cookieMatch ? decodeURIComponent(cookieMatch[1]) : "";
  }

  function notificationTarget(message) {
    const text = String(message || "").toLowerCase();
    const isRequestRelated =
      text.includes("leave request") ||
      text.includes("your leave was approved") ||
      text.includes("your leave was rejected") ||
      text.includes("new leave request");

    if (!isRequestRelated) return "";

    if (window.location.pathname.startsWith("/admin/")) {
      return "/admin/approvals/";
    }

    if (text.includes("approved")) {
      return "/employee/requests/?status=approved#leaveHistorySection";
    }
    if (text.includes("rejected")) {
      return "/employee/requests/?status=rejected#leaveHistorySection";
    }
    if (text.includes("pending")) {
      return "/employee/requests/?status=pending#leaveHistorySection";
    }
    return "/employee/requests/#leaveHistorySection";
  }

  function fmtTime(iso) {
    try {
      const d = new Date(iso);
      return d.toLocaleString();
    } catch {
      return "";
    }
  }

  function ensureBellUI() {
    const bellBtn = document.querySelector("[data-notification-bell]");
    if (!bellBtn) return null;

    let badge = bellBtn.querySelector(".ems-icon-badge");
    if (!badge) {
      badge = document.createElement("span");
      badge.className = "ems-icon-badge hidden";
      badge.textContent = "0";
      bellBtn.appendChild(badge);
    }

    let dropdown = document.querySelector("[data-notification-dropdown]");
    if (!dropdown) {
      dropdown = document.createElement("div");
      dropdown.className = "ems-dropdown ems-dropdown-portal hidden";
      dropdown.setAttribute("data-notification-dropdown", "1");
      dropdown.innerHTML = `
        <div class="ems-dropdown-title">
          <span>Notifications</span>
          <button type="button" data-notification-mark-all>Mark all read</button>
        </div>
        <div data-notification-list></div>
        <div class="muted" data-notification-empty style="margin:6px; font-weight:600; color:rgba(11,46,87,0.65);"></div>
      `;

      // Attach to body to avoid clipping/stacking issues behind dashboard cards.
      document.body.appendChild(dropdown);
    }

    return { bellBtn, badge, dropdown };
  }

  function positionDropdown(bellBtn, dropdown) {
    if (!bellBtn || !dropdown) return;
    const rect = bellBtn.getBoundingClientRect();
    const vw = window.innerWidth || document.documentElement.clientWidth;
    const margin = 12;
    const width = Math.min(360, vw - margin * 2);

    dropdown.style.width = `${width}px`;
    dropdown.style.maxWidth = `${vw - margin * 2}px`;

    const preferredLeft = rect.right - width;
    const left = Math.max(margin, Math.min(preferredLeft, vw - width - margin));
    const top = rect.bottom + 10;

    dropdown.style.left = `${left}px`;
    dropdown.style.top = `${top}px`;
  }

  async function fetchNotifications() {
    const res = await fetch("/leaves/api/notifications/", { credentials: "include" });
    return await res.json();
  }

  async function markRead(notificationId) {
    await fetch("/leaves/api/notifications/mark-read/", {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrfToken(),
      },
      body: JSON.stringify(notificationId ? { notification_id: notificationId } : {}),
    });
  }

  function renderList(dropdown, data, badge) {
    const list = dropdown.querySelector("[data-notification-list]");
    const empty = dropdown.querySelector("[data-notification-empty]");
    list.innerHTML = "";

    const items = (data && data.notifications) ? data.notifications : [];
    if (!items.length) {
      empty.textContent = "No notifications yet.";
      return;
    }
    empty.textContent = "";

    for (const n of items) {
      const item = document.createElement("div");
      item.className = `ems-notif-item ${n.is_read ? "" : "unread"}`.trim();
      item.setAttribute("data-notification-id", String(n.id));
      item.innerHTML = `
        <div class="ems-notif-msg">${n.message || ""}</div>
        <div class="ems-notif-time">${fmtTime(n.created_at)}</div>
      `;
      item.addEventListener("click", async function () {
        const target = notificationTarget(n.message);
        if (!n.is_read) {
          await markRead(n.id);
        }
        if (target) {
          window.location.href = target;
          return;
        }

        // Refresh after click for non-navigation notifications.
        const refreshed = await fetchNotifications();
        applyBadge(badge, refreshed);
        renderList(dropdown, refreshed, badge);
      });
      list.appendChild(item);
    }
  }

  function applyBadge(badge, data) {
    const unread = (data && typeof data.unread_count === "number") ? data.unread_count : 0;
    if (unread > 0) {
      badge.textContent = String(unread > 99 ? "99+" : unread);
      badge.classList.remove("hidden");
    } else {
      badge.textContent = "0";
      badge.classList.add("hidden");
    }
  }

  document.addEventListener("DOMContentLoaded", async function () {
    const ui = ensureBellUI();
    if (!ui) return;

    const { bellBtn, badge, dropdown } = ui;

    async function refresh() {
      const data = await fetchNotifications();
      applyBadge(badge, data);
      renderList(dropdown, data, badge);
    }

    await refresh();

    bellBtn.addEventListener("click", async function (e) {
      e.preventDefault();
      positionDropdown(bellBtn, dropdown);
      dropdown.classList.toggle("hidden");
      if (!dropdown.classList.contains("hidden")) {
        await refresh();
      }
    });

    document.addEventListener("click", function (e) {
      if (!dropdown || dropdown.classList.contains("hidden")) return;
      if (bellBtn.contains(e.target) || dropdown.contains(e.target)) return;
      dropdown.classList.add("hidden");
    });

    window.addEventListener("resize", function () {
      if (!dropdown.classList.contains("hidden")) {
        positionDropdown(bellBtn, dropdown);
      }
    });

    window.addEventListener("scroll", function () {
      if (!dropdown.classList.contains("hidden")) {
        positionDropdown(bellBtn, dropdown);
      }
    }, true);

    const markAll = dropdown.querySelector("[data-notification-mark-all]");
    markAll.addEventListener("click", async function (e) {
      e.preventDefault();
      await markRead(null);
      await refresh();
    });

    // Light polling to keep badge fresh.
    setInterval(refresh, 20000);
  });
})();

