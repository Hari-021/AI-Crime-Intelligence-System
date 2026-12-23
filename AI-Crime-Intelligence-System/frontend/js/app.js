/* AI Crime Intelligence System - shared client code.
   Exposes a single global namespace: window.CIS */
(function () {
  "use strict";

  const TOKEN_KEY = "cis_token";
  const USER_KEY = "cis_user";
  const THEME_KEY = "cis_theme";

  const NAV = {
    citizen: [
      { section: "Citizen" },
      { href: "dashboard.html", icon: "fa-gauge", label: "Dashboard", key: "dashboard" },
      { href: "complaint.html", icon: "fa-file-circle-plus", label: "Register Complaint", key: "complaint" },
      { href: "voice.html", icon: "fa-microphone", label: "Voice Complaint", key: "voice" },
      { href: "evidence.html", icon: "fa-image", label: "Evidence Upload", key: "evidence" },
      { href: "tracking.html", icon: "fa-route", label: "Track Complaints", key: "tracking" },
      { href: "map.html", icon: "fa-map-location-dot", label: "Crime Map", key: "map" },
      { href: "profile.html", icon: "fa-user-gear", label: "Profile & Settings", key: "profile" },
    ],
    officer: [
      { section: "Officer" },
      { href: "dashboard.html", icon: "fa-gauge", label: "My Dashboard", key: "dashboard" },
      { href: "tracking.html", icon: "fa-inbox", label: "Assigned Cases", key: "tracking" },
      { href: "map.html", icon: "fa-map-location-dot", label: "Crime Map", key: "map" },
      { href: "analytics.html", icon: "fa-chart-pie", label: "Analytics & Reports", key: "analytics" },
      { href: "profile.html", icon: "fa-user-gear", label: "Profile & Settings", key: "profile" },
    ],
    admin: [
      { section: "Administration" },
      { href: "admin.html", icon: "fa-shield-halved", label: "Command Dashboard", key: "admin" },
      { href: "tracking.html", icon: "fa-list-check", label: "All Complaints", key: "tracking" },
      { href: "map.html", icon: "fa-map-location-dot", label: "Crime Map", key: "map" },
      { href: "analytics.html", icon: "fa-chart-pie", label: "Analytics & Reports", key: "analytics" },
      { href: "users.html", icon: "fa-users-gear", label: "User Management", key: "users" },
      { href: "profile.html", icon: "fa-user-gear", label: "Profile & Settings", key: "profile" },
    ],
  };

  const CIS = {
    NAV,
    get token() { return localStorage.getItem(TOKEN_KEY); },
    get user() {
      try { return JSON.parse(localStorage.getItem(USER_KEY) || "null"); } catch (e) { return null; }
    },

    /* ---------- Escaping and formatting ---------- */
    esc(value) {
      return String(value === null || value === undefined ? "" : value)
        .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    },
    fmtDate(value, withTime = true) {
      if (!value) return "-";
      const d = new Date(value);
      if (isNaN(d)) return "-";
      const opts = withTime
        ? { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }
        : { day: "2-digit", month: "short", year: "numeric" };
      return d.toLocaleString(undefined, opts);
    },
    priorityBadge(p) {
      const label = CIS.esc(p || "Low");
      return `<span class="badge p-${CIS.esc(p)}"><i class="fa-solid fa-circle fa-2xs"></i>${label}</span>`;
    },
    statusBadge(s) { return `<span class="badge s-badge">${CIS.esc(s)}</span>`; },

    /* ---------- Toasts ---------- */
    toast(message, type = "info", timeout = 4200) {
      let stack = document.querySelector(".toast-stack");
      if (!stack) {
        stack = document.createElement("div");
        stack.className = "toast-stack";
        stack.setAttribute("role", "status");
        stack.setAttribute("aria-live", "polite");
        document.body.appendChild(stack);
      }
      const el = document.createElement("div");
      el.className = `toast ${type}`;
      el.textContent = message;
      stack.appendChild(el);
      setTimeout(() => el.remove(), timeout);
    },

    /* ---------- API client ---------- */
    async api(path, options = {}) {
      const { method = "GET", body, form, auth = true, raw = false } = options;
      const headers = {};
      if (auth && CIS.token) headers["Authorization"] = `Bearer ${CIS.token}`;
      let payload;
      if (form) {
        payload = form;
      } else if (body !== undefined) {
        headers["Content-Type"] = "application/json";
        payload = JSON.stringify(body);
      }
      let response;
      try {
        response = await fetch(path, { method, headers, body: payload });
      } catch (networkError) {
        CIS.toast("Cannot reach the server. Check that the application is running.", "error");
        throw networkError;
      }
      if (response.status === 401 && auth) {
        CIS.logout(false);
        throw new Error("Session expired");
      }
      if (raw) {
        if (!response.ok) throw new Error(await CIS.errorMessage(response));
        return response;
      }
      const data = response.status === 204 ? null : await response.json().catch(() => null);
      if (!response.ok) throw new Error(CIS.errorMessage_(response, data));
      return data;
    },
    async errorMessage(response) {
      const data = await response.json().catch(() => null);
      return CIS.errorMessage_(response, data);
    },
    errorMessage_(response, data) {
      if (data && Array.isArray(data.errors) && data.errors.length) {
        return data.errors.map((e) => `${e.field ? e.field + ": " : ""}${e.message}`).join("; ");
      }
      if (data && typeof data.detail === "string") return data.detail;
      return `Request failed (${response.status})`;
    },

    /* ---------- Session ---------- */
    saveSession(token, role) {
      localStorage.setItem(TOKEN_KEY, token);
      localStorage.setItem("cis_role", role);
    },
    async loadProfile() {
      const profile = await CIS.api("/api/auth/profile");
      localStorage.setItem(USER_KEY, JSON.stringify(profile));
      localStorage.setItem("cis_role", profile.role);
      return profile;
    },
    logout(redirect = true) {
      const token = CIS.token;
      if (token) {
        fetch("/api/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
      }
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(USER_KEY);
      localStorage.removeItem("cis_role");
      if (redirect) window.location.href = "login.html";
    },

    /* Redirects to login when not signed in; resolves with the profile when allowed. */
    async requireAuth(allowedRoles) {
      if (!CIS.token) {
        window.location.href = "login.html";
        return new Promise(() => {});
      }
      let profile;
      try {
        profile = await CIS.loadProfile();
      } catch (e) {
        window.location.href = "login.html";
        return new Promise(() => {});
      }
      if (allowedRoles && !allowedRoles.includes(profile.role)) {
        CIS.toast("You do not have access to that page.", "error");
        window.location.href = CIS.homeFor(profile.role);
        return new Promise(() => {});
      }
      return profile;
    },
    homeFor(role) {
      return role === "admin" ? "admin.html" : "dashboard.html";
    },

    /* ---------- Theme ---------- */
    applyTheme(theme) {
      document.documentElement.setAttribute("data-theme", theme);
      localStorage.setItem(THEME_KEY, theme);
      const icon = document.getElementById("theme-icon");
      if (icon) icon.className = theme === "light" ? "fa-solid fa-moon" : "fa-solid fa-sun";
    },
    initTheme() {
      CIS.applyTheme(localStorage.getItem(THEME_KEY) || "dark");
    },
    toggleTheme() {
      CIS.applyTheme(document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light");
    },

    /* ---------- Shell (sidebar + topbar) ---------- */
    mountShell(activeKey, profile) {
      CIS.initTheme();
      const role = profile.role;
      const links = (NAV[role] || NAV.citizen).map((item) => {
        if (item.section) return `<div class="nav-section nav-label-section">${CIS.esc(item.section)}</div>`;
        const active = item.key === activeKey ? " active" : "";
        return `<a class="nav-link${active}" href="${item.href}"><i class="fa-solid ${item.icon}"></i><span class="nav-label">${CIS.esc(item.label)}</span></a>`;
      }).join("");

      const shell = document.getElementById("shell");
      shell.classList.add("shell");
      shell.innerHTML = `
        <aside class="sidebar" id="sidebar" aria-label="Main navigation">
          <div class="brand">
            <div class="brand-mark"><i class="fa-solid fa-shield-halved"></i></div>
            <div class="brand-text">CIS<small>Crime Intelligence</small></div>
          </div>
          ${links}
          <div style="margin-top:auto"></div>
          <button class="nav-link" id="sidebar-collapse" type="button" aria-label="Collapse sidebar">
            <i class="fa-solid fa-angles-left"></i><span class="nav-label">Collapse</span>
          </button>
        </aside>
        <div class="main">
          <header class="topbar">
            <button class="icon-btn menu-toggle" id="menu-toggle" aria-label="Open navigation"><i class="fa-solid fa-bars"></i></button>
            <div class="small muted">Signed in as <strong style="color:var(--text)">${CIS.esc(profile.full_name)}</strong>
              <span class="badge s-badge" style="margin-left:6px">${CIS.esc(role)}</span></div>
            <div class="spacer"></div>
            <button class="icon-btn" id="theme-toggle" aria-label="Toggle light and dark theme"><i id="theme-icon" class="fa-solid fa-sun"></i></button>
            <div style="position:relative">
              <button class="icon-btn" id="notif-btn" aria-label="Notifications"><i class="fa-regular fa-bell"></i></button>
              <div class="notif-panel hidden" id="notif-panel" role="region" aria-label="Notifications"></div>
            </div>
            <button class="btn btn-ghost btn-sm" id="logout-btn"><i class="fa-solid fa-right-from-bracket"></i> Log out</button>
          </header>
          <main class="content" id="content"></main>
        </div>`;

      CIS.applyTheme(localStorage.getItem(THEME_KEY) || "dark");
      document.getElementById("theme-toggle").addEventListener("click", CIS.toggleTheme);
      document.getElementById("logout-btn").addEventListener("click", () => CIS.logout(true));
      document.getElementById("sidebar-collapse").addEventListener("click", () => {
        document.getElementById("sidebar").classList.toggle("collapsed");
      });
      document.getElementById("menu-toggle").addEventListener("click", () => {
        document.getElementById("sidebar").classList.toggle("open");
      });
      document.getElementById("notif-btn").addEventListener("click", CIS.toggleNotifications);
      document.addEventListener("click", (e) => {
        const panel = document.getElementById("notif-panel");
        if (panel && !panel.contains(e.target) && e.target.closest("#notif-btn") === null) {
          panel.classList.add("hidden");
        }
      });
      CIS.refreshNotifications();
      setInterval(CIS.refreshNotifications, 30000);
    },

    /* ---------- Notifications ---------- */
    async refreshNotifications() {
      try {
        const data = await CIS.api("/api/notifications");
        const btn = document.getElementById("notif-btn");
        if (!btn) return;
        btn.querySelectorAll(".badge-dot").forEach((n) => n.remove());
        if (data.unread_count > 0) {
          const dot = document.createElement("span");
          dot.className = "badge-dot";
          dot.textContent = data.unread_count > 9 ? "9+" : String(data.unread_count);
          btn.appendChild(dot);
        }
        CIS._notifications = data.items;
      } catch (e) { /* silent: notifications are non-critical */ }
    },
    toggleNotifications() {
      const panel = document.getElementById("notif-panel");
      panel.classList.toggle("hidden");
      if (panel.classList.contains("hidden")) return;
      const items = CIS._notifications || [];
      panel.innerHTML = items.length
        ? items.map((n) => `<div class="notif-item ${n.is_read ? "" : "unread"}" data-id="${n.id}">
            ${CIS.esc(n.message)}<div class="small muted">${CIS.fmtDate(n.created_at)}</div></div>`).join("")
        : `<div class="notif-item muted">No notifications yet.</div>`;
      panel.querySelectorAll("[data-id]").forEach((el) => {
        el.addEventListener("click", async () => {
          await CIS.api(`/api/notifications/${el.dataset.id}/read`, { method: "PATCH" }).catch(() => {});
          el.classList.remove("unread");
          CIS.refreshNotifications();
        });
      });
    },

    /* ---------- Small helpers ---------- */
    setLoading(el, rows = 3) {
      el.innerHTML = Array.from({ length: rows }, () => `<div class="skeleton" style="margin:10px 0;height:18px"></div>`).join("");
    },
    emptyState(icon, text) {
      return `<div class="empty"><i class="fa-solid ${icon}"></i>${CIS.esc(text)}</div>`;
    },
    /* Disable a button while an async action runs, and show a toast on failure. */
    async withBusy(button, action) {
      const original = button.innerHTML;
      button.disabled = true;
      try {
        return await action();
      } catch (err) {
        // The failure is shown to the user here; callers do not need to handle it again.
        CIS.toast(err.message || "Something went wrong", "error");
        return undefined;
      } finally {
        button.disabled = false;
        button.innerHTML = original;
      }
    },
    /* Show mobile-friendly validation errors next to fields. */
    setFieldError(input, message) {
      const holder = input.parentElement.querySelector(".field-error");
      input.classList.toggle("invalid", !!message);
      if (holder) holder.textContent = message || "";
    },
    /* Lightweight validators */
    isEmail(v) { return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v); },
    isPhone(v) { return !v || /^\+?[0-9 -]{7,20}$/.test(v); },
  };

  window.CIS = CIS;
  document.addEventListener("DOMContentLoaded", CIS.initTheme);
})();
