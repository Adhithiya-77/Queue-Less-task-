document.addEventListener('DOMContentLoaded', () => {
  if (window.lucide) lucide.createIcons();

  document.querySelectorAll('.role-toggle').forEach(toggle => {
    toggle.addEventListener('click', event => {
      const button = event.target.closest('button[data-role]');
      if (!button) return;
      toggle.querySelectorAll('button').forEach(item => item.classList.remove('active'));
      button.classList.add('active');
    });
  });

  const loginForm = document.querySelector('#loginForm');
  if (loginForm) loginForm.addEventListener('submit', async event => {
    event.preventDefault();
    const form = new FormData(loginForm);
    const role = document.querySelector('#loginRole .active')?.dataset.role || 'customer';
    const message = document.querySelector('#formMessage');
    const response = await fetch('/api/login', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({email:form.get('email'),password:form.get('password'),role})});
    const data = await response.json();
    if (!response.ok) { message.textContent = data.error; return; }
    if (role && data.role !== role) { message.textContent = `This account is registered as a ${data.role}.`; return; }
    window.location.href = data.role === 'provider' ? '/provider' : '/dashboard';
  });

  const regForm = document.querySelector('#registerForm');
  if (regForm) regForm.addEventListener('submit', async event => {
    event.preventDefault();
    const form = new FormData(regForm);
    const role = document.querySelector('#registerRole .active')?.dataset.role || 'customer';
    const message = document.querySelector('#formMessage');
    const response = await fetch('/api/register', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({name:form.get('name'),email:form.get('email'),password:form.get('password'),role})});
    const data = await response.json();
    if (!response.ok) { message.textContent = data.error; return; }
    window.location.href = role === 'provider' ? '/provider' : '/dashboard';
  });

  document.querySelectorAll('[data-logout]').forEach(button => button.addEventListener('click', async () => {
    await fetch('/api/logout', {method:'POST'});
    window.location.href = '/';
  }));

  document.querySelectorAll('.modal-close').forEach(button => button.addEventListener('click', () => button.closest('.modal').classList.remove('open')));
  document.querySelectorAll('.modal').forEach(modal => modal.addEventListener('click', event => { if (event.target === modal) modal.classList.remove('open'); }));
});
