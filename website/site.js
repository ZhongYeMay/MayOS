'use strict';

(() => {
  const root = document.documentElement;
  const bar = document.querySelector('.site-header');
  const theme = document.getElementById('theme');
  const nav = document.getElementById('nav');
  const menu = document.getElementById('menu');
  const narrow = matchMedia('(max-width: 940px)');

  function setTheme(next) {
    root.dataset.theme = next;
    theme.setAttribute('aria-label', next === 'dark' ? '切换浅色主题' : '切换深色主题');
    document.querySelector('meta[name="theme-color"]').content = next === 'dark' ? '#060910' : '#f7f9fc';
  }
  let initial = 'dark';
  try { if (localStorage.getItem('mayos-theme') === 'light') initial = 'light'; } catch (_) {}
  setTheme(initial);
  theme.addEventListener('click', () => {
    setTheme(root.dataset.theme === 'dark' ? 'light' : 'dark');
    try { localStorage.setItem('mayos-theme', root.dataset.theme); } catch (_) {}
  });

  function setMenu(open) {
    nav.classList.toggle('open', open);
    menu.setAttribute('aria-expanded', String(open));
    menu.setAttribute('aria-label', open ? '收起导航' : '展开导航');
    if (open) nav.querySelector('a').focus({ preventScroll: true });
  }
  menu.addEventListener('click', () => setMenu(!nav.classList.contains('open')));
  nav.addEventListener('click', event => { if (event.target.closest('a')) setMenu(false); });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && nav.classList.contains('open')) {
      setMenu(false);
      menu.focus();
    }
  });
  ['click', 'focusin'].forEach(type => document.addEventListener(type, event => {
    if (nav.classList.contains('open') && !bar.contains(event.target)) setMenu(false);
  }));
  narrow.addEventListener('change', () => setMenu(false));
  const pin = () => bar.classList.toggle('scrolled', scrollY > 4);
  addEventListener('scroll', pin, { passive: true });
  pin();

  const gallery = document.querySelector('.release-screen');
  if (gallery) {
    const shots = [...gallery.querySelectorAll('.laptop a')];
    const controls = gallery.querySelector('.slide-controls');
    const label = gallery.querySelector('.shot-label span');
    const note = gallery.querySelector('.shot-label small');
    let index = 0;
    function show(position) {
      const hadFocus = document.activeElement === shots[index];
      index = (position + shots.length) % shots.length;
      shots.forEach((shot, i) => { shot.hidden = i !== index; });
      label.textContent = shots[index].dataset.title;
      note.textContent = shots[index].dataset.note;
      controls.querySelector('b').textContent = String(index + 1).padStart(2, '0');
      if (hadFocus) shots[index].focus({ preventScroll: true });
    }
    controls.hidden = false;
    controls.querySelectorAll('button').forEach(button => {
      button.addEventListener('click', () => show(index + Number(button.dataset.step)));
    });
    gallery.addEventListener('keydown', event => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const keys = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: shots.length - 1 };
      if (!Object.hasOwn(keys, event.key)) return;
      event.preventDefault();
      show(keys[event.key]);
    });
  }

  // Native links still open the original image if dialogs are unavailable.
  const pictures = document.querySelectorAll('.image-gallery a, .laptop a, .release-apps a');
  if (pictures.length && typeof HTMLDialogElement !== 'undefined') {
    const dialog = document.createElement('dialog');
    dialog.className = 'preview-dialog';
    dialog.setAttribute('aria-label', '查看实测截图');
    const image = new Image();
    const row = document.createElement('footer');
    const caption = document.createElement('span');
    const close = document.createElement('button');
    close.type = 'button';
    close.textContent = '关闭';
    row.append(caption, close);
    dialog.append(image, row);
    document.body.append(dialog);
    close.addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });
    pictures.forEach(link => link.addEventListener('click', e => {
      const thumb = link.querySelector('img');
      if (!thumb || e.altKey || e.metaKey || e.ctrlKey || e.shiftKey) return;
      e.preventDefault();
      image.alt = caption.textContent = thumb.alt;
      image.src = link.href;
      dialog.showModal();
    }));
  }

  document.querySelectorAll('[data-copy]').forEach(button => {
    button.hidden = false;
    button.addEventListener('click', async () => {
      const target = document.getElementById(button.dataset.copy);
      const status = button.nextElementSibling;
      try {
        await navigator.clipboard.writeText(target.textContent.trim());
        status.textContent = ' 已复制 SHA-256';
      } catch (_) {
        const range = document.createRange();
        range.selectNodeContents(target);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
        status.textContent = ' 已选中，请手动复制';
      }
    });
  });
})();
