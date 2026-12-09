
(function(){
  let customers = [];
  let allChallans = [];
  let allProducts = [];
  // Edit mode: the draft being edited (null when creating), plus the line ids
  // it had when the form opened so removed lines can be deleted on save.
  let editingDraftId = null;
  let editingOriginalIds = [];

  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  // Display-only weight: at most 3 decimals ("0.00700" -> "0.007"), so a
  // sub-10g size like "7g" is never rounded into the wrong weight. The
  // data-weight attributes keep full precision for the maths.
  function fmtW2(n) {
    const v = parseFloat(n);
    if (isNaN(v)) return "—";
    return String(Math.round(v * 1000) / 1000);
  }

  /* Format a number to a fixed number of decimals.

     The API returns these as decimal STRINGS ("15.000", "2475.00"), so
     dropping them straight into a cell with esc() showed a packet count as
     "15.000". Packets are whole units and the challan form uses step="1", so
     quantity gets 0 decimals - which is also what both print views already
     did, so the screen and the printed document now agree. */
  function fmtNum(v, dp) {
    const n = parseFloat(v);
    if (isNaN(n)) return "0";
    return n.toFixed(dp == null ? 2 : dp);
  }

  async function loadCustomers() {
    try {
      const data = await window.UI.api("/customers");
      customers = data || [];
      const sel = document.getElementById("ch-customer");
      if (sel) {
        sel.innerHTML = '<option value="">Select customer…</option>' + window.UI.sortByName(customers).map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
        if (window.UI.quickSelect) window.UI.quickSelect(sel, "Type customer name…");
      }
    } catch (e) { console.error("Load customers", e); }
  }

  async function loadProducts() {
    try {
      allProducts = await window.UI.api("/products") || [];
      // Rows built before /products resolved (fast + New click) would keep
      // only "+ Add new product…": refill any open rows, keeping picks.
      try { if (typeof refreshAllChallanProdDropdowns === "function") refreshAllChallanProdDropdowns(); } catch (e) {}
    } catch (e) { console.error("Load products", e); }
  }

  // Print-footer picker: company default first, then every active footer.
  // The choice freezes into the challan at creation; editing footers later
  // never rewrites it.
  async function loadFooters() {
    const sel = document.getElementById("ch-footer");
    if (!sel) return;
    let def = null;
    let list = [];
    try {
      const d = await window.UI.api("/print-footers") || {};
      list = (d.footers || []).filter(f => f.is_active !== false);
      const defaultFooter = list.find(f => f.is_default);
      def = defaultFooter ? defaultFooter.id : null;
    } catch (e) { console.error("Load footers", e); }
    sel.innerHTML = '<option value="' + (def || '') + '">Company default</option>' +
      window.UI.sortByName(list).map(f => `<option value="${f.id}"${def && f.id === def ? " selected" : ""}>${esc(f.name)}${def && f.id === def ? " (default)" : ""}</option>`).join("");
  }

  // Challan Entry profiles see the list and the create form only: payment
  // figures never reach them (the server strips paid/outstanding from the
  // payload too), and no View/Payment/Delete/Archive action is offered.
  function isChallanEntry() {
    try {
      const me = window.Auth ? window.Auth.getUser() : null;
      return String((me && me.role) || "") === "challan_entry";
    } catch (e) { return false; }
  }

  function renderChallanTable(list) {
    // Status badge mapping
    function statusBadge(status) {
      const s = String(status || "").toLowerCase();
      if (s === "draft") return '<span class="badge badge-draft">Draft</span>';
      if (s === "confirmed") return '<span class="badge badge-confirmed">Confirmed</span>';
      if (s === "dispatched") return '<span class="badge badge-dispatched">Dispatched</span>';
      if (s === "delivered") return '<span class="badge badge-delivered">Delivered</span>';
      if (s === "cancelled") return '<span class="badge badge-cancelled">Cancelled</span>';
      if (s === "partially_paid") return '<span class="badge badge-partially_paid">Partially Paid</span>';
      if (s === "paid") return '<span class="badge badge-paid">Paid</span>';
      if (s === "closed") return '<span class="badge badge-closed">Closed</span>';
      return '<span class="badge badge-draft">' + s + '</span>';
    }
    const limited = isChallanEntry();
    const rows = (list || []).map(c => ({
      _archived: !!c.is_archived,
      number: window.UI.archivedText(c.challan_number, c.is_archived),
      date: window.UI.dateWithTime(c.challan_date, c.created_at),
      dateKey: window.UI.tsKey(c.challan_date, c.created_at),
      customer: c.customer_name || c.customer_id,
      status: statusBadge(c.status),
      delivery: c.delivered_at ? "Delivered" : (c.dispatched_at ? "Dispatched" : "—"),
      amount: window.UI.money(c.total_price),
      paid: limited ? "—" : window.UI.money(c.paid_amount),
      outstanding: limited ? "—" : window.UI.money(c.outstanding_amount),
      actions: limited ? "—" :
        // One shared flex row (see .row-actions in style.css): the buttons
        // stay aligned on a single line and the table scrolls sideways.
        (`<span class="row-actions">` +
          `<button class="btn btn-sm btn-info" onclick="viewChallan(${c.id})">View</button>` +
          (!c.is_archived ? ((() => {
            // A blocked Payment button explains itself via data-block-reason
            // (read by the global explainer) instead of opening a form that
            // can only fail. Drafts are not receivables yet; paid challans
            // have nothing left to collect.
            const st = String(c.status || "").toLowerCase();
            const out = parseFloat(c.outstanding_amount) || 0;
            const reason = st === "draft"
              ? "This challan is still a draft. Confirm it first — a draft is not yet a receivable, so no payment can be recorded against it."
              : (out <= 0
                ? "This challan is fully paid. There is nothing left to collect."
                : "");
            return `<button class="btn btn-sm btn-success" data-approve title="Record money received against this challan"${reason ? ` data-block-reason="${reason}"` : ""} onclick="openPaymentForm(${c.id})">₹ Payment Received</button>`;
          })()) : "") +
          (!c.is_archived && String(c.status || "").toLowerCase() === "draft"
            ? `<button class="btn btn-sm btn-warn" data-approve title="Edit customer, date, notes and line items" onclick="editChallan(${c.id})">Edit</button>` +
              `<button class="btn btn-sm btn-danger" data-approve title="Permanently delete this unpaid draft. Cannot be undone." onclick="deleteChallanForever(${c.id}, '${String(c.challan_number || "").replace(/'/g, "\\'")}', '${c.total_price}')">Delete</button>`
            : "") +
          (c.is_archived
            ? `<button class="btn btn-sm btn-restore" onclick="restoreChallan(${c.id})">Restore</button>`
            : `<button class="btn btn-sm btn-danger" onclick="deleteChallan(${c.id})">Archive</button>`) +
          `</span>`)
    }));
    const container = document.getElementById("challan-table");
    if (container && window.UI && window.UI.renderTable) {
      if (!rows.length) {
        container.innerHTML = "<p style='font-size:13px;color:var(--color-text-muted);'>No challans found.</p>";
      } else {
        const cols = [
          { key: "number", label: "Number" },
          { key: "date", label: "Date" },
          { key: "customer", label: "Customer" },
          { key: "status", label: "Status" },
          { key: "delivery", label: "Delivery" },
          { key: "amount", label: "Amount (₹)" },
        ];
        if (!limited) {
          cols.push(
            { key: "paid", label: "Paid (₹)" },
            { key: "outstanding", label: "Balance Due (₹)" },
            { key: "actions", label: "Actions" },
          );
        }
        window.UI.renderTable(container, rows, cols, { rowClass: (r) => (r._archived ? "row-archived" : ""), pageSize: 15, sortValue: { number: (r) => window.UI.docNumKey(r.number), date: (r) => r.dateKey } });
      }
    } else if (container) {
      container.innerHTML = "<p style='font-size:13px;color:#5b6b84;'>No challans found.</p>";
    }
    const count = document.getElementById("challan-count");
    if (count) count.textContent = "Showing " + rows.length + " of " + allChallans.length + " challans" +
      (limited ? " · this login only" : "");
  }

  // "Current FY only" is driven purely by the user clicking it. Hand-editing
  // the From/To dates deliberately does NOT switch it off any more: choosing a
  // custom range is as manual as ticking the box, and the checkbox resetting
  // itself was the complaint. The dates are what actually filter.
  const CH_FILTER_KEY = "challans-filters";

  function saveChallanFilters() {
    window.UI.saveFilterState(CH_FILTER_KEY, {
      fyOnly: document.getElementById("challan-fy-only").checked,
      from: document.getElementById("challan-from").value,
      to: document.getElementById("challan-to").value,
      status: document.getElementById("challan-status").value,
      unpaidOnly: document.getElementById("challan-unpaid-only") &&
        document.getElementById("challan-unpaid-only").checked,
    });
  }

  function restoreChallanFilters() {
    const s = window.UI.loadFilterState(CH_FILTER_KEY);
    if (!s) return;
    const box = document.getElementById("challan-fy-only");
    if (box && typeof s.fyOnly === "boolean") box.checked = s.fyOnly;
    if (typeof s.from === "string") document.getElementById("challan-from").value = s.from;
    if (typeof s.to === "string") document.getElementById("challan-to").value = s.to;
    if (typeof s.status === "string") document.getElementById("challan-status").value = s.status;
    const unpaid = document.getElementById("challan-unpaid-only");
    if (unpaid && typeof s.unpaidOnly === "boolean") unpaid.checked = s.unpaidOnly;
    if (box && box.checked) window.UI.dropInvertedRange("challan-from", "challan-to");
  }

  window.challanStatusChanged = function () {
    saveChallanFilters();
    window.filterChallans();
  };

  // The unpaid-only checkbox lives in global-scope inline handlers; a direct
  // onchange="saveChallanFilters()" would throw ReferenceError (that function
  // is private to this IIFE) and the filter would silently never run.
  window.challanUnpaidChanged = function () {
    saveChallanFilters();
    window.filterChallans();
  };

  window.toggleChallanFy = function () {
    const box = document.getElementById("challan-fy-only");
    if (box.checked) window.UI.applyFyStart("challan-from", "challan-to");
    else document.getElementById("challan-from").value = "";
    saveChallanFilters();
    window.filterChallans();
  };

  window.challanDateChanged = function () {
    saveChallanFilters();
    window.filterChallans();
  };

  function sortChallans(list) {
    const mode = (document.getElementById("challan-sort") || {}).value || "date-desc";
    const num = c => window.UI.docNumKey(c.challan_number);
    const dated = c => c.challan_date ? new Date(c.challan_date).getTime() : 0;
    const sorted = (list || []).slice();
    // Same-day challans share one midnight timestamp, so the date alone ties:
    // the newest row (highest id) wins the tie, matching the API order.
    if (mode === "number-asc") sorted.sort((a, b) => num(a) - num(b) || String(a.challan_number || "").localeCompare(String(b.challan_number || "")));
    else if (mode === "number-desc") sorted.sort((a, b) => num(b) - num(a) || String(b.challan_number || "").localeCompare(String(a.challan_number || "")));
    else if (mode === "date-asc") sorted.sort((a, b) => dated(a) - dated(b) || (a.id || 0) - (b.id || 0));
    else sorted.sort((a, b) => dated(b) - dated(a) || (b.id || 0) - (a.id || 0));
    return sorted;
  }

  // On-hand packets per product + packet size, read once when the challan
  // form opens from the same balance endpoint the confirm stock guard
  // reads. Display-only: the confirm step still owns oversell refusals,
  // so a slightly stale figure here can never oversell by itself.
  let stockPackets = {};

  async function loadStockPackets() {
    try {
      const data = await window.UI.api("/finished-stock/balance") || {};
      const next = {};
      (data.rows || []).forEach(r => {
        next[String(r.product_id) + ":" + String(r.size_id)] = r.balance_packets;
      });
      stockPackets = next;
      document.querySelectorAll(".ch-item-row").forEach(refreshBalanceHint);
    } catch (e) { console.error("Load stock packets", e); }
  }

  function refreshBalanceHint(row) {
    const el = row && row.querySelector(".ch-balance");
    if (!el) return;
    const prodId = row.querySelector(".ch-prod").value;
    const packId = row.querySelector(".ch-pack").value;
    if (!prodId || !packId) { el.textContent = ""; return; }
    const key = String(prodId) + ":" + String(packId);
    if (!(key in stockPackets)) { el.textContent = "Balance: —"; return; }
    const pkts = Math.round((parseFloat(stockPackets[key]) || 0) * 100) / 100;
    el.textContent = "Balance: " + pkts + " pkts";
    el.style.color = pkts <= 0 ? "var(--color-danger)" : "var(--color-text-muted)";
  }

  // Deep-link from the dashboard overdue spotlight (?overdue=1): show only
  // open dues older than 30 days, with a clear action to drop the filter.
  let overdueOnly = window.location.hash.includes("overdue=1");

  function isOverdue(c) {
    if (!((parseFloat(c.outstanding_amount) || 0) > 0)) return false;
    if (!c.challan_date) return false;
    const ageDays = (Date.now() - new Date(c.challan_date).getTime()) / 86400000;
    return ageDays > 30;
  }

  window.clearOverdueFilter = function () {
    overdueOnly = false;
    try {
      history.replaceState(null, "", window.location.pathname + "#/challans");
    } catch (e) { /* hash stays; the flag is what filters */ }
    window.filterChallans();
  };

  // Shared exit from the detail card (header button and the one at the foot
  // of the actions). A Receive Payment form left open follows the card out:
  // the list view has nothing to fill it against.
  window.backToList = function () {
    document.getElementById("challan-detail-card").style.display = "none";
    const pay = document.getElementById("challan-pay-card");
    if (pay) pay.style.display = "none";
  };

  // One clean sweep of the Challan List filter card: every text, dropdown,
  // date and checkbox goes back to its entry state and the full list
  // returns. The saved filter state is overwritten with the blank set so a
  // reload doesn't resurrect it, and the overdue spotlight from
  // #/challans?overdue=1 is cleared the same way its own "Show all" link
  // does, so the flag cannot resettle.
  window.resetChallanFilters = function () {
    const val = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
    val("challan-search", "");
    val("challan-sort", "date-desc");
    val("challan-status", "");
    val("challan-from", "");
    val("challan-to", "");
    const fy = document.getElementById("challan-fy-only");
    if (fy) fy.checked = false;
    const unpaid = document.getElementById("challan-unpaid-only");
    if (unpaid) unpaid.checked = false;
    saveChallanFilters();
    overdueOnly = false;
    try {
      history.replaceState(null, "", window.location.pathname + "#/challans");
    } catch (e) {}
    window.filterChallans();
  };

  window.filterChallans = function () {
    // Re-arm from the URL on every run: navigating here with ?overdue=1
    // (dashboard spotlight) filters even without a page reload. Clearing
    // replaces the hash first, so an uncleared flag can never stick.
    if (window.location.hash.includes("overdue=1")) overdueOnly = true;
    const q = (document.getElementById("challan-search").value || "").trim().toLowerCase();
    const from = document.getElementById("challan-from").value;
    const to = document.getElementById("challan-to").value;
    let list = allChallans.filter(c => window.UI.inDateRange(c.challan_date, from, to));
    const statusF = document.getElementById("challan-status").value;
    if (statusF) list = list.filter(c => String(c.status || "").toLowerCase() === statusF);
    const unpaidBox = document.getElementById("challan-unpaid-only");
    if (unpaidBox && unpaidBox.checked) {
      list = list.filter(c => (parseFloat(c.outstanding_amount) || 0) > 0);
    }
    if (overdueOnly) list = list.filter(isOverdue);
    if (q) {
      list = list.filter(c => [c.challan_number, c.customer_name, c.status, c.customer_id, c.total_price,
          c.challan_date ? window.UI.fmtDay(c.challan_date) : ""]
        .map(v => String(v == null ? "" : v).toLowerCase()).some(v => v.includes(q)));
    }
    renderChallanTable(sortChallans(list));
    const count = document.getElementById("challan-count");
    // Total still owed across the filtered list. Challan Entry profiles get
    // paid/outstanding stripped server-side, so the sum is meaningless for
    // them and stays hidden.
    const dueTotal = isChallanEntry() ? null :
      list.reduce((s, c) => s + (parseFloat(c.outstanding_amount) || 0), 0);
    const dueTxt = dueTotal == null ? "" :
      " · Balance due: ₹ " + Number(dueTotal.toFixed(2)).toLocaleString("en-IN");
    if (count && overdueOnly) {
      count.innerHTML = esc(`Showing ${list.length} overdue challan(s) — dues older than 30 days.${dueTxt} `) +
        `<a href="javascript:void(0)" onclick="clearOverdueFilter()" style="font-size:12px;">Show all →</a>`;
    } else if (count) {
      count.textContent = "Showing " + list.length + " of " + allChallans.length + " challans" +
        (isChallanEntry() ? " · this login only" : "") + dueTxt;
    }
  };

  async function loadChallans() {
    try {
      const showArchived = document.getElementById("ch-show-archived").checked;
      const data = await window.UI.api("/challans" + (showArchived ? "?include_archived=true" : ""));
      allChallans = data || [];
      const q = document.getElementById("challan-search");
      window.filterChallans();
      return allChallans;
    } catch (e) {
      console.error("Load challans", e);
      document.getElementById("challan-msg").textContent = "Failed to load challans.";
    }
  }

  window.openNewChallanForm = async function () {
    editingDraftId = null;
    editingOriginalIds = [];
    // Always refresh: a customer or product added on another page during this
    // session would otherwise never appear in a new challan. The product
    // refresh keeps row picks; the customer select is reset just below.
    try { await loadCustomers(); } catch (e) {}
    try { await loadProducts(); } catch (e) {}
    document.getElementById("challan-form-title").textContent = "Create Challan";
    document.getElementById("challan-submit-btn").textContent = "Create Challan";
    document.getElementById("new-challan-form").reset();
    document.getElementById("ch-date").valueAsDate = new Date();
    document.getElementById("ch-items").innerHTML = "";
    document.getElementById("ch-footer").disabled = false;
    loadFooters();
    loadStockPackets();
    addChallanRow();
    updateChallanTotal();
    document.getElementById("challan-msg").textContent = "";
    document.getElementById("challan-form-wrap").style.display = "block";
    document.getElementById("ch-customer").focus();
  };

  window.cancelChallanForm = function () {
    editingDraftId = null;
    editingOriginalIds = [];
    document.getElementById("challan-form-title").textContent = "Create Challan";
    document.getElementById("challan-submit-btn").textContent = "Create Challan";
    document.getElementById("new-challan-form").reset();
    document.getElementById("ch-footer").disabled = false;
    document.getElementById("challan-form-wrap").style.display = "none";
  };

  // Keep old name working
  window.toggleForm = function () {
    const wrap = document.getElementById("challan-form-wrap");
    if (wrap.style.display === "none") { window.openNewChallanForm(); }
    else { window.cancelChallanForm(); }
  };

  // Rebuild every item row's product dropdown from the latest list (every
  // existing product is always listed), keeping each row's selection.
  function refreshAllChallanProdDropdowns() {
    const opts = '<option value="">Select…</option>' +
      window.UI.sortByName(allProducts).map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
    document.querySelectorAll(".ch-prod").forEach(s => {
      const cur = s.value ? s.value : "";
      s.innerHTML = opts;
      if (cur) s.value = cur;
    });
  }

  function fillChallanPackOptions(div, prodSel, packSel) {
    const prod = allProducts.find(p => String(p.id) === String(prodSel.value));
    // Removed pack sizes stay out of the picker (server refuses them too),
    // and the ladder reads smallest-to-largest: challans mostly pick a
    // light pouch off a growing list.
    const sizes = ((prod && prod.packaging_sizes) || []).filter(s => s.is_active !== false)
      .slice().sort((a, b) =>
        (parseFloat(a.weight_in_kg) || 0) - (parseFloat(b.weight_in_kg) || 0) ||
        String(a.size_name || "").localeCompare(String(b.size_name || ""), undefined, { sensitivity: "base" }));
    // Keep the row's choice: rebuilding the options (e.g. when a draft is
    // restored or the products list is refetched) must not silently reset a
    // selected 250g back to the first size in the list. And never pre-select:
    // the placeholder forces an explicit pick, so Loose can never slip in as
    // an unnoticed default.
    const cur = packSel.value || "";
    packSel.innerHTML = '<option value="">Select size…</option>' + (sizes.length
      ? sizes.map(s => `<option value="${s.id}" data-weight="${s.weight_in_kg}" data-rate="${s.rate_per_kg}">${esc(s.size_name)} (${esc(fmtW2(s.weight_in_kg))} kg)</option>`).join("")
      : '<option value="">No sizes</option>');
    if (cur && [...packSel.options].some(o => o.value === cur)) packSel.value = cur;
    applyPackDefaults(div);
    // Auto-fill HSN code from product master when product changes, but never
    // overwrite a value the user already typed.
    if (prod) {
      const hsnIn = div.querySelector(".ch-hsn");
      if (hsnIn && !hsnIn.value && prod.hsn_code) hsnIn.value = prod.hsn_code;
    }
  }

  window.addChallanRow = function (inheritProduct) {
    const wrap = document.getElementById("ch-items");
    const div = document.createElement("div");
    div.className = "form-row ch-item-row";
    div.style.cssText = "align-items:flex-end; margin-bottom:8px; flex-wrap:wrap;";
    const prodOpts = window.UI.sortByName(allProducts).map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
    div.innerHTML =
      `<div class="form-group" style="flex:1.8; min-width:220px;"><label>Product</label><select class="ch-prod" required><option value="">Select…</option>${prodOpts}</select></div>` +
      `<div class="form-group"><label>Packet Size</label><select class="ch-pack" required><option value="">Select product first</option></select></div>` +
      `<div class="form-group"><label>Qty (packets)</label><input class="ch-qty" type="number" step="1" value="1" min="1" /><div class="ch-balance" style="font-size:11px; color:var(--color-text-muted); margin-top:2px; min-height:15px;"></div></div>` +
      `<div class="form-group"><label>Weight (kg, auto)</label><input class="ch-weight" type="number" step="0.001" value="0" min="0" readonly tabindex="-1" style="background:#f5f8fc; color:var(--color-text-muted);" title="Auto-computed from quantity × packet weight" /></div>` +
      `<div class="form-group"><label>HSN Code</label><input class="ch-hsn" type="text" inputmode="text" autocomplete="off" placeholder="HSN" style="width:90px; text-transform:uppercase;" /></div>` +
      `<div class="form-group"><label>Sale Rate /kg</label><div style="display:flex; align-items:stretch;"><span style="display:flex; align-items:center; padding:0 8px; border:1px solid var(--color-border); border-right:0; border-radius:6px 0 0 6px; background:var(--color-surface-alt); font-size:14px; color:var(--color-text-muted);">₹</span><input class="ch-rate" type="text" inputmode="decimal" autocomplete="off" placeholder="_" style="flex:1; min-width:70px; border-radius:0 6px 6px 0;" oninput="updateChallanTotal()" /></div></div>` +
      `<div class="form-group"><label>Amount</label><div class="ch-amt" style="font-weight:700; font-size:16px; white-space:nowrap; padding:8px 0;">₹ 0.00</div></div>` +
      `<div class="form-group" style="max-width:70px;"><label>&nbsp;</label><button type="button" class="btn btn-sm btn-danger" onclick="this.closest('.ch-item-row').remove(); updateChallanTotal();">✕</button></div>`;
    // A second line usually continues the same product, so "+ Add Item"
    // carries the previous row's product over (sizes start blank: billing
    // the same size twice must stay a conscious choice).
    const prevRows = wrap.querySelectorAll(".ch-item-row");
    const prevRow = inheritProduct ? prevRows[prevRows.length - 1] : null;
    wrap.appendChild(div);
    const prodSel = div.querySelector(".ch-prod");
    const packSel = div.querySelector(".ch-pack");
    if (window.UI.quickSelect) window.UI.quickSelect(prodSel, "Type product…");
    prodSel.addEventListener("change", () => {
      fillChallanPackOptions(div, prodSel, packSel);
    });
    // Carry the previous row's product into this one (sizes stay blank, so
    // billing the same size twice stays a conscious choice).
    if (inheritProduct && prevRow) {
      const inherited = prevRow.querySelector(".ch-prod").value;
      if (inherited) {
        prodSel.value = inherited;
        prodSel.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
    packSel.addEventListener("change", () => {
      applyPackDefaults(div);
    });
    if (prodSel.value) applyPackDefaults(div);
    return div;
  };

  // The rate cell shows what the eye expects — a rupee amount with two
  // decimals, en-IN grouped ("1,240.00") — while calculations keep parsing a
  // plain number out of it. The ₹ itself is a fixed prefix outside the box,
  // never part of the typed value.
  function parseRateStr(v) {
    const n = parseFloat(String(v == null ? "" : v).replace(/[^\d.]/g, ""));
    return isNaN(n) || n < 0 ? 0 : n;
  }

  function fmtRateInput(v) {
    const n = parseFloat(v);
    if (!(n > 0)) return "";
    return n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function applyPackDefaults(row) {
    refreshBalanceHint(row);
    const packSel = row.querySelector(".ch-pack");
    const opt = packSel.selectedOptions[0];
    if (!opt || !opt.dataset.weight) return;
    const w = parseFloat(opt.dataset.weight) || 0;
    const rate = parseFloat(opt.dataset.rate) || 0;
    const qty = parseFloat(row.querySelector(".ch-qty").value) || 0;
    row.querySelector(".ch-weight").value = (qty * w).toFixed(3);
    // A size without a stored rate leaves the box empty for the typed
    // price; a "0.00" dummy forced manual deletion on every entry.
    row.querySelector(".ch-rate").value = rate > 0 ? fmtRateInput(rate) : "";
    updateChallanTotal();
  }

  // Recompute weight when qty changes (keep rate as-is), then the total.
  // The total MUST refresh here and not in the input's own oninput: the
  // input-level handler runs first with the previous weight, so a total
  // computed there lags one keystroke behind forever (e.g. qty 2 showing
  // the total for qty 3). One computation, always on fresh values.
  document.addEventListener("input", (e) => {
    if (e.target && e.target.classList && e.target.classList.contains("ch-qty")) {
      const row = e.target.closest(".ch-item-row");
      if (row) {
        const packSel = row.querySelector(".ch-pack");
        const opt = packSel.selectedOptions[0];
        if (opt && opt.dataset.weight) {
          const qty = parseFloat(e.target.value) || 0;
          row.querySelector(".ch-weight").value = (qty * (parseFloat(opt.dataset.weight) || 0)).toFixed(3);
        }
        updateChallanTotal();
      }
    }
  });

  // Leaving the rate box re-presents the typed price as a clean rupee
  // amount ("42.5" -> "42.50", "1240" -> "1,240.00"); blank stays blank.
  document.addEventListener("focusout", (e) => {
    if (e.target && e.target.classList && e.target.classList.contains("ch-rate")) {
      e.target.value = fmtRateInput(parseRateStr(e.target.value));
    }
  });

  window.updateChallanTotal = function () {
    let total = 0;
    document.querySelectorAll(".ch-item-row").forEach(r => {
      const w = parseFloat(r.querySelector(".ch-weight").value) || 0;
      const rate = parseRateStr(r.querySelector(".ch-rate").value);
      const amt = w * rate;
      total += amt;
      const amtEl = r.querySelector(".ch-amt");
      if (amtEl) amtEl.textContent = window.UI.money(amt);
    });
    document.getElementById("ch-total").textContent = "Total: ₹ " + total.toFixed(2);
  };

  // Edit a draft challan: refill the create form with its header + lines and
  // switch the submit to update mode. Confirmed/closed/archived/dispatched
  // drafts are refused (the server re-checks), so the button is only offered
  // where this can succeed.
  window.editChallan = async function (id) {
    const msg = document.getElementById("challan-msg");
    try {
      if (!allProducts.length) await loadProducts();
      if (!customers.length) await loadCustomers();
      const d = await window.UI.api("/challans/" + id);
      const st = String(d.status || "").toLowerCase();
      if (st !== "draft") {
        window.UI.notify("Only draft challans can be edited. This one is " + st + ".", "error");
        return;
      }
      if (d.is_archived) { window.UI.notify("This challan is archived. Restore it before editing.", "error"); return; }
      if (d.dispatched_at || d.delivered_at) { window.UI.notify("This challan has already been dispatched.", "error"); return; }
      editingDraftId = d.id;
      editingOriginalIds = (d.items || []).map(it => it.id);
      document.getElementById("challan-form-title").textContent = "Edit Draft " + (d.challan_number || ("#" + d.id));
      document.getElementById("challan-submit-btn").textContent = "Save Changes";
      document.getElementById("ch-customer").value = String(d.customer_id || "");
      const iso = d.challan_date ? new Date(d.challan_date) : new Date();
      document.getElementById("ch-date").value = iso.getFullYear() + "-" +
        String(iso.getMonth() + 1).padStart(2, "0") + "-" + String(iso.getDate()).padStart(2, "0");
      document.getElementById("ch-notes").value = d.notes || "";
      // The footer text froze at creation; it is not editable.
      document.getElementById("ch-footer").disabled = true;
      loadStockPackets();
      const wrap = document.getElementById("ch-items");
      wrap.innerHTML = "";
      (d.items || []).forEach(it => {
        const row = window.addChallanRow();
        row.dataset.itemId = String(it.id);
        const prodSel = row.querySelector(".ch-prod");
        const packSel = row.querySelector(".ch-pack");
        prodSel.value = String(it.product_id || "");
        fillChallanPackOptionsWithValues(prodSel, packSel, it.packaging_size_id, it.quantity, it.weight, it.rate_per_kg, it.hsn_code);
      });
      if (!(d.items || []).length) window.addChallanRow();
      window.updateChallanTotal();
      msg.textContent = "";
      document.getElementById("challan-form-wrap").style.display = "block";
      document.getElementById("challan-form-wrap").scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (e) {
      msg.textContent = e.message || "Could not load challan for editing.";
    }
  };

  // Set a row's pack dropdown then restore the stored qty/weight/rate.
  // fillChallanPackOptions applies the pack defaults (overwriting the rate),
  // so the stored values must be written after it, not before.
  function fillChallanPackOptionsWithValues(prodSel, packSel, packId, qty, weight, rate, hsn_code) {
    fillChallanPackOptions(prodSel.closest(".ch-item-row"), prodSel, packSel);
    if (packId != null) packSel.value = String(packId);
    const row = prodSel.closest(".ch-item-row");
    // Server sends quantity as a decimal string ("1.000"); packets are whole
    // units (step="1", display uses fmtNum(v, 0)), so normalize to an integer
    // instead of showing trailing zeros in the edit form.
    if (qty != null) { const qn = Math.round(parseFloat(qty)); row.querySelector(".ch-qty").value = isNaN(qn) ? qty : String(qn); }
    if (weight != null) row.querySelector(".ch-weight").value = weight;
    // Same money face as fresh entry ("1,240.00"), parsed clean on save.
    if (rate != null) row.querySelector(".ch-rate").value = fmtRateInput(parseFloat(rate));
    // Restore stored HSN code if present.
    if (hsn_code != null) { const h = row.querySelector(".ch-hsn"); if (h) h.value = hsn_code || ""; }
  }

  window.saveChallan = async function (event) {
    if (event) event.preventDefault();
    const __release = window.UI.submitGuard(event);
    if (!__release) return;
    const msg = document.getElementById("challan-msg");
    const customerId = document.getElementById("ch-customer").value;
    if (!customerId) { msg.textContent = "Select a customer."; __release(); return; }
    // Collect rows with their stored line id ("" for newly added rows).
    const rows = [];
    document.querySelectorAll(".ch-item-row").forEach(r => {
      const prodId = r.querySelector(".ch-prod").value;
      const packId = r.querySelector(".ch-pack").value;
      if (prodId && packId) rows.push({
        itemId: r.dataset.itemId || "",
        product_id: parseInt(prodId),
        packaging_size_id: parseInt(packId),
        quantity: parseFloat(r.querySelector(".ch-qty").value) || 0,
        weight: parseFloat(r.querySelector(".ch-weight").value) || 0,
        rate_per_kg: parseRateStr(r.querySelector(".ch-rate").value),
        hsn_code: r.querySelector(".ch-hsn").value.trim() || null,
      });
    });
    if (!rows.length) { msg.textContent = "Add at least one line item with product and packet size."; __release(); return; }
    if (editingDraftId) {
      // Update mode: header first, then existing lines, then new lines, then
      // removed lines last (adding before deleting keeps the server's
      // "at least one line" rule satisfied throughout).
      try {
        await window.UI.api("/challans/" + editingDraftId, {
          method: "PUT",
          body: {
            customer_id: parseInt(customerId),
            challan_date: document.getElementById("ch-date").value,
            notes: document.getElementById("ch-notes").value,
          },
        });
        const kept = new Set();
        for (const r of rows) {
          if (r.itemId) {
            kept.add(String(r.itemId));
            await window.UI.api("/challans/" + editingDraftId + "/items/" + r.itemId, {
              method: "PUT",
              body: {
                product_id: r.product_id,
                packaging_size_id: r.packaging_size_id,
                quantity: r.quantity,
                weight: r.weight,
                rate_per_kg: r.rate_per_kg,
                hsn_code: r.hsn_code,
              },
            });
          }
        }
        for (const r of rows) {
          if (!r.itemId) {
            const created = await window.UI.api("/challans/" + editingDraftId + "/items", {
              method: "POST",
              body: {
                product_id: r.product_id,
                packaging_size_id: r.packaging_size_id,
                quantity: r.quantity,
                weight: r.weight,
                rate_per_kg: r.rate_per_kg,
                hsn_code: r.hsn_code,
              },
            });
            if (created && created.id) kept.add(String(created.id));
          }
        }
        for (const oldId of editingOriginalIds) {
          if (!kept.has(String(oldId))) {
            await window.UI.api("/challans/" + editingDraftId + "/items/" + oldId, { method: "DELETE" });
          }
        }
        const savedId = editingDraftId;
        msg.textContent = "Draft challan updated.";
        window.cancelChallanForm();
        loadChallans();
        viewChallan(savedId);
        __release();
      } catch (e) {
        msg.textContent = e.message || "Error";
        __release();
      }
      return;
    }
    const items = rows.map(({ product_id, packaging_size_id, quantity, weight, rate_per_kg, hsn_code }) =>
      ({ product_id, packaging_size_id, quantity, weight, rate_per_kg, hsn_code }));
    if (!items.length) { msg.textContent = "Add at least one line item with product and packet size."; __release(); return; }
    // Anti-forget nudge: a blank number auto-numbers, so confirm the blank
    // explicitly instead of decorating the box. Typed numbers flow straight
    // through; drafts never reach here (edit path returns above).
    const typedNo = (document.getElementById("ch-number").value || "").trim();
    if (!typedNo && !confirm("Leave the challan number blank for auto-numbering?\n\nOK = use the next automatic number.\nCancel = go back and type one.")) { __release(); return; }
    try {
      const footerVal = document.getElementById("ch-footer").value;
      const res = await window.UI.api("/challans", {
        method: "POST",
        body: {
          customer_id: parseInt(customerId),
          challan_date: document.getElementById("ch-date").value,
          challan_number: typedNo || null,
          notes: document.getElementById("ch-notes").value,
          footer_id: footerVal ? parseInt(footerVal) : null,
          items: items,
        },
      });
      const data = res;
      msg.textContent = `Created challan ${data.challan_number || ""} — ${fmtW2(data.total_weight)} kg, ₹ ${data.total_price || 0}`;
      document.getElementById("challan-form-wrap").style.display = "none";
      document.getElementById("new-challan-form").reset();
      loadChallans();
      __release();
    } catch (e) {
      msg.textContent = e.message || "Error";
      __release();
    }
  };

  // Backwards-compatible alias
  window.createChallan = function () { window.saveChallan(); };

  // Dispatch history for the transporter/vehicle pickers: fetched when a
  // challan opens, so the first entry is typed by hand and later ones pick
  // from it. A fetch failure just leaves both boxes as free-text inputs.
  async function loadDispatchOptions() {
    const fill = (id, values) => {
      const dl = document.getElementById(id);
      if (!dl) return;
      dl.innerHTML = (values || []).map(v =>
        `<option value="${esc(v).replace(/"/g, "&quot;")}">`).join("");
    };
    try {
      const d = await window.UI.api("/challans/dispatch-options") || {};
      fill("disp-transporter-list", d.transporters);
      fill("disp-vehicle-list", d.vehicles);
    } catch (e) { console.error("Dispatch options", e); }
  }

  window.viewChallan = async function (id, highlightPayId) {
    const card = document.getElementById("challan-detail-card");
    const body = document.getElementById("challan-detail-body");
    try {
      const d = await window.UI.api("/challans/" + id);
      const fmtD = iso => iso ? window.UI.fmtDay(iso) : "—";
      let dispatchHtml = "";
      if (d.is_archived) {
        dispatchHtml = "<div style='background:#f1f5f9; border-radius:6px; padding:10px 12px; margin-bottom:12px; font-size:13px;'>" +
          "🔒 This challan is archived and read-only. Restore it to dispatch, deliver or collect payment." +
          "</div>";
      } else if (d.delivered_at) {
        dispatchHtml = "<div style='background:#d1fae5; border-radius:6px; padding:10px 12px; margin-bottom:12px; font-size:13px;'>" +
          `✅ Delivered on ${fmtD(d.delivered_at)}` +
          (d.dispatched_at ? ` (dispatched ${fmtD(d.dispatched_at)})` : "") +
          (d.transporter ? ` · ${esc(d.transporter)}` : "") +
          (d.vehicle_no ? ` · ${esc(d.vehicle_no)}` : "") + "</div>";
      } else if (d.dispatched_at) {
        dispatchHtml = "<div style='background:#fef3c7; border-radius:6px; padding:10px 12px; margin-bottom:12px; font-size:13px;'>" +
          `🚚 Dispatched on ${fmtD(d.dispatched_at)}` +
          (d.transporter ? ` · ${esc(d.transporter)}` : "") +
          (d.vehicle_no ? ` · ${esc(d.vehicle_no)}` : "") +
          ` <button class="btn btn-sm btn-primary" data-approve style="margin-left:8px;" onclick="deliverChallan(${d.id})">Mark Delivered</button></div>`;
      } else {
        const today = new Date();
        const todayISO = today.getFullYear() + "-" +
          String(today.getMonth() + 1).padStart(2, "0") + "-" + String(today.getDate()).padStart(2, "0");
        dispatchHtml = "<div style='background:#f5f8fc; border-radius:6px; padding:10px 12px; margin-bottom:12px; font-size:13px;'>" +
          `<strong>Dispatch</strong><div class="form-row" style="margin-top:8px;">` +
          `<div class="form-group"><label>Date</label><input id="disp-date" type="date" value="${todayISO}" /></div>` +
          `<div class="form-group"><label>Transporter</label><input id="disp-transporter" list="disp-transporter-list" placeholder="Type new, or pick from history" autocomplete="off" /><datalist id="disp-transporter-list"></datalist></div>` +
          `<div class="form-group"><label>Vehicle No</label><input id="disp-vehicle" list="disp-vehicle-list" placeholder="MH-12-AB-1234" autocomplete="off" /><datalist id="disp-vehicle-list"></datalist></div>` +
          `</div><button class="btn btn-sm btn-primary" data-approve id="disp-go" disabled title="Fill the dispatch date and transporter to enable" onclick="dispatchChallan(${d.id})">Dispatch Now</button>` +
          `<span style="font-size:12px; color:var(--color-text-muted); margin-left:8px;">Date and transporter are required; vehicle is optional.</span></div>`;
      }
      let itemsHtml = "<p>No items.</p>";
      if (d.items && d.items.length) {
        itemsHtml = "<table><thead><tr><th>Product</th><th>Pack Size</th><th>Qty</th><th>Weight</th><th>Rate</th><th>Amount</th></tr></thead><tbody>" +
          d.items.map(it => `<tr><td>${esc(it.product_name || "—")}</td><td>${esc(it.size_name || "—")}</td><td class="num">${fmtNum(it.quantity, 0)} pkts</td><td class="num">${fmtNum(it.weight, 3)} kg</td><td class="num">${fmtNum(it.rate_per_kg, 2)}/kg</td><td class="num">${fmtNum(it.amount, 2)}</td></tr>`).join("") +
          "</tbody></table>";
      }
      let retHtml = "";
      if (d.returns && d.returns.length) {
        const retRows = d.returns.map(r => {
          const lines = (r.items || []).map(ri => {
            const qty = fmtNum((parseFloat(ri.quantity || 0)), 0);
            const weight = fmtNum((parseFloat(ri.weight || 0)), 3);
            const amount = window.UI.money((parseFloat(ri.amount || 0)));
            return `<tr class="num"><td>${esc(ri.product_name || "—")}</td><td>${esc(ri.size_name || "—")}</td><td class="num">${qty} pkts</td><td class="num">${weight} kg</td><td class="num">${amount}</td></tr>`;
          }).join("");
          return `<div style="margin-bottom:10px; border:1px solid var(--color-border); border-radius:6px; padding:8px 10px; background:#fef3c7;">
            <div style="font-size:13px; font-weight:600; margin-bottom:4px;">↩ Return #${r.id} — ${window.UI.dateWithTime(r.return_date, r.created_at)} · ${esc(r.reason || "—")}</div>
            <table style="font-size:12px; width:100%; border-collapse:collapse; table-layout:fixed;"><colgroup><col style="width:28%"><col style="width:14%"><col style="width:14%"><col style="width:14%"><col style="width:16%"></colgroup><thead><tr><th style="text-align:left;">Product</th><th style="text-align:left;">Pack Size</th><th style="text-align:right;">Qty</th><th style="text-align:right;">Weight</th><th style="text-align:right;">Amount</th></tr></thead><tbody>${lines}</tbody></table>
            <div style="margin-top:6px; font-size:13px; font-weight:600; text-align:right;">Credit: ${window.UI.money(parseFloat(r.amount_returned || 0))}</div>
          </div>`;
        }).join("");
        retHtml = "<h4 style='font-size:14px; margin:12px 0 6px;'>Packet Returns</h4>" + retRows;
      }
      let payHtml = "";
      try {
        const showArch = document.getElementById("ch-show-archived").checked;
        const pays = await window.UI.api("/payments/challan/" + id + (showArch ? "?include_archived=true" : ""));
        if (pays && pays.length) {
          payHtml = "<h4 style='font-size:14px; margin:12px 0 6px;'>Payments Received</h4><div class='table-wrap'><table><thead><tr><th>Date</th><th>Amount</th><th>Mode</th><th>Ref</th><th>Reason</th><th></th></tr></thead><tbody>" +
            pays.map(p => `<tr data-pay-id="${p.id}" class='${window.UI.archivedRowClass(p.is_archived)}'><td>${window.UI.archivedBadge(p.is_archived)}${window.UI.dateWithTime(p.payment_date, p.created_at)}${p.is_archived && p.archive_reason ? "<br><span class='text-muted small'>Reason: " + esc(p.archive_reason) + "</span>" : ""}</td><td>${window.UI.money(p.amount)}</td><td>${esc(p.payment_mode || "—")}</td><td title="${esc(p.transaction_ref || "")}">${esc(p.transaction_ref || "—")}</td><td>${p.is_archived ? esc(p.archive_reason || "") : ""}</td><td><span class="row-actions">${p.is_archived ? `<button class="btn btn-sm btn-restore" onclick="restoreChallanPayment(${p.id}, ${id})">Restore</button>` : `<button class="btn btn-sm btn-warn" data-approve title="Correct amount, date, mode or ref" onclick="editChallanPayment(${p.id}, ${id})">Edit</button><button class="btn btn-sm btn-danger" onclick="deleteChallanPayment(${p.id}, ${id})">Archive</button>`}</span></td></tr>`).join("") +
            "</tbody></table></div>";
        }
      } catch (e) { console.error("Payments", e); }
      body.innerHTML = dispatchHtml +
        // Compact header: four label/value pairs per row instead of one, so
        // the detail card stops eating half the page. Close Challan lives in
        // the actions row below; Back to List sits highlighted in the header.
        "<div style='display:grid; grid-template-columns: 92px 1fr 92px 1fr; gap:3px 10px; margin-bottom:10px; font-size:13px;'>" +
        "<strong>Number</strong><span>" + esc(d.challan_number) + "</span>" +
        "<strong>Date</strong><span>" + window.UI.dateWithTime(d.challan_date, d.created_at) + "</span>" +
        "<strong>Customer</strong><span>" + esc(d.customer_name || "—") + "</span>" +
        "<strong>Status</strong><span>" + esc(d.status) + "</span>" +
        "<strong>Total</strong><span>" + window.UI.money(d.total_price) + "</span>" +
        "<strong>Paid</strong><span>" + window.UI.money(d.paid_amount) + "</span>" +
        "<strong>Weight</strong><span>" + fmtW2(d.total_weight) + " kg</span>" +
        "<strong>Returned</strong><span>" + (d.returned_qty ? fmtNum(d.returned_qty, 0) : "0") + " pkts</span>" +
        "<strong>Balance Due</strong><span>" + window.UI.money(d.outstanding_amount) + "</span>" +
        "</div><div class='table-wrap'>" + itemsHtml + "</div>" + retHtml + payHtml;
      card.style.display = "block";
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
      // Global-search direct open: land on the exact receipt row.
      if (highlightPayId) {
        const row = body.querySelector('tr[data-pay-id="' + highlightPayId + '"]');
        if (row) {
          row.style.background = "#fef9c3";
          row.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      }
      // Dispatch Now stays dormant until the two details it cannot do
      // without (dispatch date + transporter) carry a value; the vehicle
      // stays optional. Typing re-evaluates immediately. The button keeps
      // its inline onclick: a natively disabled button never fires click
      // events, so the guard here is the only gate it needs.
      const dispGo = document.getElementById("disp-go");
      if (dispGo) {
        const dateEl = document.getElementById("disp-date");
        const trEl = document.getElementById("disp-transporter");
        const syncDispatch = () => {
          dispGo.disabled = !((dateEl.value || "") && ((trEl.value || "").trim()));
        };
        dateEl.addEventListener("input", syncDispatch);
        trEl.addEventListener("input", syncDispatch);
        syncDispatch();
      }
      // Build the printable copy first so the Print button is never visible
      // before there is something to print.
      buildPrintPanel(d);
      renderChallanActions(d);
      loadDispatchOptions();
    } catch (e) {
      body.innerHTML = "<p style='color:var(--color-danger)'>Could not load details: " + esc(e.message || e) + "</p>";
      card.style.display = "block";
      document.getElementById("challan-detail-actions").innerHTML = "";
    }
  };

  function renderChallanActions(d) {
    const box = document.getElementById("challan-detail-actions");
    const st = String(d.status || "").toLowerCase();
    let html = "";
    if (d.is_archived) {
      html = window.UI.archivedBadge(true) + "read-only";
      box.innerHTML = html;
      return;
    }
    if (st === "draft") {
      // Dispatched drafts already left the building: the server refuses any
      // edit with a reason, so don't offer the button at all.
      if (!d.dispatched_at && !d.delivered_at) {
        html += `<button class="btn btn-sm btn-warn" data-approve onclick="editChallan(${d.id})" title="Edit customer, date, notes and line items">Edit Draft</button> `;
      }
      html += `<button class="btn btn-sm btn-primary" data-approve onclick="setChallanStatus(${d.id}, 'confirmed')" title="Confirm this challan">Confirm Challan</button>`;
    }
    if (["draft", "confirmed", "partially_paid", "paid"].includes(st)) {
      html += `<button class="btn btn-sm btn-restore" data-approve onclick="setChallanStatus(${d.id}, 'closed')" title="Mark this challan as closed (no further changes)">Close Challan</button>`;
    }
    if (st === "closed") html += `<span class="badge badge-closed">Closed</span> <button class="btn btn-sm btn-restore" data-approve onclick="reopenChallan(${d.id})" title="Reopen this challan (undo the close)">Reopen</button>`;
    html += ` <button class="btn btn-sm btn-export" onclick="printChallan(${d.id})" title="Print an A4 delivery challan">Print Challan</button>`;
    // Return packets: only for non-archived challans that are confirmed or later
    // and still have outstanding balance (packets can only be returned if delivered/unpaid).
    const out = parseFloat(d.outstanding_amount || 0);
    if (!d.is_archived && ["confirmed","partially_paid","paid","dispatched","delivered"].includes(st) && out > 0) {
      const returned = parseFloat(d.returned_qty || 0);
      const totalQty = parseFloat(d.total_qty || 0);
      html += ` <button class="btn btn-sm btn-return" data-approve onclick="openReturnForm(${d.id}, ${totalQty}, ${out})" title="Record a packet return against this challan">Return Packets…</button>`;
      if (returned > 0) {
        html += ` <span class="badge badge-return" title="Returned">↩ ${returned} / ${totalQty} packets returned</span>`;
      }
    }
    // A sales invoice is a separate tax document raised FROM this challan.
    // Which of the two buttons to show depends on whether one already exists,
    // so ask the server rather than guessing from the status. A challan that
    // is not yet billable (draft, or goods not dispatched) keeps its button
    // so the blocked click can explain itself instead of hiding the action.
    const invBlocked = st === "draft"
      ? "This challan is still a draft \u2014 confirm it first. A draft is not yet a receivable, so it cannot be billed."
      : (!d.dispatched_at
        ? "This challan has not been dispatched yet. A tax invoice is raised when the goods leave, not before."
        : "");
    html += ` <button class="btn btn-sm btn-opening" data-approve id="inv-btn-${d.id}"${invBlocked ? ` data-block-reason="${invBlocked}"` : ""}
        onclick="openInvoice(${d.id})" title="Raise or print the sales invoice for this challan">Sales Invoice…</button>`;
    html += ` <button class="btn btn-sm btn-wa" id="wa-btn-${d.id}"
        onclick="shareInvoice(${d.id})" title="Share the sales invoice on WhatsApp" aria-label="Share on WhatsApp"
        style="padding:6px 10px;"><svg width="16" height="16" viewBox="0 0 24 24" fill="#25D366" aria-hidden="true"><path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z"/></svg></button>`;
    html += ` <button class="btn btn-sm btn-info" id="pdf-btn-${d.id}"
        onclick="downloadInvoicePdf(${d.id})" title="Download the sales invoice as a PDF file">PDF</button>`;
    html += ` <button class="btn btn-sm btn-tool" data-approve
        onclick="emailInvoicePdf(${d.id})" title="Email the sales invoice PDF (blank sends to the customer email on file)">Email PDF</button>`;
    box.innerHTML = html;
    loadInvoiceState(d.id);
  };

  /* Build the printable document from the challan's FROZEN header, never from
     the live company profile: editing the profile later must not change what an
     already-issued challan says. Every value printed here comes from the
     snapshot columns on the challan itself. */
  function escP(v) { return esc(v == null ? "" : String(v)); }

  function printLine(label, value) {
    if (!value) return "";
    return `<div class="cp-line">${escP(label)}: ${escP(value)}</div>`;
  }

  function buildPrintPanel(d) {
    const fmtD = iso => iso ? window.UI.fmtDay(iso) : "—";
    const num = (v, dp) => {
      const n = parseFloat(v);
      return isNaN(n) ? "0" : n.toFixed(dp == null ? 2 : dp);
    };
    const totalPkts = (d.items || []).reduce((a, it) => a + (parseFloat(it.quantity) || 0), 0);
    const totalKg = (d.items || []).reduce((a, it) => a + (parseFloat(it.weight) || 0), 0);
    const totalAmt = (d.items || []).reduce((a, it) => a + (parseFloat(it.amount) || 0), 0);

    // Printing the GSTIN on a delivery challan is a business choice, not a
    // legal requirement - the challan carries no tax. Suppressing it avoids
    // the copy being read as tax paperwork. Falls back to showing it if the
    // settings call fails, because hiding it is the optional direction.
    const showGstin = window.UI ? window.UI.challanShowGstin !== false : true;

    const coLines = [
      d.company_address,
      d.company_phone ? "Phone: " + d.company_phone : "",
      d.company_email,
    ].filter(Boolean).map(l => `<div class="cp-line">${escP(l)}</div>`).join("");

    // The challan is a DELIVERY document, not a tax invoice - the business
    // confirmed this. A tax invoice is issued separately from the challan
    // (which must exist first). Saying so on the printed face is the
    // cheapest way to stop it being filed or claimed as an invoice, so the
    // wording is part of the document rather than a note in the help file.

    const head = (d.stamped || d.company_name) ? `
        <div class="cp-co">
          <h1>${escP(d.company_name || "")}</h1>
          ${coLines}
          ${(d.company_gstin && showGstin) ? `<div class="cp-line cp-gst">GSTIN: ${escP(d.company_gstin)}</div>` : ""}
        </div>` : `
        <div class="cp-co">
          <h1>Delivery Challan</h1>
          <div class="cp-line cp-warn">Company details not recorded for this challan.
            Set them in Settings &rsaquo; Company Profile.</div>
        </div>`;

    const custLines = [
      d.cust_company_name,
      d.cust_address,
      d.cust_gst_no ? "GSTIN: " + d.cust_gst_no : "",
      d.cust_contact_number ? "Phone: " + d.cust_contact_number : "",
    ].filter(Boolean).map(l => `<div class="cp-line">${escP(l)}</div>`).join("");

    const rows = (d.items || []).map((it, i) => `
        <tr>
          <td>${i + 1}</td>
          <td>${escP(it.product_name || "—")}</td>
          <td>${escP(it.size_name || "—")}</td>
          <td>${escP(it.hsn_code || "—")}</td>
          <td class="num">${num(it.quantity, 0)} pkts</td>
          <td class="num">${num(it.weight, 3)} kg</td>
          <td class="num">${num(it.rate_per_kg, 2)}/kg</td>
          <td class="num">${num(it.amount, 2)}</td>
        </tr>`).join("");

    const el = document.getElementById("challan-print");
    if (!el) return;
    el.innerHTML = `
      <div class="cp-sheet">
        <div class="cp-head">
          <img src="/frontend/assets/logo.png?v=4" alt="" />
          ${head}
        </div>

        <div class="cp-title">
          <div class="cp-kind">Delivery Challan</div>
          <div class="cp-no"><b>${escP(d.challan_number)}</b> &nbsp;&middot;&nbsp; Date: ${fmtD(d.challan_date)}
            &nbsp;&middot;&nbsp; Status: ${escP(d.status)}</div>
        </div>

        <div class="cp-parties">
          <div class="cp-party">
            <h4>Delivered To</h4>
            <div class="cp-line"><b>${escP(d.customer_name || "—")}</b></div>
            ${custLines}
          </div>
          <div class="cp-party">
            <h4>Summary</h4>
            ${printLine("Total packets", num(totalPkts, 0))}
            ${printLine("Total weight (kg)", num(totalKg, 3) + " kg")}
            ${printLine("Paid", "₹ " + num(d.paid_amount, 2))}
            ${printLine("Outstanding", "₹ " + num(d.outstanding_amount, 2))}
          </div>
        </div>

        <table>
          <thead><tr>
            <th style="width:5%">#</th>
            <th style="width:26%">Product</th>
            <th style="width:12%">Pack Size</th>
            <th style="width:10%">HSN</th>
            <th style="width:11%" class="num">Qty</th>
              <th style="width:13%" class="num">Weight</th>
            <th style="width:13%" class="num">Rate</th>
            <th style="width:16%" class="num">Amount (₹)</th>
          </tr></thead>
          <tbody>${rows || `<tr><td colspan="8">No items on this challan.</td></tr>`}</tbody>
          <tfoot>
            <tr>
              <td colspan="4">Total</td>
              <td class="num">${num(totalPkts, 0)} pkts</td>
              <td class="num">${num(totalKg, 3)} kg</td>
              <td class="num"></td>
              <td class="num">${num(totalAmt, 2)}</td>
            </tr>
          </tfoot>
        </table>

        <div class="cp-words">
          <b>Amount in words</b><br />${escP(d.total_in_words || "")}
        </div>

        <div class="cp-signs">
          <div class="cp-sign">Received by</div>
          <div class="cp-sign">For ${escP(d.company_name || "the supplier")} &mdash; Authorised Signatory</div>
        </div>

        ${d.footer_body ? `<div class="cp-terms"><b>Terms:</b> ${escP(d.footer_body)}</div>` : (d.company_terms ? `<div class="cp-terms"><b>Terms:</b> ${escP(d.company_terms)}</div>` : "")}
      </div>`;
  }

  /* Both print paths set a body class so the print stylesheet knows which of
     the two documents to emit, then clear it afterwards. Without that, printing
     an invoice would also print the challan sitting in the other panel. */
  function printOnly(cls) {
    document.body.classList.add(cls);
    window.print();
    // afterprint is not universally reliable, so also clear it on a short
    // timer; a stale class would blank the next print.
    setTimeout(() => document.body.classList.remove(cls), 500);
  }

  window.printChallan = function (id) {
    const el = document.getElementById("challan-print");
    if (!el || !el.innerHTML.trim()) {
      window.UI.notify("Open the challan first, then print", "error");
      return;
    }
    printOnly("printing-challan");
  };

  /* --- Sales tax invoice ------------------------------------------------- */

  // Turns the row's "Sales Invoice..." button into "Print Sales Invoice" once
  // one exists, so the current state is visible without opening anything.
  window.loadInvoiceState = async function (challanId) {
    const btn = document.getElementById("inv-btn-" + challanId);
    if (!btn) return;
    try {
      const inv = await window.UI.api("/challans/" + challanId + "/invoice");
      if (inv && inv.invoice_number) {
        btn.textContent = "Print Sales Invoice";
        btn.setAttribute("data-invoice-id", inv.id);
        btn.removeAttribute("data-block-reason");
      }
    } catch (e) {
      /* Leave the button as "Sales Invoice..." - the server is the authority
         on whether it can be issued, and it will explain if it cannot. */
    }
  };

  // If an invoice already exists, print it. Otherwise ask, then create.
  window.openInvoice = async function (challanId) {
    const existingId = (document.getElementById("inv-btn-" + challanId) || {})
      .getAttribute("data-invoice-id");
    if (existingId) {
      await printInvoice(existingId);
      return;
    }
    if (!confirm(
      "Create a sales invoice (tax invoice) for this challan?\n\n" +
      "The invoice total will equal the challan total - GST is taken out of " +
      "that amount, not added on top. One challan can only be invoiced once.")) {
      return;
    }
    try {
      const inv = await window.UI.api("/challans/" + challanId + "/invoice", { method: "POST", body: {} });
      (inv.warnings || []).forEach(w => window.UI.notify(w, "warning"));
      const btn = document.getElementById("inv-btn-" + challanId);
      if (btn) {
        btn.textContent = "Print Sales Invoice";
        btn.setAttribute("data-invoice-id", inv.id);
      }
      window.UI.notify("Sales invoice " + inv.invoice_number + " created.", "success");
      await printInvoice(inv.id);
    } catch (e) {
      window.UI.notify(e.message || "Could not create the sales invoice", "error");
    }
  };

  // Share the sales invoice on WhatsApp (click-to-chat): opens WhatsApp
  // with the invoice summary prefilled; sending and attaching the PDF stay
  // manual. No Meta setup, no cost. Needs the customer's phone number.
  window.shareInvoice = async function (challanId) {
    const existingId = (document.getElementById("inv-btn-" + challanId) || {})
      .getAttribute("data-invoice-id");
    if (!existingId) {
      window.UI.infoDialog("Nothing to share yet",
        "Raise the sales invoice first (Sales Invoice… button), then share it.");
      return;
    }
    try {
      const d = await window.UI.api("/invoices/" + existingId);
      let digits = String(d.cust_contact_number || "").replace(/\D/g, "");
      if (digits.length === 10) digits = "91" + digits;
      if (digits.length !== 12) {
        window.UI.infoDialog("No WhatsApp number",
          "This customer has no usable 10-digit phone number. Add it on the Customers page first.");
        return;
      }
      const date = d.invoice_date ? window.UI.fmtDay(d.invoice_date) : "";
      // Draft challans carry outstanding 0 (not yet receivables), so a zero
      // balance with zero paid must NOT read as "(paid)" - it means no money
      // has moved at all.
      const bal = parseFloat(d.challan_outstanding) || 0;
      const got = parseFloat(d.challan_paid) || 0;
      const tail = bal > 0 ? ` | Balance due: ₹${d.challan_outstanding}`
        : (got > 0 ? " (paid)" : " (no payment recorded yet)");
      const lines = [
        `${d.company_name || "Tax Invoice"} — Tax Invoice ${d.invoice_number || ""} dated ${date}`,
        d.challan_number ? `Delivery challan: ${d.challan_number}` : "",
        `Total: ₹${d.grand_total || 0}${tail}`,
      ].filter(Boolean).join("\n");
      window.open("https://wa.me/" + digits + "?text=" + encodeURIComponent(lines), "_blank");
    } catch (e) {
      window.UI.notify(e.message || "Could not load the invoice", "error");
    }
  };

  // Email the sales invoice PDF: prefilled with the customer email on
  // file (blank sends there anyway); a typed address overrides for this
  // send.
  window.emailInvoicePdf = async function (challanId) {
    const existingId = (document.getElementById("inv-btn-" + challanId) || {})
      .getAttribute("data-invoice-id");
    if (!existingId) {
      window.UI.infoDialog("Nothing to send yet",
        "Raise the sales invoice first (Sales Invoice… button), then email its PDF.");
      return;
    }
    let current = "";
    try {
      const d = await window.UI.api("/invoices/" + existingId);
      current = (d && d.customer_email) || "";
    } catch (e) { /* prefill is a courtesy; the server default still applies */ }
    const raw = prompt("Send invoice PDF to email address (blank = customer email on file):", current);
    if (raw === null) return;
    try {
      const res = await window.UI.api("/invoices/" + existingId + "/send-email",
        { method: "POST", body: { to: raw.trim() } });
      window.UI.notify(
        "Invoice emailed to " + (((res && res.to) || []).join(", ") || "customer"), "success");
    } catch (e) {
      window.UI.notify(e.message || "Email failed", "error");
    }
  };
  // Invoice PDF: the file version of the printed tax invoice, for
  // attaching to the WhatsApp share (links carry text only, never files).
  window.downloadInvoicePdf = async function (challanId) {
    const existingId = (document.getElementById("inv-btn-" + challanId) || {})
      .getAttribute("data-invoice-id");
    if (!existingId) {
      window.UI.infoDialog("Nothing to download yet",
        "Raise the sales invoice first (Sales Invoice… button), then download its PDF.");
      return;
    }
    try {
      await window.UI.download("/invoices/" + existingId + "/pdf", "invoice-" + existingId + ".pdf");
    } catch (e) {
      window.UI.notify(e.message || "Download failed", "error");
    }
  };

  window.printInvoice = async function (invoiceId) {
    const d = await window.UI.api("/invoices/" + invoiceId);
    const el = document.getElementById("invoice-print");
    if (!el) return;

    const escP = v => esc(v == null ? "" : String(v));
    const num = (v, dp) => {
      const n = parseFloat(v);
      return isNaN(n) ? "0" : n.toFixed(dp == null ? 2 : dp);
    };
    const fmtD = iso => iso ? window.UI.fmtDay(iso) : "";

    const coLines = [
      d.company_address,
      d.company_phone ? "Phone: " + d.company_phone : "",
      d.company_email,
    ].filter(Boolean).map(l => `<div class="ip-line">${escP(l)}</div>`).join("");

    const custName = d.cust_company_name || d.customer_name || "";
    const custLines = [
      d.cust_address,
      d.cust_gst_no ? "GSTIN: " + d.cust_gst_no : "",
      d.place_of_supply ? "Place of supply: " + d.place_of_supply : "",
      d.cust_contact_number ? "Phone: " + d.cust_contact_number : "",
    ].filter(Boolean).map(l => `<div class="ip-line">${escP(l)}</div>`).join("");
    const custNameHtml = custName
      ? `<div class="ip-cust-name">${escP(custName)}</div>` : "";

    const rows = (d.items || []).map((it, i) => `
      <tr>
        <td>${i + 1}</td>
        <td>${escP(it.product_name || "—")}</td>
        <td>${escP(it.size_name || "—")}</td>
        <td>${escP(it.hsn_code || "—")}</td>
        <td class="num">${num(it.quantity, 0)} pkts</td>
        <td class="num">${num(it.weight, 3)} kg</td>
        <td class="num">${num(it.rate_per_kg, 2)}/kg</td>
        <td class="num">${num(it.amount, 2)}</td>
        <td class="num">${num(it.taxable_value, 2)}</td>
        <td class="num">${num(it.gst_rate, 2)}%</td>
        <td class="num">${num(
          (parseFloat(it.cgst) || 0) + (parseFloat(it.sgst) || 0) + (parseFloat(it.igst) || 0), 2)}</td>
        <td class="num">${num(it.amount, 2)}</td>
      </tr>`).join("");

    // The tax breakup, one row set per distinct GST rate so mixed-rate
    // invoices cannot show a single misleading figure. Which heads appear
    // depends on the supply type frozen on the invoice: an inter-state
    // supply shows IGST only. CGST/SGST are each half the line rate.
    const rfmt = v => String(Math.round((parseFloat(v) || 0) * 100) / 100);
    const rateGroups = {};
    (d.items || []).forEach(it => {
      const r = Math.round((parseFloat(it.gst_rate) || 0) * 100) / 100;
      const g = rateGroups[r] || (rateGroups[r] = { rate: r, cgst: 0, sgst: 0, igst: 0 });
      g.cgst += parseFloat(it.cgst) || 0;
      g.sgst += parseFloat(it.sgst) || 0;
      g.igst += parseFloat(it.igst) || 0;
    });
    const taxCell = v => `<td class="num">${num(v, 2)}</td>`;
    const taxRows = Object.values(rateGroups).map(g => {
      if (d.intra_state) {
        const half = rfmt(g.rate / 2);
        return `<tr class="ip-tax"><td colspan="9"></td><td class="num">CGST @ ${half}%</td>${taxCell(g.cgst)}${taxCell(g.cgst)}</tr>`
          + `<tr class="ip-tax"><td colspan="9"></td><td class="num">SGST @ ${half}%</td>${taxCell(g.sgst)}${taxCell(g.sgst)}</tr>`;
      }
      return `<tr class="ip-tax"><td colspan="9"></td><td class="num">IGST @ ${rfmt(g.rate)}%</td>${taxCell(g.igst)}${taxCell(g.igst)}</tr>`;
    }).join("");

    const noHsn = (d.items || []).filter(it => !it.hsn_code).length;

    el.innerHTML = `
      <div class="ip-sheet">
        <div class="ip-head">
          <img src="/frontend/assets/logo.png?v=4" alt="" />
          <div class="ip-co">
            <h1>${escP(d.company_name || "")}</h1>
            ${coLines}
            ${d.company_gstin ? `<div class="ip-line ip-gst">GSTIN: ${escP(d.company_gstin)}</div>` : ""}
          </div>
        </div>

        <div class="ip-title">
          <div class="ip-kind">Tax Invoice</div>
          <div class="ip-taxdoc">This is a tax invoice. GST is charged on the amounts shown below.</div>
          <div class="ip-no"><b>${escP(d.invoice_number)}</b> &nbsp;&middot;&nbsp;
            Date: ${fmtD(d.invoice_date)}
            ${d.challan_number ? `&nbsp;&middot;&nbsp; Delivery challan: ${escP(d.challan_number)}` : ""}</div>
        </div>

        <div class="ip-parties">
          <div class="ip-party">
            <h4>Billed to</h4>
            ${custNameHtml}
            ${custLines}
          </div>
          <div class="ip-party">
            <h4>Supply details</h4>
            <div class="ip-line">${d.intra_state ? "Intra-state supply (CGST + SGST)" : "Inter-state supply (IGST)"}</div>
            <div class="ip-line">Challan: ${escP(d.challan_number || "—")}</div>
          </div>
        </div>

        <table>
          <thead>
            <tr>
              <th>#</th><th>Product</th><th>Size</th><th>HSN</th>
              <th class="num">Qty</th><th class="num">Weight</th><th class="num">Rate</th>
              <th class="num">Amount</th>
              <th class="num">Taxable</th><th class="num">GST %</th><th class="num">Tax</th>
              <th class="num">Total</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
          <tfoot>
            <tr><td colspan="8">Taxable value</td>
                <td class="num" colspan="3">${num(d.taxable_value, 2)}</td>
                <td class="num">${num(d.grand_total, 2)}</td></tr>
            ${taxRows}
            <tr><td colspan="11" style="text-align:right">Grand total</td>
                <td class="num">${num(d.grand_total, 2)}</td></tr>
          </tfoot>
        </table>

        <div class="ip-words">
          <b>Total in words</b><br />${escP(d.total_in_words || "")}
        </div>

        ${noHsn ? `<div class="ip-note">${noHsn} line(s) have no HSN code. Set it in Inventory → Edit product → HSN code - your customer may need it to claim input credit.</div>` : ""}

        <div class="ip-signs">
          <div class="ip-sign">For ${escP(d.company_name || "the seller")}</div>
          <div class="ip-sign">Authorised signatory</div>
          <div class="ip-sign">Received by</div>
        </div>

        ${d.company_terms ? `<div class="ip-terms">${escP(d.company_terms)}</div>` : ""}
      </div>`;
    // Suppress browser print header showing "Challans" (page title) at top right.
    const prevTitle = document.title;
    document.title = "Tax Invoice";
    printOnly("printing-invoice");
    document.title = prevTitle;
  };

  window.setChallanStatus = async function (id, status) {
    const labels = { confirmed: "confirm", closed: "close" };
    if (!confirm(`Are you sure you want to ${labels[status] || status} this challan?`)) return;
    try {
      const res = await fetch("/challans/" + id + "/status", {
        method: "PUT", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ status: status })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(window.UI.formatError(data, "Failed"));
      window.UI.notify("Challan " + status, "success");
      loadChallans();
      viewChallan(id);
    } catch (e) {
      window.UI.notify(e.message || "Failed", "error");
    }
  };

  window.reopenChallan = async function (id) {
    if (!confirm("Reopen this challan? Its status returns to what the books imply (draft if never confirmed, otherwise confirmed/partially paid/paid). No stock or money moves.")) return;
    try {
      const res = await fetch("/challans/" + id + "/reopen", { method: "PUT" });
      const data = await res.json();
      if (!res.ok) throw new Error(window.UI.formatError(data, "Failed"));
      window.UI.notify("Challan reopened", "success");
      loadChallans();
      viewChallan(id);
    } catch (e) {
      window.UI.notify(e.message || "Failed", "error");
    }
  };

  window.deleteChallanPayment = async function (payId, challanId) {
    if (!confirm("Archive this payment? Balances and reports stay unchanged.")) return;
    const reason = prompt("Reason for archiving this payment (required, 5+ chars):");
    if (!reason || reason.trim().length < 5) {
      window.UI.notify("A reason of at least 5 characters is required.", "error");
      return;
    }
    try {
      const res = await fetch("/customer-payments/" + payId + "?reason=" + encodeURIComponent(reason.trim()), { method: "DELETE" });
      if (!res.ok) throw new Error("Failed");
      window.UI.notify("Payment archived, balances unchanged", "success");
      loadChallans();
      viewChallan(challanId);
    } catch (e) {
      window.UI.notify(e.message || "Archive failed", "error");
    }
  };

  window.restoreChallanPayment = async function (payId, challanId) {
    const reason = prompt("Reason for restoring this payment (required, 5+ chars):");
    if (!reason || reason.trim().length < 5) {
      window.UI.notify("A reason of at least 5 characters is required.", "error");
      return;
    }
    try {
      const res = await fetch("/customer-payments/" + payId + "/restore?reason=" + encodeURIComponent(reason.trim()), { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error("Failed");
      window.UI.notify(data.detail || (data.status === "not archived"
        ? "That payment was not archived." : "Payment restored."), "success");
      loadChallans();
      // restoring the payment also un-archives the challan, which may drop it
      // out of the visible list - refresh the open detail so it stays accurate
      if (data.challan_also_restored && challanId) viewChallan(challanId);
    } catch (e) {
      window.UI.notify(e.message || "Restore failed", "error");
    }
  };

  window.dispatchChallan = async function (id) {
    try {
      const res = await fetch("/challans/" + id + "/dispatch", { method: "POST",
        headers: {"Content-Type":"application/json"}, body: JSON.stringify({
          dispatch_date: document.getElementById("disp-date").value || null,
          transporter: document.getElementById("disp-transporter").value,
          vehicle_no: document.getElementById("disp-vehicle").value,
        }) });
      const data = await res.json();
      if (!res.ok) throw new Error(window.UI.formatError(data, "Failed"));
      window.UI.notify("Challan dispatched", "success");
      loadChallans();
      viewChallan(id);
    } catch (e) {
      window.UI.notify(e.message || "Failed", "error");
    }
  };

  window.deliverChallan = async function (id) {
    if (!confirm("Mark this challan as delivered?")) return;
    try {
      const res = await fetch("/challans/" + id + "/deliver", { method: "POST",
        headers: {"Content-Type":"application/json"}, body: JSON.stringify({}) });
      const data = await res.json();
      if (!res.ok) throw new Error(window.UI.formatError(data, "Failed"));
      window.UI.notify("Marked delivered", "success");
      loadChallans();
      viewChallan(id);
    } catch (e) {
      window.UI.notify(e.message || "Failed", "error");
    }
  };

  window.deleteChallan = async function (id) {
    if (!confirm("Archive this challan?\n\nIt will be hidden from this list but kept in reports and stock totals for the audit trail.")) return;
    const msg = document.getElementById("challan-msg");
    try {
      const res = await fetch("/challans/" + id, { method: "DELETE" });
      if (!res.ok) throw new Error("Failed");
      msg.textContent = "Challan archived.";
      loadChallans();
    } catch (e) {
      msg.textContent = "Archive failed.";
    }
  };

  window.deleteChallanForever = async function (id, number, total) {
    // Hard delete is only offered for an unpaid draft, which has never been
    // confirmed, so nothing was posted to stock or receivables. The server
    // re-checks every condition and refuses with a reason otherwise.
    const ok = confirm(
      "Permanently DELETE challan " + number + "?\n\n" +
      "Value: " + total + "\n\n" +
      "This cannot be undone and the challan will no longer appear in any " +
      "list or report. The deletion itself is recorded in the audit history.\n\n" +
      "If you only want to hide it, use Archive instead - that is reversible."
    );
    if (!ok) return;
    const msg = document.getElementById("challan-msg");
    try {
      const res = await fetch("/challans/" + id + "/permanent", { method: "DELETE" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(window.UI.formatError(data, "Delete failed"));
      msg.textContent = "Challan " + (data.challan_number || number) +
        " permanently deleted.";
      msg.style.color = "var(--color-danger)";
      loadChallans();
    } catch (e) {
      msg.textContent = e.message || "Delete failed.";
      msg.style.color = "var(--color-danger)";
    }
  };

  window.restoreChallan = async function (id) {
    const msg = document.getElementById("challan-msg");
    try {
      const res = await fetch("/challans/" + id + "/restore", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(window.UI.formatError(data, "Failed"));
      msg.textContent = data.status === "not archived"
        ? "That challan was not archived."
        : "Challan restored.";
      loadChallans();
    } catch (e) {
      msg.textContent = e.message || "Restore failed.";
    }
  };

  let payChallanId = null;
  // null = recording a new receipt; a number = correcting that payment id.
  let editingPaymentId = null;

  function resetPayFormMode() {
    editingPaymentId = null;
    document.getElementById("pay-card-title").childNodes[0].textContent = "Receive Payment — ";
    document.getElementById("pay-submit-btn").textContent = "Save Payment";
  }

  window.cancelPayForm = function () {
    resetPayFormMode();
    document.getElementById("pay-form").reset();
    document.getElementById("pay-msg").textContent = "";
    document.getElementById("challan-pay-card").style.display = "none";
  };

  // Dashboard "+ Receive Payment" shortcut (#/challans?receive=1): a small
  // chooser over the challans that can still take money, so one tap lands on
  // the same Receive Payment form the table button opens. Drafts never list
  // (not receivables yet) and fully paid ones have nothing left to collect.
  window.openReceivePaymentPicker = function () {
    if (isChallanEntry()) return; // payment data never reaches this profile
    const ov = document.getElementById("recvpick-overlay");
    if (!ov) return;
    const s = document.getElementById("recvpick-search");
    if (s) s.value = "";
    window.renderReceivePaymentPicker();
    ov.style.display = "flex";
    if (s) s.focus();
  };
  window.closeReceivePaymentPicker = function () {
    const ov = document.getElementById("recvpick-overlay");
    if (ov) ov.style.display = "none";
  };
  window.renderReceivePaymentPicker = function () {
    const listEl = document.getElementById("recvpick-list");
    const countEl = document.getElementById("recvpick-count");
    if (!listEl) return;
    const q = ((document.getElementById("recvpick-search") || {}).value || "").trim().toLowerCase();
    const cand = (allChallans || []).filter(c =>
      !c.is_archived &&
      String(c.status || "").toLowerCase() !== "draft" &&
      (parseFloat(c.outstanding_amount) || 0) > 0 &&
      (!q || [c.challan_number, c.customer_name, c.status].some(f =>
        String(f == null ? "" : f).toLowerCase().includes(q))));
    if (countEl) {
      countEl.textContent = cand.length
        ? cand.length + " pending challan" + (cand.length === 1 ? "" : "s") + " — pick one:"
        : "";
    }
    if (!cand.length) {
      listEl.innerHTML =
        "<p style='font-size:13px; color:var(--color-text-muted); margin:6px 0 0;'>" +
        "No pending challans match. Confirmed challans that still owe money appear here.</p>";
      return;
    }
    listEl.innerHTML = cand.map(c =>
      `<div style="display:flex; justify-content:space-between; align-items:center; gap:10px; padding:8px 10px; border:1px solid var(--color-border); border-radius:8px; margin-bottom:6px;">` +
        `<div style="min-width:0;">` +
          `<div style="font-weight:600; font-size:13px;">${esc(c.challan_number || ("#" + c.id))}` +
            ` <span style="font-weight:400; color:var(--color-text-muted);">· ${window.UI.dateWithTime(c.challan_date, c.created_at)}</span></div>` +
          `<div style="font-size:12px; color:var(--color-text-muted); white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${esc(c.customer_name || "—")}</div>` +
        `</div>` +
        `<div style="display:flex; align-items:center; gap:10px; flex-shrink:0;">` +
          `<strong style="font-size:13px;">${window.UI.money(c.outstanding_amount)}</strong>` +
          `<button class="btn btn-sm btn-primary" onclick="closeReceivePaymentPicker(); openPaymentForm(${c.id});">₹ Receive</button>` +
        `</div>` +
      `</div>`).join("");
  };

  window.openPaymentForm = async function (id) {
    const msg = document.getElementById("pay-msg");
    try {
      const d = await window.UI.api("/challans/" + id);
      const st = String(d.status || "").toLowerCase();
      if (st === "draft") {
        window.UI.infoDialog("Payment unavailable",
          "This challan is still a draft. Confirm it first — a draft is not yet a receivable, so no payment can be recorded against it.");
        return;
      }
      const outstanding = parseFloat(d.outstanding_amount) || 0;
      if (outstanding <= 0) {
        window.UI.infoDialog("Payment unavailable",
          "Challan " + (d.challan_number || "") + " is fully paid. There is nothing left to collect.");
        return;
      }
      payChallanId = id;
      resetPayFormMode();
      document.getElementById("pay-challan-no").textContent = d.challan_number || ("#" + id);
      const payDateText = window.UI.fmtDay ? window.UI.fmtDay(d.challan_date) : (d.challan_date || "");
      document.getElementById("pay-challan-info").innerHTML =
        `<strong style="font-size:16px; color:var(--color-text);">${esc(d.customer_name || "—")} · Challan date ${esc(payDateText)}</strong><br>` +
        `<span>Total ₹ ${d.total_price || 0} | Paid ₹ ${d.paid_amount || 0} | Outstanding ₹ ${d.outstanding_amount || 0}</span>`;
      document.getElementById("pay-amount").value = "";
      document.getElementById("pay-amount").max = d.outstanding_amount;
      document.getElementById("pay-date").valueAsDate = new Date();
      msg.textContent = "";
      document.getElementById("challan-pay-card").style.display = "block";
      document.getElementById("challan-pay-card").scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (e) {
      document.getElementById("challan-msg").textContent = "Could not load challan: " + (e.message || e);
    }
  };

  // Correct a receipt in place: amount, date, mode, ref and notes are
  // editable; the old amount is reversed out of the challan and customer
  // balances by the server. Archived rows stay restore-only.
  window.editChallanPayment = async function (payId, challanId) {
    const msg = document.getElementById("pay-msg");
    try {
      const d = await window.UI.api("/challans/" + challanId);
      const pays = await window.UI.api("/payments/challan/" + challanId) || [];
      const p = pays.find(x => String(x.id) === String(payId));
      if (!p) { window.UI.notify("Payment not found. Reload and try again.", "error"); return; }
      payChallanId = challanId;
      editingPaymentId = payId;
      document.getElementById("pay-card-title").childNodes[0].textContent = "Correct Payment — ";
      document.getElementById("pay-submit-btn").textContent = "Save Changes";
      document.getElementById("pay-challan-no").textContent = d.challan_number || ("#" + challanId);
      const headroom = (parseFloat(d.outstanding_amount) || 0) + (parseFloat(p.amount) || 0);
      document.getElementById("pay-challan-info").innerHTML =
        `<strong style="font-size:16px; color:var(--color-text);">${esc(d.customer_name || "—")} · correcting receipt of ₹ ${p.amount || 0}</strong><br>` +
        `<span>Total ₹ ${d.total_price || 0} | Outstanding ₹ ${d.outstanding_amount || 0} | Headroom ₹ ${headroom.toFixed(2)}</span>`;
      document.getElementById("pay-amount").value = p.amount;
      document.getElementById("pay-amount").max = headroom;
      const pd = p.payment_date ? new Date(p.payment_date) : new Date();
      document.getElementById("pay-date").value = pd.getFullYear() + "-" +
        String(pd.getMonth() + 1).padStart(2, "0") + "-" + String(pd.getDate()).padStart(2, "0");
      document.getElementById("pay-mode").value = p.payment_mode || "cash";
      document.getElementById("pay-ref").value = p.transaction_ref || "";
      document.getElementById("pay-notes").value = p.notes || "";
      msg.textContent = "";
      document.getElementById("challan-pay-card").style.display = "block";
      document.getElementById("challan-pay-card").scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (e) {
      msg.textContent = (e.message || "Could not load payment.");
      msg.style.color = "var(--color-danger)";
    }
  };

  window.savePayment = async function (event) {
    if (event) event.preventDefault();
    const __release = window.UI.submitGuard(event);
    if (!__release) return;
    const msg = document.getElementById("pay-msg");
    if (editingPaymentId != null) {
      try {
        const res = await fetch("/customer-payments/" + editingPaymentId, { method: "PUT",
          headers: {"Content-Type":"application/json"}, body: JSON.stringify({
            amount: parseFloat(document.getElementById("pay-amount").value) || 0,
            payment_date: document.getElementById("pay-date").value,
            payment_mode: document.getElementById("pay-mode").value,
            transaction_ref: document.getElementById("pay-ref").value,
            notes: document.getElementById("pay-notes").value,
          }) });
        const data = await res.json();
        if (!res.ok) throw new Error(window.UI.formatError(data, "Failed"));
        msg.textContent = "Payment corrected to ₹ " + (data.amount || "") + ". Outstanding: ₹ " + (data.outstanding_after != null ? data.outstanding_after : "0");
        msg.style.color = "var(--color-success)";
        const doneId = payChallanId;
        resetPayFormMode();
        document.getElementById("pay-form").reset();
        document.getElementById("challan-pay-card").style.display = "none";
        loadChallans();
        if (doneId) viewChallan(doneId);
        __release();
      } catch (e) {
        msg.textContent = (e.message || "Error");
        msg.style.color = "var(--color-danger)";
        __release();
      }
      return;
    }
    const payload = {
      challan_id: payChallanId,
      amount: parseFloat(document.getElementById("pay-amount").value) || 0,
      payment_date: document.getElementById("pay-date").value,
      payment_mode: document.getElementById("pay-mode").value,
      transaction_ref: document.getElementById("pay-ref").value,
      notes: document.getElementById("pay-notes").value,
    };
    try {
      const res = await fetch("/customer-payments", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload) });
      const data = await res.json();
      if (!res.ok) throw new Error(window.UI.formatError(data, "Failed"));
      msg.textContent = "Payment of ₹ " + (data.amount || "") + " recorded. Outstanding: ₹ " + (data.outstanding_after != null ? data.outstanding_after : "0");
      msg.style.color = "var(--color-success)";
      document.getElementById("pay-form").reset();
      document.getElementById("challan-pay-card").style.display = "none";
      loadChallans();
      __release();
    } catch (e) {
      msg.textContent = (e.message || "Error");
      msg.style.color = "var(--color-danger)";
      __release();
    }
  };

  // Published on window: the "Show archived" checkbox calls loadChallans()
  // from an inline onchange, and inline handlers are evaluated in the global
  // scope, where an IIFE-local function is not visible (ReferenceError).
  window.loadChallans = loadChallans;

  restoreChallanFilters();
  loadCustomers();
  loadProducts();
  if (window.UI.applySearchDeepLink) window.UI.applySearchDeepLink("challan-search");
  // Searchable dropdown on the table filter: click the empty box to see
  // every challan number, customer and status, type to narrow, pick to
  // filter. The list mirrors everything the text search matches below, so a
  // dropdown pick always filters the same rows manual typing would.
  if (window.UI.searchSuggest) {
    window.UI.searchSuggest(document.getElementById("challan-search"), () => {
      const out = new Set();
      allChallans.forEach((c) => {
        if (c.challan_number) out.add(String(c.challan_number));
        if (c.customer_name) out.add(String(c.customer_name));
        if (c.status) out.add(String(c.status).toLowerCase());
      });
      return Array.from(out);
    });
  }
  const firstChallansLoad = loadChallans();
  if (window.location.hash.includes("new=1")) window.openNewChallanForm();
  // Global-search direct open: #/challans?challan=<id>&payment=<receipt-id>.
  (function () {
    const h = window.location.hash || "";
    const pay = (h.match(/[?&]payment=(\d+)/) || [])[1];
    const ch = (h.match(/[?&]challan=(\d+)/) || [])[1];
    if (pay && ch) window.viewChallan(parseInt(ch, 10), parseInt(pay, 10));
  })();
  // Dashboard "+ Receive Payment" shortcut: open the pending-challan
  // chooser once that same first load has its rows (no extra fetch).
  if (window.location.hash.includes("receive=1") && !isChallanEntry()) {
    firstChallansLoad.then(() => { try { window.openReceivePaymentPicker(); } catch (e) {} });
  }

  /* ---------- Sales Return flow ---------- */
  window.openReturnForm = async function (challanId, totalQty, outstanding) {
    const overlay = document.getElementById("ret-return-overlay");
    if (!overlay) return;
    overlay.style.display = "flex";
    document.getElementById("ret-challan-no").textContent = "#" + challanId;
    document.getElementById("ret-info").textContent =
      "Total packets: " + totalQty + "  ·  Balance due: ₹" + (outstanding || 0).toFixed(2) +
      "  ·  Max return: " + totalQty + " packets";
    document.getElementById("ret-date").value = new Date().toISOString().slice(0, 10);
    document.getElementById("ret-reason").value = "";
    document.getElementById("ret-credit").textContent = "";
    document.getElementById("ret-msg").textContent = "";
    document.getElementById("ret-challan-id").value = challanId;
    document.getElementById("ret-form").dataset.challanId = challanId;
    document.getElementById("ret-form").dataset.totalQty = totalQty;
    document.getElementById("ret-form").dataset.outstanding = outstanding;

    // Fetch challan items to build per-product return lines
    try {
      const d = await window.UI.api("/challans/" + challanId);
      const items = (d.items || []).map(it => ({
        product_id: it.product_id,
        packaging_size_id: it.packaging_size_id,
        product_name: it.product_name || "Product",
        size_name: it.size_name || "",
        challan_qty: parseFloat(it.quantity || 0),
        rate_per_kg: parseFloat(it.rate_per_kg || 0),
        weight: parseFloat(it.weight || 0),
        amount: parseFloat(it.amount || 0),
      }));
      const body = document.getElementById("ret-items-body");
      body.innerHTML = items.map(it => {
        const perPktRate = (it.weight && it.weight > 0) ? it.rate_per_kg * (it.weight / it.challan_qty) : 0;
        return `<tr>
          <td style="padding:6px 8px;">${esc(it.product_name)}</td>
          <td style="padding:6px 8px;">${esc(it.size_name)}</td>
          <td style="text-align:right;padding:6px 8px;">${it.challan_qty.toFixed(0)}</td>
          <td style="text-align:right;padding:6px 8px;"><input type="number" step="1" min="0" max="${it.challan_qty}" value="0" data-pid="${it.product_id}" data-psid="${it.packaging_size_id}" data-cqty="${it.challan_qty}" data-rate="${perPktRate.toFixed(4)}" data-weight="${it.weight}" oninput="calcRetLine(this)" style="width:80px;" /></td>
          <td style="text-align:right;padding:6px 8px;" class="ret-line-amt" data-pid="${it.product_id}">₹0.00</td>
        </tr>`;
      }).join("");
      calcRetTotal();
    } catch (e) {
      document.getElementById("ret-msg").textContent = "Could not load challan items: " + (e.message || e);
    }
  };

  window.calcRetLine = function (input) {
    const row = input.closest("tr");
    if (!row) return;
    const qty = parseFloat(input.value) || 0;
    const rate = parseFloat(input.dataset.rate || "0");
    const amt = qty * rate;
    const amtCell = row.querySelector(".ret-line-amt[data-pid='" + input.dataset.pid + "']");
    if (amtCell) amtCell.textContent = "₹" + amt.toFixed(2);
    calcRetTotal();
  };

  window.calcRetTotal = function () {
    let totalAmt = 0;
    document.querySelectorAll(".ret-line-amt").forEach(el => {
      const t = el.textContent.replace("₹", "").replace(/,/g, "");
      totalAmt += parseFloat(t) || 0;
    });
    document.getElementById("ret-credit").textContent = "Credit to customer: ₹" + totalAmt.toFixed(2);
  };

  window.closeReturnForm = function () {
    document.getElementById("ret-return-overlay").style.display = "none";
  };

  window.saveReturn = async function (e) {
    e.preventDefault();
    const form = document.getElementById("ret-form");
    const challanId = parseInt(form.dataset.challanId || "0");
    const date = document.getElementById("ret-date").value;
    const reason = document.getElementById("ret-reason").value || "";
    const msgEl = document.getElementById("ret-msg");
    const creditEl = document.getElementById("ret-credit");
    if (!challanId || !date) { msgEl.textContent = "Fill date."; return; }

    // Build per-product items from the table inputs
    const items = [];
    let totalQty = 0;
    document.querySelectorAll("#ret-items-body input[type=number]").forEach(input => {
      const qty = parseFloat(input.value) || 0;
      if (qty <= 0) return;
      items.push({
        product_id: parseInt(input.dataset.pid || "0"),
        packaging_size_id: input.dataset.psid ? parseInt(input.dataset.psid) : null,
        quantity: qty,
        weight: parseFloat(input.dataset.weight || "0") * (qty / parseFloat(input.dataset.cqty || "1")),
        rate_per_kg: parseFloat(input.dataset.rate || "0"),
      });
      totalQty += qty;
    });
    if (items.length === 0) { msgEl.textContent = "Enter return qty for at least one product."; return; }
    try {
      const data = await window.UI.api("/sales-returns", {
        method: "POST",
        body: { challan_id: challanId, return_date: date, reason: reason, items: items }
      });
      const amt = parseFloat(data.amount_returned || 0);
      creditEl.textContent = "Credit to customer: ₹" + amt.toFixed(2) +
        "  ·  New outstanding: ₹" + (parseFloat(form.dataset.outstanding || 0) - amt).toFixed(2);
      // Now confirm the return (reverse stock + reduce receivable)
      const conf = await window.UI.api("/sales-returns/" + data.id + "/confirm", { method: "POST" });
      closeReturnForm();
      // Refresh the challan list/detail so returned qty and net outstanding show
      if (typeof loadChallans === "function") loadChallans();
      if (typeof viewChallan === "function") viewChallan(challanId);
      window.UI.notify && window.UI.notify("Return confirmed: " + totalQty + " packets reversed, receivable reduced.", "success", 5000);
    } catch (err) {
      msgEl.textContent = err.message || "Return failed.";
    }
  };
})();
