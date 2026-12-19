// Small helpers only. Every page also works as a normal server-rendered page.
(() => {
  const menu = document.querySelector('.side');
  document.querySelector('.menu-btn')?.addEventListener('click', (event) => { event.stopPropagation(); menu.classList.toggle('open'); });
  document.addEventListener('click', (event) => { if (menu && !menu.contains(event.target)) menu.classList.remove('open'); });

  // Filters apply as soon as something is chosen.
  document.querySelectorAll('.filters select, .filters input[type=date]').forEach((box) => box.addEventListener('change', () => box.form.requestSubmit()));

  // Details pop-up. textContent is used, so data can never run as HTML.
  const popup = document.getElementById('details');
  const open = (row) => {
    const list = popup.querySelector('dl');
    list.replaceChildren();
    JSON.parse(row.dataset.detail).forEach(([label, value]) => {
      const dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = label;
      dd.textContent = value;
      list.append(dt, dd);
    });
    popup.showModal();
  };
  document.querySelectorAll('tr.click').forEach((row) => row.addEventListener('click', (event) => {
    if (event.target.closest('a, audio, form')) return;
    if (row.dataset.detail) open(row);
    else if (row.dataset.url) window.location = row.dataset.url;
  }));
  popup?.addEventListener('click', (event) => { if (event.target === popup || event.target.closest('[data-close]')) popup.close(); });

  // Only one sound at a time.
  document.addEventListener('play', (event) => document.querySelectorAll('audio').forEach((a) => { if (a !== event.target) a.pause(); }), true);

  document.querySelectorAll('[data-print]').forEach((button) => button.addEventListener('click', () => window.print()));
  document.querySelectorAll('[data-demo]').forEach((button) => button.addEventListener('click', () => {
    const [user, password] = button.dataset.demo.split('|');
    document.getElementById('id_username').value = user;
    document.getElementById('id_password').value = password;
  }));
})();
