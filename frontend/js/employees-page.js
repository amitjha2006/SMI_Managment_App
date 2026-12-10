
(function(){
  let editingEmployeeId = null;
  let allEmployees = [];
  let empSort = { key: null, dir: 1 };
  let empShowArchived = false;

  window.setEmpSort = function (key) {
    if (empSort.key === key) empSort.dir = empSort.dir === 1 ? -1 : 1;
    else { empSort.key = key; empSort.dir = 1; }
    window.filterEmployees();
  };

  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function renderEmployeeTable(list) {
    const container = document.getElementById("emp-table");
    if (!container) return;
    const showArchived = empShowArchived;
    const filtered = (list || []).filter(e => showArchived || !e.is_archived);
    const sorted = (window.UI.sortRows ? window.UI.sortRows(filtered, empSort.key, empSort.dir) : filtered);
    const arrow = k => (window.UI.sortArrow ? window.UI.sortArrow(empSort, k) : "");
    const th = (k, label) => `<th onclick="setEmpSort('${k}')" style="cursor:pointer; user-select:none;" title="Sort by ${label}">${label}${arrow(k)}</th>`;
    const edOff = window.App && window.App.isEditorModeOn && !window.App.isEditorModeOn();
    const disabled = edOff ? " disabled" : "";
    const editTip = edOff ? "Switch Editor Mode on to edit this employee" : "Edit employee";
    const delTip = edOff ? "Switch Editor Mode on to archive this employee" : "Archive employee";
    const restTip = edOff ? "Switch Editor Mode on to restore this employee" : "Restore employee";
    if (!sorted || !sorted.length) {
      container.innerHTML = "<div class='table-wrap'><table><thead><tr><th></th><th>Name</th><th>Phone</th><th>Type</th><th>Status</th><th>Actions</th></tr></thead><tbody><tr><td colspan='6'>No employees found.</td></tr></tbody></table></div>";
    } else {
      let html = `<div class='table-wrap'><table><thead><tr><th></th>${th("name", "Name")}${th("designation", "Designation")}${th("department", "Department")}${th("phone", "Phone")}${th("employee_type", "Type")}${th("status", "Status")}<th>Actions</th></tr></thead><tbody>`;
      sorted.forEach(e => {
        const archivedCls = e.is_archived ? "row-archived" : "";
        html += `<tr class="${archivedCls}">` +
          `<td><button class="btn btn-sm btn-secondary" onclick="toggleEmpDetail(${e.id}, this)" title="Show more details">+</button></td>` +
          `<td>${window.UI.archivedText(e.name || "", e.is_archived)}</td>` +
          `<td>${esc(e.designation || "—")}</td>` +
          `<td>${esc(e.department || "—")}</td>` +
          `<td>${esc(e.phone || "—")}</td>` +
          `<td>${esc((e.employee_type || "").replace("_", " "))}</td>` +
          `<td>${esc(e.status || "—")}</td>` +
          `<td><span class="row-actions"><button class="btn btn-sm btn-info" onclick="viewEmployee(${e.id})">View</button><button class="btn btn-sm btn-warn" onclick="editEmployee(${e.id})"${disabled} title="${editTip}">Edit</button>${e.is_archived ? `<button class="btn btn-sm btn-restore" onclick="restoreEmployee(${e.id})"${disabled} title="${restTip}">Restore</button>` : `<button class="btn btn-sm btn-danger" onclick="deleteEmployee(${e.id})"${disabled} title="${delTip}">Archive</button>`}</span></td>` +
          "</tr>";
        html += `<tr id="emp-detail-${e.id}" style="display:none; background:#f5f8fc;"><td></td><td colspan="7">${empDetailGrid(e)}</td></tr>`;
      });
      html += "</tbody></table></div>";
      container.innerHTML = html;
    }
    const count = document.getElementById("emp-count");
    if (count) count.textContent = "Showing " + (list || []).length + " of " + allEmployees.length + " employees";
  }

  function empDetailGrid(e) {
    const row = (k, v) => "<span style='color:var(--color-text-muted);'>" + k + "</span><span>" + esc(v == null || v === "" ? "—" : v) + "</span>";
    return "<div style='display:grid; grid-template-columns: 130px 1fr 130px 1fr; gap:4px 12px; padding:8px 0; font-size:13px;'>" +
      row("Employee ID", e.employee_id) + row("Designation", e.designation) +
      row("Department", e.department) + row("Email", e.email) +
      row("Address", e.address) + row("Salary", window.UI.money(e.salary != null ? e.salary : "0")) +
      row("Joined", window.UI.dateWithTime(e.joining_date, e.created_at)) +
      row("Bank A/c", e.bank_account_no) + row("IFSC", e.ifsc_code) +
      row("PAN", e.pan_no) + row("Aadhaar", e.aadhaar_no) +
      row("Emergency", e.emergency_name) + row("Emg. Contact", e.emergency_contact) +
      "</div>";
  }

  window.toggleEmpDetail = function (id, btn) {
    const detailRow = document.getElementById("emp-detail-" + id);
    if (!detailRow) return;
    const open = detailRow.style.display !== "none";
    detailRow.style.display = open ? "none" : "table-row";
    if (btn) btn.textContent = open ? "+" : "−";
  };

  window.resetEmployeeFilters = function () {
    document.getElementById("emp-search").value = "";
    window.filterEmployees();
  };

  window.filterEmployees = function () {
    const q = (document.getElementById("emp-search").value || "").trim().toLowerCase();
    const list = empShowArchived ? allEmployees : allEmployees.filter(e => !e.is_archived);
    if (!q) { renderEmployeeTable(list); return; }
    const filtered = list.filter(e => [e.name, e.designation, e.department, e.phone, e.email, e.employee_type, e.status, e.employee_id]
      .map(v => String(v == null ? "" : v).toLowerCase()).some(v => v.includes(q)));
    renderEmployeeTable(filtered);
  };

  async function loadEmployees() {
    try {
      const data = await window.UI.api("/employees");
      allEmployees = data || [];
      const q = document.getElementById("emp-search");
      if (q && q.value) { window.filterEmployees(); } else { renderEmployeeTable(allEmployees); }
    } catch (e) {
      console.error("Employees", e);
      document.getElementById("emp-table").innerHTML = "<p>Failed to load.</p>";
    }
  }

  function fillForm(d) {
    document.getElementById("emp-id").value = d.employee_id || "";
    document.getElementById("emp-id").disabled = !!editingEmployeeId;
    document.getElementById("emp-name").value = d.name || "";
    document.getElementById("emp-phone").value = d.phone || "";
    document.getElementById("emp-email").value = d.email || "";
    document.getElementById("emp-type").value = d.employee_type || "full_time";
    document.getElementById("emp-designation").value = d.designation || "";
    document.getElementById("emp-department").value = d.department || "";
    document.getElementById("emp-join").value = d.joining_date ? new Date(d.joining_date).toISOString().slice(0, 10) : "";
    document.getElementById("emp-salary").value = (d.salary != null ? d.salary : 0);
    document.getElementById("emp-addr").value = d.address || "";
    document.getElementById("emp-acc").value = d.bank_account_no || "";
    document.getElementById("emp-ifsc").value = d.ifsc_code || "";
    document.getElementById("emp-pan").value = d.pan_no || "";
    document.getElementById("emp-aadhaar").value = d.aadhaar_no || "";
    document.getElementById("emp-status").value = d.status || "active";
    document.getElementById("emp-emg").value = d.emergency_contact || "";
    document.getElementById("emp-emgname").value = d.emergency_name || "";
    document.getElementById("emp-notes").value = d.notes || "";
  }

  window.openNewEmployeeForm = function () {
    editingEmployeeId = null;
    document.getElementById("new-emp-form").reset();
    document.getElementById("emp-id").disabled = false;
    document.getElementById("emp-form-title").textContent = "New Employee";
    document.getElementById("emp-save-btn").textContent = "Save";
    document.getElementById("emp-msg").textContent = "";
    document.getElementById("emp-form").style.display = "block";
    document.getElementById("emp-id").disabled = false;
    document.getElementById("emp-name").focus();
  };

  window.cancelEmployeeForm = function () {
    editingEmployeeId = null;
    document.getElementById("new-emp-form").reset();
    document.getElementById("emp-save-btn").textContent = "Save";
    document.getElementById("emp-form-title").textContent = "New Employee";
    document.getElementById("emp-msg").textContent = "";
    document.getElementById("emp-form").style.display = "none";
  };

  window.saveEmployee = async function (event) {
    if (event) event.preventDefault();
    const __release = window.UI.submitGuard(event);
    if (!__release) return;
    window.UI.clearFieldErrors(document.getElementById("new-emp-form"));
    const EMP_FIELDS = { name: "emp-name", phone: "emp-phone", email: "emp-email", employee_type: "emp-type", joining_date: "emp-join", salary: "emp-salary", address: "emp-addr", bank_account_no: "emp-acc", ifsc_code: "emp-ifsc", pan_no: "emp-pan", aadhaar_no: "emp-aadhaar", status: "emp-status", emergency_contact: "emp-emg", emergency_name: "emp-emgname", notes: "emp-notes" };
    let __detail = null;
    const msg = document.getElementById("emp-msg");
    const payload = {
      employee_id: document.getElementById("emp-id").value,
      name: document.getElementById("emp-name").value,
      phone: document.getElementById("emp-phone").value,
      email: document.getElementById("emp-email").value,
      employee_type: document.getElementById("emp-type").value,
      designation: document.getElementById("emp-designation").value || null,
      department: document.getElementById("emp-department").value || null,
      joining_date: document.getElementById("emp-join").value,
      salary: parseFloat(document.getElementById("emp-salary").value) || 0,
      address: document.getElementById("emp-addr").value,
      bank_account_no: document.getElementById("emp-acc").value,
      ifsc_code: document.getElementById("emp-ifsc").value,
      pan_no: document.getElementById("emp-pan").value,
      aadhaar_no: document.getElementById("emp-aadhaar").value,
      status: document.getElementById("emp-status").value,
      emergency_contact: document.getElementById("emp-emg").value,
      emergency_name: document.getElementById("emp-emgname").value,
      notes: document.getElementById("emp-notes").value,
    };
    // If no employee ID entered, confirm before auto-generating.
    if (!payload.employee_id) {
      const proceed = confirm("No employee ID entered. The system will auto-generate one.\n\nContinue anyway?");
      if (!proceed) { __release(); return; }
    }
    try {
      let res;
      if (editingEmployeeId == null) {
        res = await fetch("/employees", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload) });
      } else {
        res = await fetch("/employees/" + editingEmployeeId, { method: "PUT", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload) });
      }
      const data = await res.json();
      if (!res.ok) { __detail = data.detail; throw new Error(window.UI.formatError(data, "Failed")); }
      msg.textContent = editingEmployeeId == null ? "Employee saved (" + (data.employee_id || "") + ")." : "Employee updated.";
      msg.style.color = "var(--color-success)";
      cancelEmployeeForm();
      document.getElementById("emp-form").style.display = "none";
      loadEmployees();
      __release();
    } catch (e) {
      if (!window.UI.fieldError(document.getElementById("new-emp-form"), __detail, EMP_FIELDS)) {
        msg.textContent = (e.message || "Error");
      } else {
        msg.textContent = "Please fix the highlighted fields.";
      }
      msg.style.color = "var(--color-danger)";
      __release();
    }
  };

  window.viewEmployee = async function (id) {
    const card = document.getElementById("emp-detail-card");
    const body = document.getElementById("emp-detail-body");
    try {
      const d = await window.UI.api("/employees/" + id);
      body.innerHTML =
        "<div style='display:grid; grid-template-columns: 160px 1fr; gap:4px 12px;'>" +
        "<strong>ID</strong><span>" + esc(d.id) + " (" + esc(d.employee_id || "") + ")</span>" +
        "<strong>Name</strong><span>" + esc(d.name) + "</span>" +
        "<strong>Phone</strong><span>" + esc(d.phone || "—") + "</span>" +
        "<strong>Email</strong><span>" + esc(d.email || "—") + "</span>" +
        "<strong>Type</strong><span>" + esc((d.employee_type || "").replace("_", " ")) + "</span>" +
        "<strong>Designation</strong><span>" + esc(d.designation || "—") + "</span>" +
        "<strong>Department</strong><span>" + esc(d.department || "—") + "</span>" +
        "<strong>Status</strong><span>" + esc(d.status || "—") + "</span>" +
        "<strong>Joined</strong><span>" + window.UI.dateWithTime(d.joining_date, d.created_at) + "</span>" +
        "<strong>Salary</strong><span>" + window.UI.money(d.salary != null ? d.salary : "0") + "</span>" +
        "<strong>Address</strong><span>" + esc(d.address || "—") + "</span>" +
        "<strong>Bank A/c</strong><span>" + esc(d.bank_account_no || "—") + "</span>" +
        "<strong>IFSC</strong><span>" + esc(d.ifsc_code || "—") + "</span>" +
        "<strong>PAN</strong><span>" + esc(d.pan_no || "—") + "</span>" +
        "<strong>Aadhaar</strong><span>" + esc(d.aadhaar_no || "—") + "</span>" +
        "</div>";
      card.style.display = "block";
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (e) {
      body.innerHTML = "<p style='color:var(--color-danger)'>Could not load details: " + esc(e.message || e) + "</p>";
      card.style.display = "block";
    }
  };

  window.editEmployee = async function (id) {
    if (window.App && window.App.isEditorModeOn && !window.App.isEditorModeOn()) {
      window.UI.infoDialog("Editor Mode is off",
        "Switch Editor Mode on (header, next to Refresh) before editing this employee.");
      return;
    }
    const msg = document.getElementById("emp-msg");
    try {
      const d = await window.UI.api("/employees/" + id);
      editingEmployeeId = id;
      fillForm(d);
      document.getElementById("emp-form-title").textContent = "Edit Employee #" + id;
      document.getElementById("emp-save-btn").textContent = "Update";
      msg.textContent = "Editing employee ID: " + id + " — all saved details loaded below.";
      msg.style.color = "var(--color-primary)";
      document.getElementById("emp-form").style.display = "block";
    document.getElementById("emp-name").focus();
      document.getElementById("emp-detail-card").style.display = "none";
    } catch (e) {
      msg.textContent = "Could not load details: " + (e.message || e);
      msg.style.color = "var(--color-danger)";
    }
  };

  window.deleteEmployee = async function (id) {
    if (window.App && window.App.isEditorModeOn && !window.App.isEditorModeOn()) {
      window.UI.infoDialog("Editor Mode is off",
        "Switch Editor Mode on (header, next to Refresh) before archiving this employee.");
      return;
    }
    if (!confirm("Archive this employee?")) return;
    const msg = document.getElementById("emp-msg");
    try {
      const res = await fetch("/employees/" + id, { method: "DELETE" });
      if (!res.ok) throw new Error("Failed");
      msg.textContent = "Employee archived.";
      msg.style.color = "var(--color-success)";
      loadEmployees();
    } catch (e) {
      msg.textContent = "Delete failed.";
      msg.style.color = "var(--color-danger)";
    }
  };

  window.restoreEmployee = async function (id) {
    if (window.App && window.App.isEditorModeOn && !window.App.isEditorModeOn()) {
      window.UI.infoDialog("Editor Mode is off",
        "Switch Editor Mode on (header, next to Refresh) before restoring this employee.");
      return;
    }
    if (!confirm("Restore this employee?")) return;
    const msg = document.getElementById("emp-msg");
    try {
      const res = await fetch("/employees/" + id + "/restore", { method: "POST" });
      if (!res.ok) throw new Error("Failed");
      msg.textContent = "Employee restored.";
      msg.style.color = "var(--color-success)";
      loadEmployees();
    } catch (e) {
      msg.textContent = "Restore failed.";
      msg.style.color = "var(--color-danger)";
    }
  };

  // Alias for the global Refresh button in the top header.
  window.loadEmployees = loadEmployees;

  loadEmployees();
  // Searchable dropdown on the table filter (click empty box → everything
  // the text search matches: names, phones and employee types).
  if (window.UI.searchSuggest) {
    window.UI.searchSuggest(document.getElementById("emp-search"), () => {
      const out = new Set();
      allEmployees.forEach((e) => {
        if (e.name) out.add(String(e.name));
        if (e.phone) out.add(String(e.phone));
        if (e.employee_type) out.add(String(e.employee_type));
      });
      return Array.from(out);
    });
  }

  // --- Employee Holidays ---
  let allHolidays = [];

  function canManageEmpHolidays() {
    try {
      const me = window.Auth ? window.Auth.getUser() : null;
      const role = String((me && me.role) || "");
      return role === "admin" || role === "hr";
    } catch (e) { return false; }
  }

  async function loadEmpDropdown() {
    try {
      const emps = await window.UI.api("/employees");
      const sel = document.getElementById("eh-emp");
      if (!sel) return;
      sel.innerHTML = '<option value="">Select employee</option>' +
        emps.map(e => `<option value="${e.id}">${e.name}</option>`).join("");
    } catch (e) { console.error("Load employees", e); }
  }

  async function loadHolidayDropdown() {
    try {
      allHolidays = await window.UI.api("/holidays");
      const sel = document.getElementById("eh-holiday");
      if (!sel) return;
      sel.innerHTML = allHolidays.map(h => `<option value="${h.id}">${window.UI.fmtDay(h.date)} - ${h.name}</option>`).join("");
    } catch (e) { console.error("Load holidays", e); }
  }

  async function loadEmpHolidays() {
    const empId = document.getElementById("eh-emp").value;
    const ehRows = document.getElementById("eh-rows");
    const ehMsg = document.getElementById("eh-msg");
    if (!empId || !ehRows) return;
    try {
      const ehs = await window.UI.api(`/employee-holidays?employee_id=${empId}`);
      ehRows.innerHTML = ehs.length
        ? ehs.map(eh => `<tr>
            <td>${window.UI.fmtDay(eh.holiday.date)}</td>
            <td>${esc(eh.holiday.name)}</td>
            <td>${esc(eh.notes || "—")}</td>
            <td><button class="btn btn-sm btn-danger" onclick="deleteEmpHoliday(${eh.id})">Remove</button></td>
          </tr>`).join("")
        : `<tr><td colspan="4" style="color:var(--color-text-muted);">No holidays assigned.</td></tr>`;
      ehMsg.textContent = "";
    } catch (e) { ehMsg.textContent = e.message || "Could not load assignments"; ehMsg.style.color = "var(--color-danger)"; }
  }

  window.assignHolidayToEmp = async function () {
    const empId = document.getElementById("eh-emp").value;
    const sel = document.getElementById("eh-holiday");
    const holIds = Array.from(sel.selectedOptions).map(o => parseInt(o.value));
    const msg = document.getElementById("eh-msg");
    if (!empId || !holIds.length) { msg.textContent = "Select employee and at least one holiday."; msg.style.color = "var(--color-danger)"; return; }
    try {
      for (const holId of holIds) {
        await window.UI.api("/employee-holidays", {
          method: "POST",
          body: { employee_id: parseInt(empId), holiday_id: holId },
        });
      }
      msg.textContent = holIds.length === 1 ? "Holiday assigned." : `${holIds.length} holidays assigned.`;
      msg.style.color = "var(--color-success)";
      sel.selectedIndex = -1;
      await loadEmpHolidays();
    } catch (e) { msg.textContent = e.message || "Failed to assign."; msg.style.color = "var(--color-danger)"; }
  };

  window.deleteEmpHoliday = async function (ehId) {
    if (!confirm("Remove this holiday assignment?")) return;
    try {
      await window.UI.api(`/employee-holidays/${ehId}`, { method: "DELETE" });
      await loadEmpHolidays();
    } catch (e) { msg.textContent = e.message || "Failed to remove."; msg.style.color = "var(--color-danger)"; }
  };

  // Load employee dropdown on page load
  loadEmpDropdown();
  loadHolidayDropdown();

  // Show/hide assign-holiday card based on role
  const ehCard = document.getElementById("eh-card");
  if (ehCard) {
    if (canManageEmpHolidays()) {
      ehCard.style.display = "";
    } else {
      ehCard.style.display = "none";
    }
  }
})();
