// Holiday Calendar page logic
const esc = s => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
  .replace(/"/g, "&quot;");
const setMsg = (id, text, bad) => {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = text;
  el.style.color = bad ? "var(--color-danger)" : (text ? "var(--color-success)" : "var(--color-text-muted)");
};

// Sort/filter state
let holSortKey = null;
let holSortDir = 1;
let holSearch = "";
let holShowArchived = false;
let holAssignments = {}; // holiday_id -> {id, employee_id, employee_name}
window.__holList = [];

window.loadHolidays = async function () {
  const today = new Date();
  const elYear = document.getElementById("hol-year");
  const elDate = document.getElementById("hol-date");
  // Set defaults only if the user hasn't chosen a value (preserve year/month selection)
  if (elYear && !elYear.value) elYear.value = today.getFullYear();
  if (elDate && !elDate.value) elDate.value = today.toISOString().slice(0, 10);

  try {
    if (!window.UI || !window.UI.api) {
      setMsg("hol-msg", "window.UI.api not available", true);
      return;
    }
    const year = document.getElementById("hol-year").value || null;
    const month = document.getElementById("hol-month").value || null;
    const qs = [];
    if (year) qs.push("year=" + encodeURIComponent(year));
    if (month) qs.push("month=" + encodeURIComponent(month));
    const list = await window.UI.api("/holidays" + (qs.length ? "?" + qs.join("&") : "") + (holShowArchived ? (qs.length ? "&" : "?") + "include_archived=true" : ""));
    window.__holList = list || [];
    holSortKey = null;
    holSortDir = 1;
    holSearch = "";
    document.getElementById("hol-search").value = "";
    // Fetch employee-holiday assignments for the Assigned To column
    try {
      const eh = await window.UI.api("/employee-holidays") || [];
      holAssignments = {};
      for (const e of eh) {
        if (e.holiday_id) holAssignments[e.holiday_id] = e;
      }
    } catch (e) {
      holAssignments = {};
      console.error("Load employee-holidays", e);
    }
    renderHolidays(list || []);
    setMsg("hol-msg", (list || []).length + " holiday(s) loaded.");
  } catch (e) {
    setMsg("hol-msg", e.message || "Could not load holidays", true);
    if (window.UI && window.UI.notify) window.UI.notify("Holiday load error: " + (e.message || String(e)), "error", 8000);
  }
};

const auspiciousCls = (a) => a.is_auspicious ? " style='color:var(--color-success); font-weight:600;'" : "";
const auspiciousBadge = (a) => a.is_auspicious ? " <span style='color:var(--color-success);'>✦</span>" : "";

function renderHolidays(list) {
  const rows = document.getElementById("hol-rows");
  const showArchived = holShowArchived;
  const filteredList = (list || []).filter(h => showArchived || !h.is_archived);
  if (!filteredList.length) {
    rows.innerHTML = `<tr><td colspan="13" style="color:var(--color-text-muted);">No holidays.</td></tr>`;
    return;
  }
  const filtered = holSearch
    ? filteredList.filter(h => (h.name || "").toLowerCase().includes(holSearch.toLowerCase()) ||
                       (h.masa || "").toLowerCase().includes(holSearch.toLowerCase()) ||
                       (h.tithi || "").toLowerCase().includes(holSearch.toLowerCase()) ||
                       (h.festival_vrata || "").toLowerCase().includes(holSearch.toLowerCase()))
    : list;
  const edOff = window.App && window.App.isEditorModeOn && !window.App.isEditorModeOn();
  const disabled = edOff ? " disabled" : "";
  const editTip = edOff ? "Switch Editor Mode on to edit this holiday" : "Edit holiday";
  const delTip = edOff ? "Switch Editor Mode on to archive this holiday" : "Archive holiday";
  const restTip = edOff ? "Switch Editor Mode on to restore this holiday" : "Restore holiday";
  if (holSortKey) {
    filtered.sort((a, b) => {
      let va, vb;
      if (holSortKey === "day") {
        va = new Date(a.date || 0).toLocaleDateString("en-IN", { weekday: "short" }).toLowerCase();
        vb = new Date(b.date || 0).toLocaleDateString("en-IN", { weekday: "short" }).toLowerCase();
      } else {
        va = (a[holSortKey] || "").toString().toLowerCase();
        vb = (b[holSortKey] || "").toString().toLowerCase();
      }
      return va < vb ? -1 * holSortDir : va > vb ? 1 * holSortDir : 0;
    });
  }
  const weekday = d => new Date(d).toLocaleDateString("en-IN", { weekday: "short" });
  rows.innerHTML = filtered.map(h => {
    const archivedCls = h.is_archived ? "row-archived" : "";
    return `<tr${auspiciousCls(h)} class="${archivedCls}">
      <td>${window.UI.fmtDay(h.date)}</td>
      <td>${weekday(h.date)}</td>
      <td>${window.UI.archivedText(h.name || "", h.is_archived)}${auspiciousBadge(h)}</td>
      <td class="num">${esc(h.masa || "-")}</td>
      <td class="num">${esc(h.paksha || "-")}</td>
      <td class="num">${esc(h.tithi || "-")}</td>
      <td class="num">${esc(h.nakshatra || "-")}</td>
      <td class="num">${esc(h.yoga || "-")}</td>
      <td class="num">${esc(h.karana || "-")}</td>
      <td>${esc(h.festival_vrata || "-")}</td>
      <td class="num">${esc(h.muhurat || "-")}</td>
      <td class="num">${esc((holAssignments[h.id] && holAssignments[h.id].employee_name) || "-")}</td>
      <td>
        <button class="btn btn-sm btn-info" onclick="editHoliday(${h.id})"${disabled} title="${editTip}">Edit</button>
        ${h.is_archived ? `<button class="btn btn-sm btn-restore" onclick="restoreHoliday(${h.id})"${disabled} title="${restTip}">Restore</button>` : `<button class="btn btn-sm btn-danger" onclick="deleteHoliday(${h.id})"${disabled} title="${delTip}">Archive</button>`}
        ${holAssignments[h.id] ? `<button class="btn btn-sm btn-danger" onclick="unassignHolidayFromEmployee(${holAssignments[h.id].id})" title="Unassign">Unassign</button>` : ""}
      </td>
    </tr>`;
  }).join("");
}

window.openHolForm = function () {
  const today = new Date();
  document.getElementById("hol-id").value = "";
  document.getElementById("hol-form").reset();
  document.getElementById("hol-date").value = today.toISOString().slice(0, 10);
  document.getElementById("hol-recurrence").value = "yearly";
  document.getElementById("hol-is-auspicious").value = "false";
  document.getElementById("hol-modal-title").textContent = "Add Holiday";
  document.getElementById("hol-save-btn").textContent = "Save";
  document.getElementById("hol-form-msg").textContent = "";
  document.getElementById("hol-modal").style.display = "block";
  document.getElementById("hol-name").focus();
};

window.closeHolForm = function () {
  document.getElementById("hol-modal").style.display = "none";
  document.getElementById("hol-form-msg").textContent = "";
};

window.editHoliday = async function (id) {
  if (window.App && window.App.isEditorModeOn && !window.App.isEditorModeOn()) {
    window.UI.infoDialog("Editor Mode is off",
      "Switch Editor Mode on (header, next to Refresh) before editing this holiday.");
    return;
  }
  try {
    const list = await window.UI.api("/holidays");
    const h = (list || []).find(x => x.id === id);
    if (!h) { setMsg("hol-msg", "Holiday not found", true); return; }
    document.getElementById("hol-id").value = h.id;
    document.getElementById("hol-date").value = String(h.date).slice(0, 10);
    document.getElementById("hol-name").value = h.name || "";
    document.getElementById("hol-masa").value = h.masa || "";
    document.getElementById("hol-paksha").value = h.paksha || "";
    document.getElementById("hol-tithi").value = h.tithi || "";
    document.getElementById("hol-nakshatra").value = h.nakshatra || "";
    document.getElementById("hol-yoga").value = h.yoga || "";
    document.getElementById("hol-karana").value = h.karana || "";
    document.getElementById("hol-festival-vrata").value = h.festival_vrata || "";
    document.getElementById("hol-muhurat").value = h.muhurat || "";
    document.getElementById("hol-is-auspicious").value = String(h.is_auspicious);
    document.getElementById("hol-recurrence").value = h.recurrence || "yearly";
    document.getElementById("hol-region").value = h.region || "";
    document.getElementById("hol-notes").value = h.notes || "";
    document.getElementById("hol-modal-title").textContent = "Edit Holiday";
    document.getElementById("hol-save-btn").textContent = "Update";
    document.getElementById("hol-form-msg").textContent = "";
    document.getElementById("hol-modal").style.display = "block";
    document.getElementById("hol-name").focus();
  } catch (e) { setMsg("hol-msg", e.message || "Could not load holiday", true); }
};

window.saveHoliday = async function (event) {
  event.preventDefault();
  const id = document.getElementById("hol-id").value;
  const payload = {
    date: document.getElementById("hol-date").value,
    name: document.getElementById("hol-name").value,
    masa: document.getElementById("hol-masa").value || null,
    paksha: document.getElementById("hol-paksha").value || null,
    tithi: document.getElementById("hol-tithi").value || null,
    vaara: document.getElementById("hol-vaara").value || null,
    nakshatra: document.getElementById("hol-nakshatra").value || null,
    yoga: document.getElementById("hol-yoga").value || null,
    karana: document.getElementById("hol-karana").value || null,
    festival_vrata: document.getElementById("hol-festival-vrata").value || null,
    muhurat: document.getElementById("hol-muhurat").value || null,
    is_auspicious: document.getElementById("hol-is-auspicious").value === "true",
    recurrence: document.getElementById("hol-recurrence").value || "yearly",
    region: document.getElementById("hol-region").value || null,
    notes: document.getElementById("hol-notes").value || null,
  };
  if (!payload.date || !payload.name) { setMsg("hol-form-msg", "Date and name are required.", true); return; }
  try {
    const data = await window.UI.api("/holidays" + (id ? "/" + id : ""), {
      method: id ? "PUT" : "POST",
      body: payload,
    });
    closeHolForm();
    await loadHolidays();
    setMsg("hol-msg", id ? "Holiday updated." : "Holiday added.");
  } catch (e) { setMsg("hol-form-msg", e.message || "Could not save holiday", true); }
};

window.deleteHoliday = async function (id) {
  if (window.App && window.App.isEditorModeOn && !window.App.isEditorModeOn()) {
    window.UI.infoDialog("Editor Mode is off",
      "Switch Editor Mode on (header, next to Refresh) before archiving this holiday.");
    return;
  }
  if (!confirm("Archive this holiday?")) return;
  try {
    await window.UI.api("/holidays/" + id, { method: "DELETE" });
    await loadHolidays();
    setMsg("hol-msg", "Holiday archived.");
  } catch (e) { setMsg("hol-msg", e.message || "Could not archive holiday", true); }
};

window.restoreHoliday = async function (id) {
  if (window.App && window.App.isEditorModeOn && !window.App.isEditorModeOn()) {
    window.UI.infoDialog("Editor Mode is off",
      "Switch Editor Mode on (header, next to Refresh) before restoring this holiday.");
    return;
  }
  if (!confirm("Restore this holiday?")) return;
  try {
    await window.UI.api("/holidays/" + id + "/restore", { method: "POST" });
    await loadHolidays();
    setMsg("hol-msg", "Holiday restored.");
  } catch (e) { setMsg("hol-msg", e.message || "Could not restore holiday", true); }
};

window.toggleHolArchived = function () {
  holShowArchived = document.getElementById("hol-show-archived").checked;
  loadHolidays();
};

window.unassignHolidayFromEmployee = async function (ehId) {
  if (!confirm("Unassign this holiday from the employee?")) return;
  try {
    await window.UI.api("/employee-holidays/" + ehId, { method: "DELETE" });
    await loadHolidays();
    setMsg("hol-msg", "Holiday unassigned from employee.");
  } catch (e) { setMsg("hol-msg", e.message || "Could not unassign holiday", true); }
};

window.exportHolidays = function () {
  const list = window.__holList || [];
  if (!list.length) { setMsg("hol-msg", "No data to export", true); return; }
  const rows = list.map(h => ({
    Date: h.date,
    Day: new Date(h.date).toLocaleDateString("en-IN", { weekday: "short" }),
    Name: h.name,
    Masa: h.masa,
    Paksha: h.paksha,
    Tithi: h.tithi,
    Vaara: h.vaara,
    Nakshatra: h.nakshatra,
    Yoga: h.yoga,
    Karana: h.karana,
    FestivalVrata: h.festival_vrata,
    Muhurat: h.muhurat,
    AssignedTo: (holAssignments[h.id] && holAssignments[h.id].employee_name) || "",
    Region: h.region,
    Notes: h.notes,
  }));
  const csv = [
    Object.keys(rows[0]).join(","),
    ...rows.map(r => Object.values(r).map(v => `"${String(v || "").replace(/"/g, '""')}"`).join(","))
  ].join("\n");
  const blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8;" });
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `holidays_${new Date().toISOString().slice(0,10)}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(url);
  setMsg("hol-msg", "Holiday list exported to CSV.");
};

window.printHolidays = function () {
  const list = window.__holList || [];
  if (!list.length) { setMsg("hol-msg", "No data to print", true); return; }
  const printable = list.map(h => `
    <tr>
      <td>${window.UI.fmtDay(h.date)}</td>
      <td>${esc(h.name)}</td>
      <td class="num">${esc(h.masa || "-")}</td>
      <td class="num">${esc(h.paksha || "-")}</td>
      <td class="num">${esc(h.tithi || "-")}</td>
      <td class="num">${esc(h.nakshatra || "-")}</td>
      <td class="num">${esc(h.yoga || "-")}</td>
      <td class="num">${esc(h.karana || "-")}</td>
      <td>${esc(h.festival_vrata || "-")}</td>
      <td class="num">${esc(h.muhurat || "-")}</td>
      <td class="num">${esc((holAssignments[h.id] && holAssignments[h.id].employee_name) || "-")}</td>
    </tr>
  `).join("");
  const printWindow = window.open("", "_blank");
  printWindow.document.write(`
    <html><head><title>Holiday Calendar</title>
    <style>
      body { font-family: Arial, sans-serif; font-size: 12px; padding: 20px; }
      table { border-collapse: collapse; width: 100%; }
      th, td { border: 1px solid #ccc; padding: 6px 8px; text-align: center; }
      th { background: #0e7c74; color: white; }
      h2 { text-align: center; }
    </style>
    </head><body>
    <h2>Holiday Calendar</h2>
    <table>
      <thead><tr>
        <th>Date</th><th>Day</th><th>Name</th><th>Masa</th><th>Paksha</th><th>Tithi</th><th>Vaara</th><th>Nakshatra</th><th>Yoga</th><th>Karana</th><th>Festival/Vrata</th><th>Muhurat</th><th>Assigned To</th>
      </tr></thead>
      <tbody>${printable}</tbody>
    </table>
    </body></html>
  `);
  printWindow.document.close();
  printWindow.focus();
  printWindow.print();
};

// Sort header click handlers (event delegation for SPA router reliability)
document.getElementById("hol-table")?.addEventListener("click", (e) => {
  const th = e.target.closest("th[data-sort]");
  if (!th) return;
  const key = th.getAttribute("data-sort");
  if (holSortKey === key) {
    holSortDir = -holSortDir;
  } else {
    holSortKey = key;
    holSortDir = 1;
  }
  renderHolidays(window.__holList || []);
});

// Search filter
document.getElementById("hol-search").addEventListener("input", (e) => {
  holSearch = e.target.value.toLowerCase();
  renderHolidays(window.__holList || []);
});

// Auto-load on page init
loadHolidays();
