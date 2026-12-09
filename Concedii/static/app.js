(() => {
  const leaveTypes = [
    { key: 'CO', label: 'Odihnă (CO)', short: 'CO', color: '#8eaadb' },
    { key: 'CM', label: 'Medical (CM)', short: 'CM', color: '#d5a6bd' },
    { key: 'CFP', label: 'Fără plată (CFP)', short: 'CFP', color: '#ffe599' },
    { key: 'REMOTE', label: 'Remote', short: 'Remote', color: '#b6d7a8' },
    { key: 'ALTELE', label: 'Altele', short: 'Altele', color: '#dd7e6b' },
  ];
  const months = ['ianuarie', 'februarie', 'martie', 'aprilie', 'mai', 'iunie', 'iulie', 'august', 'septembrie', 'octombrie', 'noiembrie', 'decembrie'];
  const weekdays = ['Lu', 'Ma', 'Mi', 'Jo', 'Vi', 'Sâ', 'Du'];
  const now = new Date();
  const years = [...new Set([2026, now.getFullYear() - 1, now.getFullYear(), now.getFullYear() + 1, now.getFullYear() + 2, now.getFullYear() + 3, now.getFullYear() + 4])].sort((a, b) => a - b);
  const isAdmin = true;
  const state = { entries: [], pdfSelected: new Set(), openingYear: now.getFullYear() + 1, opening: null, year: now.getFullYear(), month: now.getMonth() + 1, reportYear: now.getFullYear(), reportMonth: now.getMonth() + 1, view: 'dashboard', employees: [], events: [], blockedDates: [], teams: [], requests: [], toastTimer: null };

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const number = new Intl.NumberFormat('ro-RO', { maximumFractionDigits: 2 });

  function fmt(value) { return number.format(Number(value || 0)); }
  function initials(name) {
    return String(name).trim().split(/\s+/).slice(0, 2).map(part => part[0] || '').join('').toLocaleUpperCase('ro-RO');
  }
  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
  }
  function isoDate(year, month, day) {
    return `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
  }
  function showToast(message, isError = false) {
    const toast = $('#toast');
    toast.textContent = message;
    toast.classList.toggle('error', isError);
    toast.classList.add('visible');
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => toast.classList.remove('visible'), 3800);
  }
  async function api(url, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    const headers = { ...(options.headers || {}) };
    if (options.body && typeof options.body !== 'string') {
      headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(options.body);
    }
    const response = await fetch(url, { ...options, method, headers, credentials: 'same-origin' });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(payload.error || 'A apărut o eroare.');
      error.payload = payload;
      throw error;
    }
    return payload;
  }
  function fillYears() {
    ['#year-select', '#calendar-year', '#employee-year', '#employee-form-year', '#report-year', '#opening-year', '#import-year', '#entries-year', '#pdf-year'].forEach(selector => {
      const select = $(selector);
      if (!select) return;
      select.innerHTML = years.map(year => `<option value="${year}">${year}</option>`).join('');
      const selected = selector === '#report-year' ? state.reportYear : selector === '#opening-year' ? state.openingYear : selector === '#import-year' ? now.getFullYear() : state.year;
      select.value = String(selected);
    });
  }
  function fillMonths() {
    const select = $('#report-month');
    select.innerHTML = months.map((month, index) => `<option value="${index + 1}">${month[0].toLocaleUpperCase('ro-RO')}${month.slice(1)}</option>`).join('');
    select.value = String(state.reportMonth);
  }
  function syncYears() {
    ['#year-select', '#calendar-year', '#employee-year', '#employee-form-year', '#report-year', '#entries-year'].forEach(selector => {
      const select = $(selector);
      if (!select) return;
      const selectedYear = selector === '#report-year' ? state.reportYear : state.year;
      if (![...select.options].some(option => Number(option.value) === selectedYear)) {
        const option = document.createElement('option');
        option.value = String(selectedYear);
        option.textContent = String(selectedYear);
        select.add(option);
        [...select.options].sort((a, b) => Number(a.value) - Number(b.value)).forEach(item => select.add(item));
      }
      select.value = String(selectedYear);
    });
  }
  function setTodayLabel() {
    $('#today-label').textContent = new Intl.DateTimeFormat('ro-RO', { day: 'numeric', month: 'long', year: 'numeric' }).format(now);
  }
  function remainingClass(days) {
    if (days < 0) return 'remaining-pill negative';
    if (days <= 5) return 'remaining-pill low';
    return 'remaining-pill';
  }
  function drawSummary(data) {
    state.employees = data.employees;
    $('#stat-employees').textContent = fmt(data.totals.employees);
    $('#export-link').href = `/export.csv?year=${state.year}`;
    $('#employee-subtitle').textContent = `${data.totals.employees} angajați · solduri pentru ${state.year}`;
    drawDashboardRows();
    drawEmployeeRows();
    drawEmployeeOptions();
  }
  function drawDashboardRows() {
    const query = ($('#dashboard-search').value || '').trim().toLocaleLowerCase('ro-RO');
    const rows = state.employees.filter(employee => employee.name.toLocaleLowerCase('ro-RO').includes(query));
    $('#dashboard-rows').innerHTML = rows.map(employee => `
      <tr>
        <td><div class="employee-name-cell"><span class="table-avatar">${escapeHtml(initials(employee.name))}</span>${escapeHtml(employee.name)}</div></td>
        <td><span class="team-tag">${escapeHtml(employee.team_name || 'Nealocat')}</span></td>
        <td class="number-cell">${fmt(employee.entitlement)}</td>
        <td class="number-cell">${fmt(employee.consumed)}</td>
        <td><span class="${remainingClass(employee.remaining)}">${fmt(employee.remaining)}</span></td>
        <td class="number-cell">${fmt(employee.medical_days)}</td>
        <td class="number-cell">${fmt(employee.remote_days)}</td>
      </tr>`).join('');
    $('#dashboard-empty').classList.toggle('hidden', rows.length > 0);
    $('#dashboard-count').textContent = `${rows.length} din ${state.employees.length} angajați`;
  }
  function drawEmployeeRows() {
    const query = ($('#employee-search').value || '').trim().toLocaleLowerCase('ro-RO');
    const rows = state.employees.filter(employee => employee.name.toLocaleLowerCase('ro-RO').includes(query));
    $('#employee-rows').innerHTML = rows.map(employee => `
      <tr>
        <td><div class="employee-name-cell"><span class="table-avatar">${escapeHtml(initials(employee.name))}</span>${escapeHtml(employee.name)}</div>${employee.role_label ? `<div class="muted">${escapeHtml(employee.role_label)}</div>` : ''}</td>
        <td><span class="team-tag">${escapeHtml(employee.team_name || 'Nealocat')}</span></td>
        <td class="number-cell">${fmt(employee.entitlement)} zile${employee.carryover ? `<span class="carry-note">${fmt(employee.annual)} noi ${employee.carryover < 0 ? '−' : '+'} ${fmt(Math.abs(employee.carryover))} reportate</span>` : ''}</td>
        <td class="number-cell">${fmt(employee.consumed)} zile</td>
        <td><span class="${remainingClass(employee.remaining)}">${fmt(employee.remaining)} zile</span></td>
        <td class="number-cell">${fmt(employee.medical_days)} zile</td>
        <td class="number-cell">${fmt(employee.remote_days)} zile</td>
        ${isAdmin ? `<td><div class="employee-actions"><button class="inline-edit" data-edit-employee="${employee.id}" type="button">Modifică</button><button class="inline-delete" data-remove-employee="${employee.id}" type="button">Elimină</button></div></td>` : ''}
      </tr>`).join('');
    $('#employee-empty').classList.toggle('hidden', rows.length > 0);
    $('#employee-count').textContent = `${rows.length} din ${state.employees.length} angajați`;
  }
  function drawEmployeeOptions() {
    const select = $('#leave-employee');
    const oldValue = select.value;
    select.innerHTML = state.employees.map(employee => `<option value="${employee.id}">${escapeHtml(employee.name)}</option>`).join('');
    if (state.employees.some(employee => String(employee.id) === oldValue)) select.value = oldValue;
    const filter = $('#entries-employee');
    const filterValue = filter.value;
    filter.innerHTML = '<option value="">Toți angajații</option>' + state.employees.map(employee => `<option value="${employee.id}">${escapeHtml(employee.name)}</option>`).join('');
    filter.value = state.employees.some(employee => String(employee.id) === filterValue) ? filterValue : '';
  }
  function drawTeamOptions() {
    const options = `<option value="">Fără echipă</option>${state.teams.map(team => `<option value="${team.id}">${escapeHtml(team.name)}</option>`).join('')}`;
    $('#employee-team').innerHTML = options;
  }
  async function loadTeams() {
    try {
      const data = await api('/api/teams');
      state.teams = data.teams;
      drawTeamOptions();
    } catch (error) { showToast(error.message, true); }
  }
  async function loadSummary() {
    try {
      const data = await api(`/api/summary?year=${state.year}`);
      drawSummary(data);
    } catch (error) {
      showToast(error.message, true);
    }
  }
  function drawCalendarLegend() {
    $('#calendar-legend').innerHTML = leaveTypes.map(type => `<div class="calendar-legend-item"><span style="--legend-color:${type.color}"></span>${escapeHtml(type.label)}</div>`).join('');
  }
  async function loadCalendar() {
    const grid = $('#calendar-grid');
    try {
      const data = await api(`/api/calendar?year=${state.year}&month=${state.month}`);
      state.events = data.events;
      state.blockedDates = data.blocked_dates || [];
      drawCalendar(data.events);
    } catch (error) {
      grid.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}</div>`;
    }
  }
  function dateList(entries) {
    if (!entries?.length) return '<span class="report-dash">—</span>';
    return entries.map(entry => {
      const [year, month, day] = entry.date.split('-');
      const partial = Number(entry.fraction) < 1 ? ' <span class="report-half">(½)</span>' : '';
      return `<span class="report-date">${day}.${month}${partial}</span>`;
    }).join(', ');
  }
  async function loadReport() {
    try {
      $('#report-month').value = String(state.reportMonth);
      $('#report-year').value = String(state.reportYear);
      const report = await api(`/api/monthly-report?year=${state.reportYear}&month=${state.reportMonth}`);
      const monthName = months[state.reportMonth - 1];
      $('#report-subtitle').textContent = `Zilele de concediu aprobate în ${monthName} ${state.reportYear}.`;
      $('#report-title').textContent = `Zile de concediu pe angajat · ${monthName} ${state.reportYear}`;
      $('#report-co-total').textContent = `${fmt(report.summary.co_days)} zile`;
      $('#report-co-employees').textContent = fmt(report.summary.employees_with_co);
      $('#report-export').href = `/export-monthly.xlsx?year=${state.reportYear}&month=${state.reportMonth}`;
      $('#report-rows').innerHTML = report.employees.map(employee => `
        <tr>
          <td><div class="employee-name-cell"><span class="table-avatar">${escapeHtml(initials(employee.name))}</span>${escapeHtml(employee.name)}</div></td>
          <td><span class="team-tag">${escapeHtml(employee.team_name || 'Nealocat')}</span></td>
          <td class="number-cell">${fmt(employee.CO)}</td>
          <td class="report-dates">${dateList(employee.dates.CO)}</td>
          <td class="number-cell">${fmt(employee.CM)}</td>
          <td class="report-dates">${dateList(employee.dates.CM)}</td>
          <td class="number-cell">${fmt(employee.REMOTE)}</td>
          <td class="report-dates">${dateList(employee.dates.REMOTE)}</td>
          <td class="activity-detail">${escapeHtml(employee.entered_by || 'Import Excel')}</td>
          <td class="activity-detail">${escapeHtml(employee.approved_by || 'Import Excel')}</td>
        </tr>`).join('');
      $('#report-empty').classList.toggle('hidden', report.employees.length > 0);
    } catch (error) {
      showToast(error.message, true);
    }
  }
  function requestStatus(status) {
    const labels = { pending: 'În așteptare', approved: 'Aprobată', rejected: 'Respinsă' };
    return `<span class="request-status ${status}">${labels[status] || status}</span>`;
  }
  function shortDate(value) {
    const [year, month, day] = String(value).split('-');
    return `${day}.${month}.${year}`;
  }
  function periodText(entry) {
    const text = entry.start === entry.end ? shortDate(entry.start) : `${shortDate(entry.start)} – ${shortDate(entry.end)}`;
    return entry.fraction < 1 ? `${text} (½ zi)` : text;
  }
  function enteredText(entry) {
    if (!entry.entered_at) return '<span class="source-tag">Import Excel</span>';
    const [day, time] = entry.entered_at.split(' ');
    return `${shortDate(day)}${time ? ` <span class="muted">${time.slice(0, 5)}</span>` : ''}`;
  }
  async function loadRequests() {
    const params = new URLSearchParams({ year: String(state.year) });
    if ($('#entries-employee').value) params.set('employee_id', $('#entries-employee').value);
    if ($('#entries-type').value) params.set('type', $('#entries-type').value);
    if ($('#entries-source').value) params.set('source', $('#entries-source').value);
    try {
      const [data, pending] = await Promise.all([api(`/api/leave-entries?${params}`), api('/api/requests')]);
      const order = $('#entries-order').value;
      let entries = data.entries;
      if (order === 'entered-desc') entries = [...entries].reverse();
      if (order === 'date') entries = [...entries].sort((a, b) => a.start.localeCompare(b.start) || a.name.localeCompare(b.name, 'ro'));
      state.entries = entries;
      $('#entries-rows').innerHTML = entries.map((entry, index) => {
        const type = leaveTypes.find(item => item.key === entry.type) || leaveTypes[4];
        return `<tr>
          <td class="number-cell">${index + 1}</td>
          <td>${enteredText(entry)}</td>
          <td><div class="employee-name-cell"><span class="table-avatar">${escapeHtml(initials(entry.name))}</span>${escapeHtml(entry.name)}</div></td>
          <td><span class="team-tag">${escapeHtml(entry.team_name)}</span></td>
          <td><span class="type-dot" style="--dot:${type.color}"></span>${escapeHtml(type.label)}</td>
          <td>${escapeHtml(periodText(entry))}</td>
          <td class="number-cell">${fmt(entry.days)}</td>
          <td>${escapeHtml(entry.entered_by)}</td>
          <td class="note-cell" title="${escapeHtml(entry.note)}">${escapeHtml(entry.note) || '<span class="muted">—</span>'}</td>
          <td><div class="employee-actions"><button class="inline-edit" type="button" data-entry-pdf="${index}">PDF</button><button class="inline-delete" type="button" data-entry-delete="${index}">Șterge</button></div></td>
        </tr>`;
      }).join('');
      $('#entries-empty').classList.toggle('hidden', entries.length > 0);
      const total = entries.reduce((sum, entry) => sum + entry.days, 0);
      $('#entries-count').textContent = `${entries.length} concedii · ${fmt(total)} zile`;
      const waiting = pending.requests.filter(item => item.status === 'pending');
      state.requests = waiting;
      $('#pending-panel').classList.toggle('hidden', waiting.length === 0);
      $('#pending-rows').innerHTML = waiting.map(item => {
        const dateText = item.dates.length > 1 ? `${shortDate(item.dates[0])} – ${shortDate(item.dates[item.dates.length - 1])}` : shortDate(item.dates[0]);
        return `<tr><td>${escapeHtml(shortDate(item.created_at.slice(0, 10)))}</td><td>${escapeHtml(item.employee_name)}</td><td>${escapeHtml(item.type_label)}</td><td>${escapeHtml(dateText)}</td><td class="number-cell">${fmt(item.days)}</td><td>${escapeHtml(item.requested_by)}</td><td><div class="account-actions"><button class="inline-edit" data-approve-request="${item.id}" type="button">Adaugă în calendar</button><button class="inline-disable danger" data-reject-request="${item.id}" type="button">Șterge</button></div></td></tr>`;
      }).join('');
    } catch (error) { showToast(error.message, true); }
  }
  function drawCalendar(events) {
    const grid = $('#calendar-grid');
    const first = new Date(state.year, state.month - 1, 1);
    const days = new Date(state.year, state.month, 0).getDate();
    const offset = (first.getDay() + 6) % 7;
    const cellCount = Math.ceil((offset + days) / 7) * 7;
    const start = new Date(state.year, state.month - 1, 1 - offset);
    const byDate = new Map();
    const blockedDates = new Set(state.blockedDates);
    events.forEach(event => {
      if (!byDate.has(event.date)) byDate.set(event.date, []);
      byDate.get(event.date).push(event);
    });
    $('#month-title').textContent = `${months[state.month - 1]} ${state.year}`;
    grid.innerHTML = weekdays.map(label => `<div class="weekday-heading" role="columnheader">${label}</div>`).join('');
    for (let index = 0; index < cellCount; index += 1) {
      const dayDate = new Date(start.getFullYear(), start.getMonth(), start.getDate() + index);
      const dayYear = dayDate.getFullYear();
      const dayMonth = dayDate.getMonth() + 1;
      const dayNum = dayDate.getDate();
      const key = isoDate(dayYear, dayMonth, dayNum);
      const isCurrentMonth = dayMonth === state.month && dayYear === state.year;
      const isWeekend = dayDate.getDay() === 0 || dayDate.getDay() === 6;
      const isBlocked = isCurrentMonth && blockedDates.has(key);
      const isToday = dayYear === now.getFullYear() && dayMonth === now.getMonth() + 1 && dayNum === now.getDate();
      const dayEvents = byDate.get(key) || [];
      const visibleEvents = dayEvents.slice(0, window.innerWidth < 640 ? 2 : 4);
      const pills = visibleEvents.map(event => {
        const type = leaveTypes.find(item => item.key === event.type) || leaveTypes[4];
        const fraction = event.fraction < 1 ? ' · ½' : '';
        const pending = event.status === 'pending';
        const title = `${event.name} · ${type.label}${fraction}${event.note ? ` · ${event.note}` : ''} · ${pending ? 'cerere în așteptarea aprobării' : `Introdus de ${event.created_by || 'Import Excel'}`}${isAdmin && !pending ? '. Apasă pentru ștergere.' : '.'}`;
        const label = `<span class="event-dot"></span><span class="event-person">${escapeHtml(event.name)}</span><span class="event-type">${type.short}${fraction}</span>`;
        return isAdmin && !pending
          ? `<button class="calendar-event" type="button" data-event-id="${event.id}" title="${escapeHtml(title)}" style="--event-color:${type.color}">${label}</button>`
          : `<span class="calendar-event${pending ? ' pending-event' : ''}" title="${escapeHtml(title)}" style="--event-color:${type.color}">${label}</span>`;
      }).join('');
      const more = dayEvents.length > visibleEvents.length ? `<div class="calendar-more">+${dayEvents.length - visibleEvents.length} altele</div>` : '';
      const classes = ['calendar-day', !isCurrentMonth && 'outside', isWeekend && 'weekend', isBlocked && 'nonworking', isToday && 'today'].filter(Boolean).join(' ');
      const dayTitle = isBlocked ? 'Zi nelucrătoare: concediile nu pot fi adăugate aici.' : '';
      grid.insertAdjacentHTML('beforeend', `<div class="${classes}" role="gridcell" data-date="${key}" data-blocked="${isBlocked}" title="${dayTitle}" aria-label="${dayNum} ${months[dayMonth - 1]}"><span class="day-number">${dayNum}</span><div class="day-events">${pills}${more}</div></div>`);
    }
  }
  function setView(view) {
    state.view = view;
    $$('.view-section').forEach(section => section.classList.toggle('active', section.id === `view-${view}`));
    $$('.nav-item[data-view]').forEach(button => button.classList.toggle('active', button.dataset.view === view));
    const titles = { dashboard: 'Privire de ansamblu', calendar: 'Calendar', report: 'Raport lunar', requests: 'Concedii', employees: 'Angajați', opening: 'Sold an nou' };
    $('#page-title').textContent = titles[view] || titles.dashboard;
    if (view === 'calendar') loadCalendar();
    if (view === 'report') loadReport();
    if (view === 'requests') loadRequests();
    if (view === 'opening') loadOpening();
  }
  function openDialog(id) {
    const dialog = $(`#${id}`);
    if (dialog && typeof dialog.showModal === 'function') dialog.showModal();
  }
  function closeDialog(id) {
    const dialog = $(`#${id}`);
    if (dialog?.open) dialog.close();
  }
  function openLeaveDialog(date = '') {
    if (!state.employees.length) {
      showToast('Adaugă mai întâi un angajat în lista echipei.', true);
      setView('employees');
      return;
    }
    const defaultDate = date || isoDate(state.year, state.month, 1);
    $('#leave-start').value = defaultDate;
    $('#leave-end').value = defaultDate;
    $('#leave-type').value = 'CO';
    $('#leave-fraction').value = '1';
    $('#leave-note').value = '';
    $('#leave-entered-by').value = '';
    openDialog('leave-dialog');
  }
  function openEmployeeDialog(employee = null) {
    $('#employee-form').reset();
    $('#employee-form-year').value = String(state.year);
    $('#employee-id').value = employee ? employee.id : '';
    $('#employee-name').disabled = false;
    $('#employee-name').value = employee ? employee.name : '';
    $('#employee-entitlement').value = employee ? (employee.annual_set ? employee.annual : (employee.carryover_set ? '' : employee.entitlement)) : '';
    $('#employee-carryover').value = employee && employee.carryover_set ? employee.carryover : '';
    $('#employee-team').value = employee ? String(employee.team_id || '') : '';
    $('#employee-dialog-title').textContent = employee ? 'Modifică angajatul' : 'Angajat nou';
    $('#employee-dialog-eyebrow').textContent = employee ? 'ECHIPĂ ȘI SOLD' : 'ECHIPĂ';
    $('#employee-dialog-help').textContent = employee ? `Actualizează echipa și zilele CO pentru ${employee.name}.` : 'Adaugă un angajat, echipa și soldul anual.';
    $('#employee-submit').textContent = employee ? 'Actualizează' : 'Salvează';
    openDialog('employee-dialog');
  }
  function syncCalendarYear(year) {
    state.year = Number(year);
    syncYears();
    loadSummary();
    if (state.view === 'calendar') loadCalendar();
    if (state.view === 'report') loadReport();
    if (state.view === 'requests') loadRequests();
  }

  $$('.nav-item[data-view]').forEach(button => button.addEventListener('click', () => setView(button.dataset.view)));
  $$('[data-goto]').forEach(link => link.addEventListener('click', event => {
    event.preventDefault();
    setView(link.dataset.goto);
  }));
  ['#year-select', '#calendar-year', '#employee-year', '#entries-year'].forEach(selector => $(selector).addEventListener('change', event => syncCalendarYear(event.target.value)));
  $('#report-year').addEventListener('change', event => {
    state.reportYear = Number(event.target.value);
    loadReport();
  });
  $('#report-month').addEventListener('change', event => {
    state.reportMonth = Number(event.target.value);
    loadReport();
  });
  $('#report-print').addEventListener('click', () => {
    document.body.classList.add('printing-report');
    window.print();
  });
  window.addEventListener('afterprint', () => document.body.classList.remove('printing-report'));
  $('#dashboard-search').addEventListener('input', drawDashboardRows);
  $('#employee-search').addEventListener('input', drawEmployeeRows);
  $('#quick-add').addEventListener('click', () => openLeaveDialog());
  $('#calendar-add').addEventListener('click', () => openLeaveDialog());
  $('#new-employee')?.addEventListener('click', () => openEmployeeDialog());
  $('#today-button').addEventListener('click', () => {
    state.year = now.getFullYear();
    state.month = now.getMonth() + 1;
    syncYears();
    loadSummary();
    loadCalendar();
  });
  $('#prev-month').addEventListener('click', () => {
    if (state.month === 1) { state.month = 12; state.year -= 1; }
    else state.month -= 1;
    syncYears(); loadSummary(); loadCalendar();
  });
  $('#next-month').addEventListener('click', () => {
    if (state.month === 12) { state.month = 1; state.year += 1; }
    else state.month += 1;
    syncYears(); loadSummary(); loadCalendar();
  });
  $('#calendar-grid').addEventListener('click', async event => {
    if (event.target.closest('.calendar-event') && !event.target.closest('[data-event-id]')) return;
    const eventButton = event.target.closest('[data-event-id]');
    if (eventButton) {
      const leave = state.events.find(item => String(item.id) === eventButton.dataset.eventId);
      if (!leave) return;
      const type = leaveTypes.find(item => item.key === leave.type)?.label || leave.type;
      const fraction = leave.fraction < 1 ? ' (jumătate de zi)' : '';
      if (!window.confirm(`Ștergi ${type}${fraction} pentru ${leave.name} din ${leave.date}?`)) return;
      try {
        await api(`/api/leave/${leave.id}`, { method: 'DELETE' });
        showToast('Ziua a fost ștearsă din calendar.');
        await Promise.all([loadSummary(), loadCalendar()]);
      } catch (error) { showToast(error.message, true); }
      return;
    }
    const day = event.target.closest('.calendar-day:not(.outside)');
    if (day?.dataset.blocked === 'true') {
      showToast('Nu se pot înregistra concedii în weekend sau în sărbătorile legale.', true);
      return;
    }
    if (day) openLeaveDialog(day.dataset.date);
  });
  $$('[data-close]').forEach(button => button.addEventListener('click', () => closeDialog(button.dataset.close)));
  $$('.modal').forEach(dialog => dialog.addEventListener('click', event => {
    if (event.target === dialog) dialog.close();
  }));
  $('#leave-form').addEventListener('submit', async event => {
    event.preventDefault();
    const body = {
      employee_id: $('#leave-employee').value,
      start_date: $('#leave-start').value,
      end_date: $('#leave-end').value,
      leave_type: $('#leave-type').value,
      fraction: $('#leave-fraction').value,
      note: $('#leave-note').value,
      entered_by: $('#leave-entered-by').value,
    };
    try {
      const result = await api('/api/leave', { method: 'POST', body });
      closeDialog('leave-dialog');
      const excluded = result.excluded ? ` ${result.excluded} ${result.excluded === 1 ? 'zi nelucrătoare a fost omisă' : 'zile nelucrătoare au fost omise'}.` : '';
      const message = `${result.created} ${result.created === 1 ? 'zi a fost adăugată' : 'zile au fost adăugate'} în calendar.`;
      showToast(`${message}${excluded}`);
      await Promise.all([loadSummary(), loadCalendar()]);
      if (state.view === 'requests') loadRequests();
    } catch (error) {
      const dates = error.payload?.dates?.length ? ` Date deja ocupate: ${error.payload.dates.join(', ')}.` : '';
      showToast(`${error.message}${dates}`, true);
    }
  });
  $('#employee-form').addEventListener('submit', async event => {
    event.preventDefault();
    const employeeId = $('#employee-id').value;
    const year = $('#employee-form-year').value;
    const entitlement = $('#employee-entitlement').value;
    const carryover = $('#employee-carryover').value;
    try {
      if (employeeId) {
        await api(`/api/employees/${employeeId}/entitlement`, { method: 'POST', body: { name: $('#employee-name').value, year, entitlement, carryover, team_id: $('#employee-team').value } });
        showToast('Angajatul și soldul au fost actualizate.');
      } else {
        await api('/api/employees', { method: 'POST', body: { name: $('#employee-name').value, year, entitlement, carryover, team_id: $('#employee-team').value } });
        showToast('Angajatul a fost adăugat.');
      }
      closeDialog('employee-dialog');
      await loadSummary();
      await loadTeams();
    } catch (error) { showToast(error.message, true); }
  });
  $('#employee-rows').addEventListener('click', event => {
    const removeButton = event.target.closest('[data-remove-employee]');
    if (removeButton) {
      const employee = state.employees.find(item => String(item.id) === removeButton.dataset.removeEmployee);
      if (!employee) return;
      const message = `Elimini ${employee.name} din lista activă? Istoricul și rapoartele contabile vor fi păstrate.`;
      if (!window.confirm(message)) return;
      api(`/api/employees/${employee.id}`, { method: 'DELETE' }).then(async () => {
        showToast(`${employee.name} a fost eliminat din lista activă. Istoricul a fost păstrat.`);
        await loadSummary();
        if (state.view === 'report') await loadReport();
        if (state.view === 'calendar') await loadCalendar();
      }).catch(error => showToast(error.message, true));
      return;
    }
    const button = event.target.closest('[data-edit-employee]');
    if (!button) return;
    const employee = state.employees.find(item => String(item.id) === button.dataset.editEmployee);
    if (employee) openEmployeeDialog(employee);
  });

  ['#entries-employee', '#entries-type', '#entries-source', '#entries-order'].forEach(selector => $(selector).addEventListener('change', loadRequests));
  $('#entries-add').addEventListener('click', () => {
    openLeaveDialog(isoDate(state.year, now.getFullYear() === state.year ? now.getMonth() + 1 : 1, now.getFullYear() === state.year ? now.getDate() : 1));
    if ($('#entries-employee').value) $('#leave-employee').value = $('#entries-employee').value;
  });
  $('#entries-rows').addEventListener('click', async event => {
    const pdfButton = event.target.closest('[data-entry-pdf]');
    if (pdfButton) {
      const entry = state.entries[Number(pdfButton.dataset.entryPdf)];
      if (entry) window.location.href = `/export-concedii.pdf?year=${state.year}&ids=${entry.employee_id}`;
      return;
    }
    const deleteButton = event.target.closest('[data-entry-delete]');
    if (!deleteButton) return;
    const entry = state.entries[Number(deleteButton.dataset.entryDelete)];
    if (!entry) return;
    if (!window.confirm(`Ștergi ${entry.label} pentru ${entry.name}, ${periodText(entry)} (${fmt(entry.days)} zile)?`)) return;
    try {
      await api('/api/leave-entries/delete', { method: 'POST', body: { employee_id: entry.employee_id, dates: entry.dates, entry_id: entry.entry_id } });
      showToast('Concediul a fost șters din calendar.');
      await Promise.all([loadRequests(), loadSummary()]);
    } catch (error) { showToast(error.message, true); }
  });

  // ---- PDF pentru unul sau mai mulți angajați ----
  function drawPdfList() {
    const query = ($('#pdf-search').value || '').trim().toLocaleLowerCase('ro-RO');
    const rows = state.employees.filter(employee => employee.name.toLocaleLowerCase('ro-RO').includes(query));
    $('#pdf-list').innerHTML = rows.map(employee => `<label><input type="checkbox" value="${employee.id}" ${state.pdfSelected.has(employee.id) ? 'checked' : ''}>${escapeHtml(employee.name)}<span class="muted">${escapeHtml(employee.team_name || '')}</span></label>`).join('') || '<p class="muted">Niciun angajat găsit.</p>';
    $('#pdf-count').textContent = `${state.pdfSelected.size} selectați`;
  }
  $('#pdf-open').addEventListener('click', () => {
    state.pdfSelected = new Set($('#entries-employee').value ? [Number($('#entries-employee').value)] : []);
    $('#pdf-search').value = '';
    $('#pdf-year').value = String(state.year);
    drawPdfList();
    openDialog('pdf-dialog');
  });
  $('#pdf-search').addEventListener('input', drawPdfList);
  $('#pdf-list').addEventListener('change', event => {
    const box = event.target.closest('input[type="checkbox"]');
    if (!box) return;
    if (box.checked) state.pdfSelected.add(Number(box.value)); else state.pdfSelected.delete(Number(box.value));
    $('#pdf-count').textContent = `${state.pdfSelected.size} selectați`;
  });
  $('#pdf-all').addEventListener('click', () => {
    const query = ($('#pdf-search').value || '').trim().toLocaleLowerCase('ro-RO');
    state.employees.filter(employee => employee.name.toLocaleLowerCase('ro-RO').includes(query)).forEach(employee => state.pdfSelected.add(employee.id));
    drawPdfList();
  });
  $('#pdf-none').addEventListener('click', () => { state.pdfSelected.clear(); drawPdfList(); });
  $('#pdf-download').addEventListener('click', () => {
    if (!state.pdfSelected.size) { showToast('Alege cel puțin un angajat.', true); return; }
    const ids = state.employees.filter(employee => state.pdfSelected.has(employee.id)).map(employee => employee.id);
    window.location.href = `/export-concedii.pdf?year=${$('#pdf-year').value}&ids=${ids.join(',')}`;
    closeDialog('pdf-dialog');
  });
  $('#pending-rows')?.addEventListener('click', async event => {
    const approveButton = event.target.closest('[data-approve-request]');
    const rejectButton = event.target.closest('[data-reject-request]');
    if (!approveButton && !rejectButton) return;
    const requestId = approveButton ? approveButton.dataset.approveRequest : rejectButton.dataset.rejectRequest;
    const requestRow = state.requests.find(item => String(item.id) === requestId);
    if (!requestRow) return;
    try {
      if (approveButton) {
        const approvedBy = window.prompt(`Adaugi în calendar concediul lui ${requestRow.employee_name}? Scrie numele tău:`);
        if (!approvedBy?.trim()) return;
        await api(`/api/requests/${requestId}/approve`, { method: 'POST', body: { approved_by: approvedBy.trim() } });
        showToast('Concediul a fost adăugat în calendar.');
      } else {
        const decidedBy = window.prompt(`Ștergi cererea lui ${requestRow.employee_name}? Scrie numele tău:`);
        if (!decidedBy?.trim()) return;
        await api(`/api/requests/${requestId}/reject`, { method: 'POST', body: { reason: 'Ștearsă', decided_by: decidedBy.trim() } });
        showToast('Cererea a fost ștearsă. Soldul nu a fost modificat.');
      }
      await Promise.all([loadRequests(), loadSummary(), loadCalendar()]);
      if (state.view === 'report') await loadReport();
    } catch (error) {
      const dates = error.payload?.dates?.length ? ` Date ocupate: ${error.payload.dates.join(', ')}.` : '';
      showToast(`${error.message}${dates}`, true);
    }
  });

  // ---- Sold la început de an ----
  function parseDays(value) {
    const text = String(value ?? '').trim().replace(',', '.');
    if (text === '') return null;
    const number = Number(text);
    return Number.isFinite(number) ? number : NaN;
  }
  function openingTotals() {
    const rows = state.opening?.employees || [];
    let prev = 0, carry = 0, annual = 0;
    rows.forEach(row => {
      prev += Number(row.previous_remaining || 0);
      carry += Number(parseDays(row.edit_carry) || 0);
      annual += Number(parseDays(row.edit_annual) || 0);
    });
    $('#opening-sum-prev').textContent = fmt(prev);
    $('#opening-sum-carry').textContent = fmt(carry);
    $('#opening-sum-annual').textContent = fmt(annual);
    $('#opening-sum-total').textContent = fmt(carry + annual);
  }
  function openingRowTotal(row) {
    const carry = parseDays(row.edit_carry);
    const annual = parseDays(row.edit_annual);
    if (Number.isNaN(carry) || Number.isNaN(annual)) return '—';
    if (annual === null && carry === null) return '—';
    return fmt((carry || 0) + (annual || 0));
  }
  function drawOpening() {
    const data = state.opening;
    if (!data) return;
    const query = ($('#opening-search').value || '').trim().toLocaleLowerCase('ro-RO');
    const rows = data.employees.filter(row => row.name.toLocaleLowerCase('ro-RO').includes(query));
    $('#opening-rows').innerHTML = rows.map(row => {
      const unsaved = row.annual === null;
      return `<tr data-opening-id="${row.id}">
        <td><div class="employee-name-cell"><span class="table-avatar">${escapeHtml(initials(row.name))}</span>${escapeHtml(row.name)}${unsaved ? '<span class="opening-flag">nesalvat</span>' : ''}</div></td>
        <td><span class="team-tag">${escapeHtml(row.team_name || 'Nealocat')}</span></td>
        <td class="number-cell">${fmt(row.previous_entitlement)}</td>
        <td class="number-cell">${fmt(row.previous_consumed)}</td>
        <td class="number-cell${row.previous_remaining < 0 ? ' negative-number' : ''}">${fmt(row.previous_remaining)}</td>
        <td><input type="text" inputmode="decimal" data-field="edit_carry" value="${escapeHtml(row.edit_carry ?? '')}" class="${row.carryover === null ? 'unsaved' : ''}" aria-label="Zile reportate pentru ${escapeHtml(row.name)}"></td>
        <td><input type="text" inputmode="decimal" data-field="edit_annual" value="${escapeHtml(row.edit_annual ?? '')}" class="${unsaved ? 'unsaved' : ''}" placeholder="—" aria-label="Zile noi pentru ${escapeHtml(row.name)}"></td>
        <td class="number-cell" data-total>${openingRowTotal(row)}</td>
      </tr>`;
    }).join('');
    $('#opening-empty').classList.toggle('hidden', rows.length > 0);
    openingTotals();
  }
  async function loadOpening() {
    try {
      const data = await api(`/api/year-opening?year=${state.openingYear}`);
      data.employees.forEach(row => {
        row.edit_carry = row.carryover !== null ? String(row.carryover) : String(row.suggested_carryover);
        row.edit_annual = row.annual !== null ? String(row.annual) : '';
      });
      state.opening = data;
      const prev = data.previous_year;
      $('#opening-subtitle').textContent = `Soldul cu care începe fiecare angajat anul ${data.year}, pornind de la ce a rămas în ${prev}.`;
      $('#opening-title').textContent = `Solduri de început · ${data.year}`;
      $('#opening-prev-head-1').textContent = `ACORDATE ${prev}`;
      $('#opening-prev-head-2').textContent = `CONSUMATE ${prev}`;
      $('#opening-prev-head-3').textContent = `RĂMASE ${prev}`;
      $('#opening-head-carry').textContent = `REPORTATE ÎN ${data.year}`;
      $('#opening-head-annual').textContent = `ZILE NOI ${data.year}`;
      $('#opening-head-total').textContent = `TOTAL 1 IAN ${data.year}`;
      drawOpening();
    } catch (error) { showToast(error.message, true); }
  }
  $('#opening-year').addEventListener('change', event => { state.openingYear = Number(event.target.value); loadOpening(); });
  $('#opening-search').addEventListener('input', drawOpening);
  $('#opening-rows').addEventListener('input', event => {
    const input = event.target.closest('input[data-field]');
    if (!input) return;
    const tr = input.closest('tr');
    const row = state.opening.employees.find(item => String(item.id) === tr.dataset.openingId);
    if (!row) return;
    row[input.dataset.field] = input.value;
    tr.querySelector('[data-total]').textContent = openingRowTotal(row);
    openingTotals();
  });
  function applyAnnual(onlyEmpty) {
    if (!state.opening) return;
    const value = parseDays($('#opening-default-annual').value);
    if (value === null || Number.isNaN(value) || value < 0) { showToast('Introdu un număr valid de zile noi.', true); return; }
    state.opening.employees.forEach(row => {
      if (!onlyEmpty || parseDays(row.edit_annual) === null) row.edit_annual = String(value);
    });
    drawOpening();
  }
  $('#opening-apply-annual').addEventListener('click', () => applyAnnual(true));
  $('#opening-apply-annual-all').addEventListener('click', () => {
    if (window.confirm('Înlocuiești zilele noi la toți angajații, inclusiv la cei deja completați?')) applyAnnual(false);
  });
  $('#opening-apply-carry').addEventListener('click', () => {
    if (!state.opening) return;
    if (!window.confirm(`Pui la toți angajații zilele rămase din ${state.opening.previous_year} ca zile reportate?`)) return;
    state.opening.employees.forEach(row => { row.edit_carry = String(row.suggested_carryover); });
    drawOpening();
  });
  $('#opening-save').addEventListener('click', async () => {
    if (!state.opening) return;
    const invalid = state.opening.employees.filter(row => Number.isNaN(parseDays(row.edit_carry)) || Number.isNaN(parseDays(row.edit_annual)) || (parseDays(row.edit_annual) ?? 0) < 0);
    if (invalid.length) { showToast(`Valori invalide la: ${invalid.map(row => row.name).join(', ')}.`, true); return; }
    const missing = state.opening.employees.filter(row => parseDays(row.edit_annual) === null);
    if (missing.length && !window.confirm(`${missing.length} angajați nu au completate zilele noi pentru ${state.opening.year}. Salvezi doar zilele reportate pentru ei?`)) return;
    try {
      const rows = state.opening.employees.map(row => ({ employee_id: row.id, name: row.name, annual: row.edit_annual, carryover: row.edit_carry }));
      const result = await api('/api/year-opening', { method: 'POST', body: { year: state.opening.year, rows } });
      showToast(`Soldurile de început pentru ${state.opening.year} au fost salvate (${result.saved} angajați).`);
      await loadOpening();
      if (state.year === state.opening.year) await loadSummary();
    } catch (error) { showToast(error.message, true); }
  });

  // ---- Import Excel ----
  function drawImportResult(result) {
    const s = result.summary;
    const changed = result.rows.filter(row => row.status !== 'existent' || row.added || row.changed || row.removed || row.kept_app_days.length
      || (row.entitlement_old !== null && Math.abs(row.entitlement_old - row.entitlement_new) > 0.001) || Math.abs(row.adjustment) > 0.001);
    const rowsHtml = changed.map(row => {
      const ent = row.entitlement_old === null || Math.abs(row.entitlement_old - row.entitlement_new) < 0.001
        ? fmt(row.entitlement_new) : `${fmt(row.entitlement_old)} → <strong>${fmt(row.entitlement_new)}</strong>`;
      const status = row.status === 'nou' ? `<span class="opening-flag">nou · ${escapeHtml(row.team_name)}</span>` : row.status === 'inactiv' ? '<span class="opening-flag">inactiv</span>' : '';
      return `<tr><td>${escapeHtml(row.name)}${status}</td><td class="number-cell">${ent}</td><td class="number-cell">+${row.added}</td><td class="number-cell">${row.changed}</td><td class="number-cell">−${row.removed}</td><td class="number-cell">${fmt(row.excel_used)}</td><td class="number-cell">${Math.abs(row.adjustment) > 0.001 ? fmt(row.adjustment) : '—'}</td><td>${row.kept_app_days.length ? escapeHtml(row.kept_app_days.join(', ')) : '—'}</td></tr>`;
    }).join('');
    const list = items => `<ul>${items.map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`;
    $('#import-result').innerHTML = `
      ${result.applied ? `<div class="import-done">Importul pentru ${result.year} a fost făcut. Copie a bazei dinainte: data/backups/${escapeHtml(result.backup || '')}</div>` : '<h3>Ce se va schimba</h3>'}
      <div class="import-stats">
        <span>Angajați în fișier: <strong>${s.employees}</strong></span>
        <span>Angajați noi: <strong>${s.new_employees}</strong></span>
        <span>Zile acordate modificate: <strong>${s.entitlement_changes}</strong></span>
        <span>Zile adăugate: <strong>${s.added}</strong></span>
        <span>Zile modificate: <strong>${s.changed}</strong></span>
        <span>Zile scoase: <strong>${s.removed}</strong></span>
        <span>CO luat (Total): <strong>${fmt(s.co_used)}</strong></span>
      </div>
      ${changed.length ? `<h3>Angajați cu modificări (${changed.length})</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>ANGAJAT</th><th>ZILE ACORDATE</th><th>ADĂUGATE</th><th>MODIFICATE</th><th>SCOASE</th><th>CO LUAT (TOTAL)</th><th>AJUSTARE</th><th>ZILE PĂSTRATE DIN APLICAȚIE</th></tr></thead><tbody>${rowsHtml}</tbody></table></div>` : '<h3>Nu există modificări față de baza actuală.</h3>'}
      ${result.missing_from_excel.length ? `<h3>Angajați activi în aplicație care nu sunt în fișier (rămân neschimbați)</h3>${list(result.missing_from_excel)}` : ''}
      ${result.warnings.length ? `<h3>Observații</h3>${list(result.warnings)}` : ''}
      <p class="muted">„Ajustare” = diferența dintre totalul CO din foaia Total și zilele albastre din calendar; se aplică la sold, la fel ca la importul inițial.</p>`;
    $('#import-result').classList.remove('hidden');
  }
  async function runImport(mode) {
    const file = $('#import-file').files[0];
    if (!file) { showToast('Alege fișierul Excel.', true); return; }
    const form = new FormData();
    form.append('file', file);
    form.append('year', $('#import-year').value);
    form.append('mode', mode);
    const button = mode === 'apply' ? $('#import-apply') : $('#import-preview');
    button.disabled = true;
    try {
      const response = await fetch('/api/import-excel', { method: 'POST', body: form, credentials: 'same-origin' });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || 'Importul nu a reușit.');
      drawImportResult(payload);
      if (mode === 'apply') {
        $('#import-apply').disabled = true;
        showToast(`Importul pentru ${payload.year} a fost făcut.`);
        await Promise.all([loadSummary(), loadTeams()]);
      } else {
        $('#import-apply').disabled = false;
      }
    } catch (error) {
      showToast(error.message, true);
      if (mode === 'apply') button.disabled = false;
    } finally {
      if (mode !== 'apply') button.disabled = false;
    }
  }
  $('#import-open').addEventListener('click', () => {
    $('#import-form').reset();
    $('#import-year').value = String(now.getFullYear());
    $('#import-result').classList.add('hidden');
    $('#import-result').innerHTML = '';
    $('#import-apply').disabled = true;
    openDialog('import-dialog');
  });
  ['#import-file', '#import-year'].forEach(selector => $(selector).addEventListener('change', () => { $('#import-apply').disabled = true; }));
  $('#import-preview').addEventListener('click', () => runImport('preview'));
  $('#import-apply').addEventListener('click', () => {
    if (window.confirm(`Importi fișierul pentru ${$('#import-year').value}? Zilele venite din Excel pentru acest an vor fi înlocuite cu cele din fișier.`)) runImport('apply');
  });

  fillYears();
  fillMonths();
  setTodayLabel();
  drawCalendarLegend();
  if (isAdmin) loadTeams();
  loadSummary();
  if (window.location.hash === '#calendar') setView('calendar');
  else if (window.location.hash === '#report') setView('report');
  else if (window.location.hash === '#employees') setView('employees');
  else if (window.location.hash === '#requests') setView('requests');
  else if (window.location.hash === '#opening') setView('opening');
})();
