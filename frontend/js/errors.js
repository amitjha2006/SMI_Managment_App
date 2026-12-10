/**
 * Error capture — manual testing aid.
 *
 * Captures:
 *   * window.onerror (JS runtime errors)
 *   * unhandled promise rejections
 *   * failed UI.api calls (wraps window.UI.api)
 *   * direct fetch network failures (wraps window.fetch)
 *
 * Entries are stored in localStorage under key mf_errors, capped at 50.
 * Survives SPA navigation. No toast spam — only a count badge on the
 * header button. Open the overlay to Copy All / Download JSON / Clear All.
 *
 * NOTE: captured messages / URLs may contain user-entered values or
 * internal paths. Testers should review before sharing exported data.
 */
window.Errors = (function () {
  const KEY = "mf_errors";
  const CAP = 50;

  function load() {
    try {
      const raw = localStorage.getItem(KEY);
      return raw ? JSON.parse(raw) : [];
    } catch (e) {
      return [];
    }
  }

  function save(arr) {
    try {
      localStorage.setItem(KEY, JSON.stringify(arr.slice(-CAP)));
    } catch (e) {
      // Storage full or disabled — drop silently.
    }
  }

  function add(entry) {
    const arr = load();
    arr.push(entry);
    save(arr);
    updateBadge(arr.length);
    renderIfOpen();
  }

  function entry(type, message, url, status, method) {
    return {
      time: new Date().toISOString(),
      type: type,          // js | rejection | api | fetch
      message: String(message || ""),
      url: url || "",
      status: status != null ? status : "",
      method: method || "",
    };
  }

  // ---------- capture hooks ----------

  function captureJS(msg, url, line, col) {
    add(entry("js", msg, url, "", ""));
  }

  function captureRejection(reason) {
    add(entry("rejection", reason && reason.message ? reason.message : String(reason),
              "", "", ""));
  }

  function captureApi(error, url, method) {
    add(entry("api", error && error.message ? error.message : String(error),
              url || "", "", method || ""));
  }

  function captureFetch(url, method) {
    add(entry("fetch", "Network request failed", url || "", "", method || ""));
  }

  // ---------- UI ----------

  let overlay = null;

  function updateBadge(count) {
    let badge = document.getElementById("errors-badge");
    if (!badge) {
      const btn = document.getElementById("errors-btn");
      if (!btn) return;
      badge = document.createElement("span");
      badge.id = "errors-badge";
      badge.className = "badge badge-danger";
      badge.style.marginLeft = "6px";
      badge.style.fontSize = "10px";
      badge.style.padding = "1px 5px";
      badge.style.borderRadius = "3px";
      btn.appendChild(badge);
    }
    if (count > 0) {
      badge.textContent = count;
      badge.style.display = "inline-block";
    } else {
      badge.style.display = "none";
    }
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function openOverlay() {
    if (overlay) { overlay.style.display = "block"; renderIfOpen(); return; }

    const wrap = document.createElement("div");
    wrap.style.position = "fixed";
    wrap.style.top = "0";
    wrap.style.left = "0";
    wrap.style.width = "100vw";
    wrap.style.height = "100vh";
    wrap.style.background = "rgba(0,0,0,0.5)";
    wrap.style.zIndex = "9999";
    wrap.style.display = "flex";
    wrap.style.alignItems = "center";
    wrap.style.justifyContent = "center";
    wrap.style.fontFamily = "system-ui, -apple-system, sans-serif";

    const panel = document.createElement("div");
    panel.style.background = "#fff";
    panel.style.border = "1px solid #ccc";
    panel.style.borderRadius = "8px";
    panel.style.width = "min(92vw, 980px)";
    panel.style.maxHeight = "min(90vh, 700px)";
    panel.style.display = "flex";
    panel.style.flexDirection = "column";
    panel.style.boxShadow = "0 10px 40px rgba(0,0,0,0.25)";

    const header = document.createElement("div");
    header.style.padding = "12px 16px";
    header.style.borderBottom = "1px solid #ddd";
    header.style.display = "flex";
    header.style.justifyContent = "space-between";
    header.style.alignItems = "center";
    header.innerHTML =
      "<div style='font-weight:600;font-size:15px;'>Captured Errors</div>" +
      "<div style='font-size:12px;color:#666;' id='errors-count'>0 entries</div>";

    const warn = document.createElement("div");
    warn.style.padding = "8px 16px";
    warn.style.borderBottom = "1px solid #eee";
    warn.style.fontSize = "11px";
    warn.style.color = "#856404";
    warn.style.background = "#fff3cd";
    warn.textContent = "⚠ Captured messages/URLs may contain user-entered values or internal paths. Review before sharing with support.";

    const body = document.createElement("div");
    body.style.flex = "1";
    body.style.overflow = "auto";
    body.style.padding = "12px 16px";

    const table = document.createElement("table");
    table.style.width = "100%";
    table.style.borderCollapse = "collapse";
    table.style.fontSize = "12px";
    table.innerHTML =
      "<thead>" +
      "<tr>" +
      "<th style='text-align:left;padding:6px 4px;border-bottom:1px solid #ddd;'>Time</th>" +
      "<th style='text-align:left;padding:6px 4px;border-bottom:1px solid #ddd;'>Type</th>" +
      "<th style='text-align:left;padding:6px 4px;border-bottom:1px solid #ddd;'>Message</th>" +
      "<th style='text-align:left;padding:6px 4px;border-bottom:1px solid #ddd;'>URL</th>" +
      "<th style='text-align:left;padding:6px 4px;border-bottom:1px solid #ddd;'>Status</th>" +
      "<th style='text-align:left;padding:6px 4px;border-bottom:1px solid #ddd;'>Method</th>" +
      "</tr>" +
      "</thead>" +
      "<tbody id='errors-table-body'></tbody>" +
      "</table>";
    body.appendChild(table);

    const footer = document.createElement("div");
    footer.style.padding = "10px 16px";
    footer.style.borderTop = "1px solid #ddd";
    footer.style.display = "flex";
    footer.style.gap = "8px";
    footer.style.justifyContent = "flex-end";
    footer.innerHTML =
      "<button id='errors-copy' class='btn btn-secondary btn-sm'>Copy All</button>" +
      "<button id='errors-download' class='btn btn-secondary btn-sm'>Download JSON</button>" +
      "<button id='errors-clear' class='btn btn-secondary btn-sm' style='background:#dc3545;color:#fff;border-color:#dc3545;'>Clear All</button>" +
      "<button id='errors-close' class='btn btn-primary btn-sm'>Close</button>";

    panel.appendChild(header);
    panel.appendChild(warn);
    panel.appendChild(body);
    panel.appendChild(footer);
    wrap.appendChild(panel);
    document.body.appendChild(wrap);
    overlay = wrap;

    document.getElementById("errors-close").onclick = () => { wrap.style.display = "none"; };
    wrap.onclick = (e) => { if (e.target === wrap) wrap.style.display = "none"; };

    document.getElementById("errors-copy").onclick = () => {
      const rows = load();
      const lines = rows.map(r =>
        [r.time, r.type, r.message, r.url, r.status, r.method].map(esc).join("\t"));
      const text = "Time\tType\tMessage\tURL\tStatus\tMethod\n" + lines.join("\n");
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => {
          const btn = document.getElementById("errors-copy");
          const old = btn.textContent;
          btn.textContent = "Copied!";
          setTimeout(() => { btn.textContent = old; }, 1200);
        }).catch(() => {});
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
      }
    };

    document.getElementById("errors-download").onclick = () => {
      const rows = load();
      const blob = new Blob([JSON.stringify(rows, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "mf_errors_" + new Date().toISOString().slice(0, 13).replace(":", "-") + ".json";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    };

    document.getElementById("errors-clear").onclick = () => {
      save([]);
      updateBadge(0);
      renderIfOpen();
    };

    renderIfOpen();
    wrap.style.display = "block";
  }

  function renderIfOpen() {
    const tbody = document.getElementById("errors-table-body");
    const countEl = document.getElementById("errors-count");
    if (!tbody) return;
    const rows = load();
    countEl.textContent = rows.length + " entr" + (rows.length === 1 ? "y" : "ies");
    tbody.innerHTML = rows.slice().reverse().map(r =>
      "<tr>" +
      "<td style='padding:4px 6px;border-bottom:1px solid #eee;'>" + esc(r.time) + "</td>" +
      "<td style='padding:4px 6px;border-bottom:1px solid #eee;'>" + esc(r.type) + "</td>" +
      "<td style='padding:4px 6px;border-bottom:1px solid #eee;max-width:340px;white-space:pre-wrap;word-break:break-word;'>" + esc(r.message) + "</td>" +
      "<td style='padding:4px 6px;border-bottom:1px solid #eee;max-width:240px;white-space:pre-wrap;word-break:break-word;'>" + esc(r.url) + "</td>" +
      "<td style='padding:4px 6px;border-bottom:1px solid #eee;'>" + esc(r.status) + "</td>" +
      "<td style='padding:4px 6px;border-bottom:1px solid #eee;'>" + esc(r.method) + "</td>" +
      "</tr>").join("");
  }

  // ---------- install hooks ----------

  function install() {
    // JS runtime errors
    const origOnError = window.onerror;
    window.onerror = function (msg, url, line, col, err) {
      captureJS(msg, url, line, col);
      if (origOnError) return origOnError.call(this, msg, url, line, col, err);
      return false;
    };

    // Unhandled promise rejections
    window.addEventListener("unhandledrejection", (ev) => {
      captureRejection(ev.reason);
    });

    // Wrap UI.api so failed API calls are captured
    const origApi = window.UI && window.UI.api;
    if (origApi) {
      window.UI.api = async function (path, opts = {}) {
        try {
          return await origApi.call(this, path, opts);
        } catch (e) {
          const method = (opts && opts.method) || "GET";
          captureApi(e, path, method);
          throw e;
        }
      };
    }

    // Wrap fetch so direct network failures are captured
    const origFetch = window.fetch;
    window.fetch = async function (input, init) {
      const url = input && (input.url || String(input));
      const method = (init && init.method) || "GET";
      try {
        return await origFetch.call(this, input, init);
      } catch (e) {
        captureFetch(url, method);
        throw e;
      }
    };

    updateBadge(load().length);
  }

  return { install: install, add: add, load: load, openOverlay: openOverlay, clear: () => { save([]); updateBadge(0); } };
})();
