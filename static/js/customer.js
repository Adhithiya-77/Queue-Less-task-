const customerApi = {
  async get(url, options) { const response = await fetch(url, options); const data = await response.json(); if (!response.ok) throw new Error(data.error || 'Request failed'); return data; }
};

async function loadServices() {
  const area = document.querySelector('#customerServices');
  if (!area) return;
  try {
    const services = await customerApi.get('/api/services');
    area.innerHTML = services.length ? services.map(service => `
      <article class="service-card"><div class="service-icon"><i data-lucide="building-2"></i></div>
      <h3>${escapeHtml(service.service_name)}</h3><p>${escapeHtml(service.description || 'Professional in-person assistance.')}</p>
      <button class="btn btn-soft" data-service-id="${service.id}" data-service-name="${escapeHtml(service.service_name)}"><span>Join queue</span><i data-lucide="arrow-right"></i></button></article>`).join('') : '<article class="service-card"><h3>No services available</h3><p>Check back when a provider has opened service.</p></article>';
    if (window.lucide) lucide.createIcons();
    area.querySelectorAll('[data-service-id]').forEach(button => button.addEventListener('click', () => openJoinModal(button)));
  } catch (error) { area.innerHTML = `<p class="form-error">${error.message}</p>`; }
}

async function openJoinModal(button) {
  const modal = document.querySelector('#joinModal');
  const serviceId = button.dataset.serviceId;
  document.querySelector('#joinServiceName').textContent = button.dataset.serviceName;
  document.querySelector('#joinDepartment').value = button.dataset.serviceName;
  document.querySelector('[name="service_id"]').value = serviceId;
  const select = document.querySelector('#counterSelect');
  try {
    const counters = await customerApi.get(`/api/counters/available?service_id=${serviceId}`);
    select.innerHTML = counters.length ? counters.map(c => `<option value="${c.id}">${escapeHtml(c.counter_name)}</option>`).join('') : '<option value="">No available counters</option>';
  } catch (error) { select.innerHTML = `<option value="">${error.message}</option>`; }
  modal.classList.add('open');
}

function escapeHtml(value) {
  const node = document.createElement('div'); node.textContent = value == null ? '' : value; return node.innerHTML;
}

async function loadHistory() {
  const rows = document.querySelector('#historyRows');
  if (!rows) return;
  try {
    const history = await customerApi.get('/api/customer/history');
    rows.innerHTML = history.length ? history.map(item => `<tr><td>#${item.ticket_number}</td><td>${escapeHtml(item.service_name)}</td><td>${escapeHtml(item.counter_name)}</td><td>${formatDate(item.joined_at)}</td><td><span class="status status-${item.status}">${item.status}</span></td></tr>`).join('') : '<tr><td colspan="5">No queue history yet.</td></tr>';
  } catch (error) { rows.innerHTML = `<tr><td colspan="5">${error.message}</td></tr>`; }
}

function formatDate(value) { return value ? new Date(value.replace(' ', 'T')).toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}) : '-'; }

async function loadActiveTicket() {
  const area = document.querySelector('#activeTicketArea');
  const ticketArea = document.querySelector('#ticketArea');
  try {
    const data = await customerApi.get('/api/customer/active-ticket');
    if (!data.active) {
      if (area) area.innerHTML = '';
      return;
    }
    const ticket = data.ticket;
    if (area) area.innerHTML = `<div class="customer-ticket"><div class="ticket-number"><span>ACTIVE TICKET</span><strong>#${ticket.ticket_number}</strong></div><div class="ticket-status"><div><small>Queue position</small><strong>${ticket.position}</strong></div><div><small>People ahead</small><strong>${ticket.people_ahead}</strong></div><div><small>Estimated wait</small><strong>${ticket.estimated_wait} min</strong></div><div><small>Status</small><span class="status status-${ticket.status}">${ticket.status}</span></div></div><a class="btn btn-soft" href="/ticket">View ticket</a></div>`;
    if (ticketArea) ticketArea.innerHTML = `<article class="ticket-detail"><div class="ticket-detail-head"><div><small>Ticket number</small><strong>#${ticket.ticket_number}</strong></div><span class="status status-${ticket.status}">${ticket.status}</span></div><div class="ticket-detail-grid"><div><small>Customer</small><strong>${escapeHtml(ticket.customer_name)}</strong></div><div><small>Service</small><strong>${escapeHtml(ticket.service_name)}</strong></div><div><small>Counter</small><strong>${escapeHtml(ticket.counter_name)}</strong></div><div><small>Position</small><strong>${ticket.position}</strong></div><div><small>People ahead</small><strong>${ticket.people_ahead}</strong></div><div><small>Estimated wait</small><strong>${ticket.estimated_wait} min</strong></div><div><small>Currently serving</small><strong>${ticket.currently_serving}</strong></div><div><small>Average service</small><strong>${ticket.average_service_time} min</strong></div><div><small>Estimate basis</small><strong>Ahead × service time</strong></div></div><div class="ticket-actions">${ticket.can_cancel ? `<button class="btn btn-soft" id="cancelTicket" data-entry-id="${ticket.id}">Cancel queue</button>` : ''}</div></article>`;
    const cancel = document.querySelector('#cancelTicket');
    if (cancel) cancel.addEventListener('click', async () => { if (!confirm('Cancel this queue entry?')) return; const response = await fetch(`/api/queue/${cancel.dataset.entryId}/cancel`, {method:'POST'}); const data = await response.json(); if (!response.ok) alert(data.error); else window.location.href='/dashboard'; });
  } catch (error) {
    if (ticketArea) ticketArea.innerHTML = `<div class="empty-state"><h2>${error.message}</h2></div>`;
  }
}

const joinForm = document.querySelector('#joinForm');
if (joinForm) joinForm.addEventListener('submit', async event => {
  event.preventDefault();
  const counterId = document.querySelector('#counterSelect').value;
  if (!counterId) return;
  const response = await fetch('/api/queue/join', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({counter_id:Number(counterId)})});
  const data = await response.json();
  if (!response.ok) { alert(data.error); return; }
  window.location.href='/ticket';
});

loadServices();
loadHistory();
loadActiveTicket();
setInterval(loadActiveTicket, 5000);
setInterval(loadHistory, 10000);
