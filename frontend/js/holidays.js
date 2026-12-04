// Holiday Calendar page logic — calendar grid with week navigation
const esc = s => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
  .replace(/"/g, "&quot;");
const setMsg = (id, text, bad) => {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = text;
  el.style.color = bad ? "var(--color-danger)" : (text ? "var(--color-success)" : "var(--color-text-muted)");
};

// Week navigation state
let holWeekStart = null;        // Monday of the current week (Date, midnight local)
let holSearch = "";
window.__holList = [];
window.__holTooltip = null;

// ---- helpers ----
const fmtDate = d => d.toISOString().slice(0, 10);
const weekdayShort = d => ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"][d.getDay()];
const weekdayFull = d => ["Sunday","Monday","Tuesday","Wednesday","Thursday","Friday","Saturday"][d.getDay()];
const monthShort = d => ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][d.getMonth()];

// Monday of the week containing `d` (midnight local)
const weekMonday = d => {
  const day = new Date(d);
  day.setHours(0, 0, 0, 0);
  const dow = day.getDay(); // 0=Sun
  const offset = dow === 0 ? -6 : 1 - dow; // move to Monday
  day.setDate(day.getDate() + offset);
  return day;
};

const weekRangeLabel = (mon) => {
  const sun = new Date(mon); sun.setDate(mon.getDate() + 6);
  const sameMonth = mon.getMonth() === sun.getMonth();
  if (sameMonth) {
    return `${monthShort(mon)} ${mon.getDate()}–${sun.getDate()}, ${mon.getFullYear()}`;
  }
  return `${monthShort(mon)} ${mon.getDate()} – ${monthShort(sun)} ${sun.getDate()}, ${mon.getFullYear()}`;
};

window.loadHolidays = async function () {
  try {
    if (!window.UI || !window.UI.api) {
      setMsg("hol-msg", "window.UI.api not available", true);
      return;
    }
    const list = await window.UI.api("/holidays");
    window.__holList = list || [];
    holSearch = "";
    const el = document.getElementById("hol-search");
    if (el) el.value = "";
    if (!holWeekStart) holWeekStart = weekMonday(new Date());
    document.getElementById("hol-week-range").textContent = weekRangeLabel(holWeekStart);
    renderCalendar(window.__holList);
    setMsg("hol-msg", (list || []).length + " holiday(s) loaded.");
  } catch (e) {
    setMsg("hol-msg", e.message || "Could not load holidays", true);
    if (window.UI && window.UI.notify) window.UI.notify("Holiday load error: " + (e.message || String(e)), "error", 8000);
  }
};

window.holPrevWeek = function () {
  holWeekStart = new Date(holWeekStart); holWeekStart.setDate(holWeekStart.getDate() - 7);
  document.getElementById("hol-week-range").textContent = weekRangeLabel(holWeekStart);
  renderCalendar(window.__holList);
};

window.holNextWeek = function () {
  holWeekStart = new Date(holWeekStart); holWeekStart.setDate(holWeekStart.getDate() + 7);
  document.getElementById("hol-week-range").textContent = weekRangeLabel(holWeekStart);
  renderCalendar(window.__holList);
};

const auspiciousCls = (a) => a.is_auspicious ? " style='color:var(--color-success); font-weight:600;'" : "";
const auspiciousBadge = (a) => a.is_auspicious ? " <span style='color:var(--color-success);'>✦</span>" : "";

function holidaysByDate(list) {
  const map = {};
  for (const h of list) {
    const key = String(h.date).slice(0, 10);
    if (!map[key]) map[key] = [];
    map[key].push(h);
  }
  return map;
}

function renderCalendar(list) {
  const grid = document.getElementById("hol-cal-grid");
  if (!grid) return;
  const filtered = holSearch
    ? list.filter(h => (h.name || "").toLowerCase().includes(holSearch.toLowerCase()) ||
                       (h.masa || "").toLowerCase().includes(holSearch.toLowerCase()) ||
                       (h.tithi || "").toLowerCase().includes(holSearch.toLowerCase()) ||
                       (h.festival_vrata || "").toLowerCase().includes(holSearch.toLowerCase()))
    : list;
  const byDate = holidaysByDate(filtered);
  const mon = weekMonday(holWeekStart);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const todayKey = fmtDate(today);

  // Header row
  let html = `<div class="cal-header">`;
  for (let i = 0; i < 7; i++) {
    const d = new Date(mon); d.setDate(mon.getDate() + i);
    html += `<div class="cal-day-head">${weekdayShort(d)}<br><span style="font-size:10px; font-weight:400;">${d.getDate()}</span></div>`;
  }
  html += `</div>`;

  // Day cells
  for (let i = 0; i < 7; i++) {
    const d = new Date(mon); d.setDate(mon.getDate() + i);
    const key = fmtDate(d);
    const isToday = key === todayKey;
    const otherMonth = d.getMonth() !== mon.getMonth();
    const dayHols = byDate[key] || [];
    const hol = dayHols[0]; // primary holiday on this day

    let holHtml = "";
    if (dayHols.length) {
      const h = hol;
      const badge = auspiciousBadge(h);
      const hasEdit = true; // editor mode checked server-side
      const hasDel = true;
      holHtml = `
        <div class="cal-holiday-name"><span class="cal-festival-icon">🎉</span>${esc(h.name)}${badge}</div>
        <div class="cal-actions">
          <button class="cal-btn cal-btn-info" title="Edit" onclick="editHoliday(${h.id})">Edit</button>
          <button class="cal-btn cal-btn-danger" title="Delete" onclick="deleteHoliday(${h.id})">Del</button>
        </div>`;
    }

    html += `
      <div class="cal-cell${isToday ? ' today' : ''}${otherMonth ? ' other-month' : ''}${dayHols.length ? ' holiday' : ''}"
           onmouseenter="showTooltip(event, '${esc(key)}', ${JSON.stringify(dayHols).replace(/'/g, "\\'")})"
           onmouseleave="hideTooltip()">
        <div class="cal-date">${d.getDate()}</div>
        <div class="cal-weekday">${weekdayShort(d)}</div>
        ${holHtml}
      </div>`;
  }
  grid.innerHTML = html;
}

