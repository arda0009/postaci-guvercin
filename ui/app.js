(() => {
  "use strict";

  const el = (id) => document.getElementById(id);

  let currentView = "inbox";
  let currentSettings = null;
  let lastDialTotal = 30;

  function escHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtPostmark(ts) {
    if (!ts) return "—";
    const d = new Date(ts * 1000);
    return d.toLocaleString("tr-TR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
  }

  function showToast(msg) {
    const t = el("toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(window.__pgToast);
    window.__pgToast = setTimeout(() => t.classList.add("hidden"), 3000);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    return res.json();
  }

  // =========================================================================
  // Durum & Geri Sayım Halkası
  // =========================================================================
  async function refreshStatus() {
    const res = await api("/api/status");
    if (!res.ok) return;
    const st = res.status;
    lastDialTotal = Math.max(10, st.poll_seconds || 30);

    const lamp = el("status-lamp");
    const txt = el("status-text");
    const emb = el("pigeon-emblem");
    lamp.className = "lamp";
    emb.classList.remove("flying");

    if (!st.configured) {
      txt.textContent = "Kurulum Gerekli";
      el("ledger-state").textContent = "Bağlı değil";
      el("setup-reminder").classList.remove("hidden");
      el("setup-dot").classList.remove("ok");
    } else if (st.state === "checking") {
      lamp.classList.add("busy");
      emb.classList.add("flying");
      txt.textContent = "Posta Yoklanıyor";
      el("ledger-state").textContent = "Kontrol";
      el("setup-reminder").classList.add("hidden");
      el("setup-dot").classList.add("ok");
    } else if (st.state === "error") {
      lamp.classList.add("err");
      txt.textContent = "Bağlantı Hatası";
      el("ledger-state").textContent = "Hata";
      el("setup-reminder").classList.add("hidden");
      el("setup-dot").classList.remove("ok");
    } else {
      lamp.classList.add("on");
      txt.textContent = st.quiet_active ? "Sessiz Saat" : "Nöbette";
      el("ledger-state").textContent = st.quiet_active ? "Sessiz" : "Aktif";
      el("setup-reminder").classList.add("hidden");
      el("setup-dot").classList.add("ok");
    }

    el("ledger-poll").textContent = `${st.poll_seconds} sn`;

    const badge = el("unread-seal");
    badge.textContent = st.unread_count;
    badge.classList.toggle("hidden", st.unread_count <= 0);

    // Dairesel sayaç
    const secs = st.configured ? st.seconds_to_next : 0;
    el("dial-secs").textContent = st.configured ? `${secs}s` : "—";
    const circ = 100.5;
    const pct = st.configured ? Math.min(1, Math.max(0, secs / lastDialTotal)) : 0;
    el("dial-arc").style.strokeDashoffset = (circ * (1 - pct)).toFixed(1);
  }

  // =========================================================================
  // VIP Zarflar (Inbox)
  // =========================================================================
  async function loadMails() {
    const res = await api("/api/mails");
    if (!res.ok) return;
    const box = el("envelopes-list");
    if (!res.mails.length) {
      box.innerHTML = `
        <div class="empty-folio">
          <svg width="46" height="46" viewBox="0 0 64 64" fill="none">
            <rect x="8" y="16" width="48" height="34" rx="4" stroke="var(--ink-muted)" stroke-width="2.2"/>
            <path d="M10 18L32 35L54 18" stroke="var(--ink-muted)" stroke-width="2.2"/>
            <circle cx="32" cy="34" r="5" fill="var(--wax)"/>
          </svg>
          <h3>Henüz yakalanan VIP zarf yok</h3>
          <p>Kurallarına uyan yeni bir mail geldiğinde mühürlü kart olarak burada belirecek.</p>
        </div>`;
      return;
    }

    box.innerHTML = res.mails
      .map((m) => {
        const gmailSearch = `https://mail.google.com/mail/u/0/#search/${encodeURIComponent(`from:(${m.sender_email}) subject:(${m.subject})`)}`;
        const isCrit = m.priority === "critical";
        const isUnread = !m.is_read;
        return `
        <article class="envelope-card ${isUnread ? "unread" : ""}">
          ${isCrit || isUnread ? '<div class="airmail-stripe"></div>' : ""}
          <div class="envelope-inner">
            <div class="env-top">
              <div class="env-sender-row">
                <span class="rule-tag ${isCrit ? "critical" : ""}">${escHtml(m.rule_name)}</span>
                <span class="env-sender">${escHtml(m.sender_name)}</span>
                <span class="env-email">&lt;${escHtml(m.sender_email)}&gt;</span>
              </div>
              <span class="postmark">${fmtPostmark(m.received_at)}</span>
            </div>
            <h3 class="env-subject">${escHtml(m.subject)}</h3>
            <p class="env-snippet">${escHtml(m.snippet || "İçerik önizlemesi yok.")}</p>
            <div class="env-actions">
              <div>
                ${isUnread ? `<span class="wax-badge-inline">● Okunmamış Mühür</span>` : `<span class="mono-badge">Okundu</span>`}
              </div>
              <div class="btn-group-row" style="margin:0;">
                <a class="btn-stamp" style="text-decoration:none;" href="${gmailSearch}" target="_blank" rel="noopener">Gmail'de Aç ↗</a>
                ${isUnread ? `<button class="btn-brass" data-read-id="${m.id}">Okundu Mühürle</button>` : ""}
                <button class="btn-stamp" data-del-mail="${m.id}">Arşivden Kaldır</button>
              </div>
            </div>
          </div>
        </article>`;
      })
      .join("");

    box.querySelectorAll("[data-read-id]").forEach((b) => {
      b.addEventListener("click", async () => {
        await api("/api/mails/read", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: Number(b.dataset.readId) }),
        });
        loadMails();
        refreshStatus();
      });
    });

    box.querySelectorAll("[data-del-mail]").forEach((b) => {
      b.addEventListener("click", async () => {
        await api("/api/mails/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: Number(b.dataset.delMail) }),
        });
        loadMails();
        refreshStatus();
      });
    });
  }

  // =========================================================================
  // Kurallar & Simülatör
  // =========================================================================
  async function loadRules() {
    const res = await api("/api/rules");
    if (!res.ok) return;
    el("rules-count").textContent = res.rules.filter((r) => r.enabled).length;

    const box = el("rules-list");
    if (!res.rules.length) {
      box.innerHTML = `<div class="empty-folio"><p>Henüz nöbet kuralı yok.</p></div>`;
      return;
    }

    box.innerHTML = res.rules
      .map((r) => {
        const expText = r.expires_at ? ` • Bitiş: ${fmtPostmark(r.expires_at)}` : "";
        const shotText = r.one_shot ? " • Tek Seferlik" : "";
        return `
        <div class="rule-card ${r.enabled ? "" : "disabled"}">
          <div>
            <div class="env-sender-row">
              <span class="rule-tag ${r.priority === "critical" ? "critical" : ""}">${r.priority === "critical" ? "KRİTİK" : "NORMAL"}</span>
              <strong>${escHtml(r.name)}</strong>
            </div>
            <div class="rule-meta">
              ${r.sender_pattern ? `Kimden: <strong>${escHtml(r.sender_pattern)}</strong> ` : ""}
              ${r.subject_keywords ? `• Kelime: <strong>${escHtml(r.subject_keywords)}</strong>` : ""}
              ${r.exclude_keywords ? ` • Hariç: ${escHtml(r.exclude_keywords)}` : ""}
              ${shotText}${expText} • Yakalama: ${r.hit_count}
            </div>
          </div>
          <div class="btn-group-row" style="margin:0;">
            <button class="btn-stamp" data-toggle-rule="${r.id}" data-enabled="${r.enabled ? 0 : 1}">${r.enabled ? "Duraklat" : "Aç"}</button>
            <button class="btn-stamp" data-del-rule="${r.id}">Sil</button>
          </div>
        </div>`;
      })
      .join("");

    box.querySelectorAll("[data-toggle-rule]").forEach((b) => {
      b.addEventListener("click", async () => {
        await api("/api/rules/toggle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: Number(b.dataset.toggleRule), enabled: b.dataset.enabled === "1" }),
        });
        loadRules();
      });
    });

    box.querySelectorAll("[data-del-rule]").forEach((b) => {
      b.addEventListener("click", async () => {
        await api("/api/rules/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: Number(b.dataset.delRule) }),
        });
        loadRules();
      });
    });
  }

  async function runSimulator() {
    const sender_email = el("sim-sender").value.trim();
    const subject = el("sim-subject").value.trim();
    const out = el("sim-result");
    if (!sender_email && !subject) {
      out.className = "sim-result";
      out.textContent = "Örnek bir gönderen veya konu yazarak kurallarını anında dene.";
      return;
    }
    const res = await api("/api/rules/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sender_name: sender_email, sender_email, subject }),
    });
    if (res.matched) {
      out.className = "sim-result matched";
      out.textContent = `YAKALANDI → "${res.matched.name}" (${res.matched.priority.toUpperCase()})`;
    } else {
      out.className = "sim-result";
      out.textContent = "Eşleşen kural yok — bu mail sessizce atlanır.";
    }
  }

  // =========================================================================
  // Ayarlar & Kayıtlar
  // =========================================================================
  async function loadSettings() {
    const res = await api("/api/settings");
    if (!res.ok) return;
    const s = res.settings;
    currentSettings = s;

    el("s-email").value = s.email || "";
    el("s-host").value = s.imap_host || "imap.gmail.com";
    el("s-poll").value = String(s.poll_seconds || 30);
    el("s-ntfy-topic").value = s.ntfy_topic || "";
    el("s-toast").checked = Boolean(s.toast_enabled);
    el("s-sound").checked = Boolean(s.sound_enabled);
    el("s-autostart").checked = Boolean(s.autostart);
    el("s-quiet").checked = Boolean(s.quiet_enabled);
    el("s-qstart").value = s.quiet_start || "23:00";
    el("s-qend").value = s.quiet_end || "08:00";
    el("s-pass-status").textContent = s.has_password ? "Kayıtlı şifre DPAPI ile şifrelenmiş durumda." : "Henüz uygulama şifresi kaydedilmedi.";

    el("ledger-ntfy").textContent = s.ntfy_topic ? s.ntfy_topic : "Kapalı";
    el("ledger-quiet").textContent = s.quiet_enabled ? `${s.quiet_start}–${s.quiet_end}` : "Kapalı";
  }

  async function loadLogs() {
    const res = await api("/api/logs");
    if (!res.ok) return;
    const box = el("logs-list");
    if (!res.logs.length) {
      box.innerHTML = `<span style="color:var(--ink-muted)">Henüz kayıt yok.</span>`;
      return;
    }
    box.innerHTML = res.logs
      .map(
        (l) => `
      <div class="log-line">
        <span class="log-time">${fmtPostmark(l.created_at)}</span>
        <span class="log-lvl lvl-${escHtml(l.level)}">[${escHtml(l.level).toUpperCase()}]</span>
        <span>${escHtml(l.message)}</span>
      </div>`
      )
      .join("");
  }

  // =========================================================================
  // Etkileşimler
  // =========================================================================
  function switchView(view) {
    currentView = view;
    document.querySelectorAll(".rail-tab").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    document.querySelectorAll(".folio-view").forEach((v) => v.classList.toggle("hidden", v.id !== `view-${view}`));
    if (view === "inbox") loadMails();
    if (view === "rules") loadRules();
    if (view === "setup") loadSettings();
    if (view === "logs") loadLogs();
  }

  document.querySelectorAll(".rail-tab").forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.view)));
  el("btn-go-setup").addEventListener("click", () => switchView("setup"));

  el("btn-poll-now").addEventListener("click", async () => {
    el("pigeon-emblem").classList.add("flying");
    const res = await api("/api/poll-now", { method: "POST", body: "{}" });
    refreshStatus();
    loadMails();
    loadLogs();
    if (res.result?.ok) {
      showToast(res.result.matched > 0 ? `${res.result.matched} yeni VIP zarf yakalandı!` : "Kontrol edildi, yeni VIP ileti yok.");
    } else if (res.result?.reason === "unconfigured") {
      showToast("Önce Gmail & Telefon sekmesinden hesabını bağla.");
      switchView("setup");
    } else {
      showToast(res.result?.reason || "Kontrol tamamlandı.");
    }
  });

  el("btn-mark-all-read").addEventListener("click", async () => {
    await api("/api/mails/read", { method: "POST", body: "{}" });
    loadMails();
    refreshStatus();
    showToast("Tüm zarflar okundu olarak mühürlendi.");
  });

  el("rule-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: el("r-name").value,
      sender_pattern: el("r-sender").value,
      subject_keywords: el("r-subject").value,
      exclude_keywords: el("r-exclude").value,
      priority: el("r-priority").value,
      watch_days: Number(el("r-days").value),
      one_shot: el("r-oneshot").checked,
    };
    const res = await api("/api/rules/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      el("rule-form").reset();
      loadRules();
      showToast("Yeni nöbet kuralı eklendi.");
    }
  });

  el("sim-sender").addEventListener("input", runSimulator);
  el("sim-subject").addEventListener("input", runSimulator);

  el("settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      email: el("s-email").value,
      app_password: el("s-pass").value,
      imap_host: el("s-host").value,
      poll_seconds: Number(el("s-poll").value),
      ntfy_topic: el("s-ntfy-topic").value,
      toast_enabled: el("s-toast").checked,
      sound_enabled: el("s-sound").checked,
      autostart: el("s-autostart").checked,
      quiet_enabled: el("s-quiet").checked,
      quiet_start: el("s-qstart").value,
      quiet_end: el("s-qend").value,
    };
    const res = await api("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      el("s-pass").value = "";
      await loadSettings();
      await refreshStatus();
      showToast("Ayarlar kaydedildi ve şifre DPAPI ile korundu.");
    }
  });

  el("btn-test-gmail").addEventListener("click", async () => {
    const fb = el("setup-feedback");
    fb.className = "sim-result";
    fb.classList.remove("hidden");
    fb.textContent = "Gmail IMAP bağlantısı test ediliyor...";
    const res = await api("/api/test-gmail", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: el("s-email").value,
        app_password: el("s-pass").value,
        imap_host: el("s-host").value,
      }),
    });
    fb.className = res.ok ? "sim-result matched" : "sim-result";
    fb.textContent = res.message;
    showToast(res.message);
  });

  el("btn-test-ntfy").addEventListener("click", async () => {
    const fb = el("setup-feedback");
    const res = await api("/api/test-ntfy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ntfy_topic: el("s-ntfy-topic").value }),
    });
    fb.className = res.ok ? "sim-result matched" : "sim-result";
    fb.classList.remove("hidden");
    fb.textContent = res.message;
    showToast(res.message);
  });

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("pg_theme", theme);
    el("theme-label").textContent = theme === "parchment" ? "Gece Telgrafı" : "Sıcak Parşömen";
  }

  el("btn-theme").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || "parchment";
    applyTheme(cur === "parchment" ? "telegraph" : "parchment");
  });

  applyTheme(localStorage.getItem("pg_theme") || "parchment");
  loadSettings();
  loadMails();
  loadRules();
  refreshStatus();
  setInterval(() => {
    refreshStatus();
    if (currentView === "inbox") loadMails();
  }, 1000);
})();