window.showTooltip = function (event, key, dayHols) {
  const tt = document.getElementById("hol-tooltip");
  if (!tt) return;
  if (!dayHols || !dayHols.length) { tt.style.display = "none"; return; }
  const h = dayHols[0];
  const rows = [];
  if (h.masa) rows.push(`<div class="tt-row"><span class="tt-label">Masa:</span> ${esc(h.masa)}</div>`);
  if (h.paksha) rows.push(`<div class="tt-row"><span class="tt-label">Paksha:</span> ${esc(h.paksha)}</div>`);
  if (h.tithi) rows.push(`<div class="tt-row"><span class="tt-label">Tithi:</span> ${esc(h.tithi)}</div>`);
  if (h.vaara) rows.push(`<div class="tt-row"><span class="tt-label">Vaara:</span> ${esc(h.vaara)}</div>`);
  if (h.nakshatra) rows.push(`<div class="tt-row"><span class="tt-label">Nakshatra:</span> ${esc(h.nakshatra)}</div>`);
  if (h.yoga) rows.push(`<div class="tt-row"><span class="tt-label">Yoga:</span> ${esc(h.yoga)}</div>`);
  if (h.karana) rows.push(`<div class="tt-row"><span class="tt-label">Karana:</span> ${esc(h.karana)}</div>`);
  if (h.festival_vrata) rows.push(`<div class="tt-row"><span class="tt-label">Festival/Vrata:</span> ${esc(h.festival_vrata)}</div>`);
  if (h.muhurat) rows.push(`<div class="tt-row"><span class="tt-label">Muhurat:</span> ${esc(h.muhurat)}</div>`);
  if (h.region) rows.push(`<div class="tt-row"><span class="tt-label">Region:</span> ${esc(h.region)}</div>`);
  if (h.notes) rows.push(`<div class="tt-row"><span class="tt-label">Notes:</span> ${esc(h.notes)}</div>`);
  tt.innerHTML = `<div class="tt-title">${esc(h.name)}</div>${rows.join("")}`;
  tt.classList.add("show");
  const rect = event.target.getBoundingClientRect();
  tt.style.left = (rect.left + rect.width / 2 - tt.offsetWidth / 2) + "px";
  tt.style.top = (rect.top - tt.offsetHeight - 8) + "px";
};

window.hideTooltip = function () {
  const tt = document.getElementById("hol-tooltip");
  if (tt) { tt.style.display = "none"; tt.classList.remove("show"); }
};

// Ensure tooltip element exists
if (!document.getElementById("hol-tooltip")) {
  const tt = document.createElement("div");
  tt.id = "hol-tooltip";
  tt.className = "cal-tooltip";
  document.body.appendChild(tt);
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
  if (!confirm("Delete this holiday?")) return;
  try {
    await window.UI.api("/holidays/" + id, { method: "DELETE" });
    await loadHolidays();
    setMsg("hol-msg", "Holiday deleted.");
  } catch (e) { setMsg("hol-msg", e.message || "Could not delete holiday", true); }
};

window.exportHolidays = function () {
  const list = window.__holList || [];
  if (!list.length) { setMsg("hol-msg", "No data to export", true); return; }
  const rows = list.map(h => ({
    Date: h.date,
    Day: weekdayShort(new Date(h.date)),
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
      <td>${fmtDate(new Date(h.date))}</td>
      <td>${esc(h.name)}</td>
      <td class="num">${esc(h.masa || "-")}</td>
      <td class="num">${esc(h.paksha || "-")}</td>
      <td class="num">${esc(h.tithi || "-")}</td>
      <td class="num">${esc(h.vaara || "-")}</td>
      <td class="num">${esc(h.nakshatra || "-")}</td>
      <td class="num">${esc(h.yoga || "-")}</td>
      <td class="num">${esc(h.karana || "-")}</td>
      <td>${esc(h.festival_vrata || "-")}</td>
      <td class="num">${esc(h.muhurat || "-")}</td>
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
        <th>Date</th><th>Name</th><th>Masa</th><th>Paksha</th><th>Tithi</th><th>Vaara</th><th>Nakshatra</th><th>Yoga</th><th>Karana</th><th>Festival/Vrata</th><th>Muhurat</th>
      </tr></thead>
      <tbody>${printable}</tbody>
    </table>
    </body></html>
  `);
  printWindow.document.close();
  printWindow.focus();
  printWindow.print();
};

// Search filter
document.getElementById("hol-search").addEventListener("input", (e) => {
  holSearch = e.target.value.toLowerCase();
  renderCalendar(window.__holList);
});

// Auto-load on page init
loadHolidays();