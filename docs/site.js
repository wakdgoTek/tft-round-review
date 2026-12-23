const previews = document.querySelector('[data-previews]');

if (previews) {
  const picker = previews.querySelector('[role="tablist"]');
  const tabs = Array.from(picker.querySelectorAll('[role="tab"]'));
  const panels = tabs.map(tab => document.getElementById(tab.getAttribute('aria-controls')));
  const releaseAssets = 'https://github.com/wakdgoTek/tft-round-review/releases/latest/download/';

  function showReleaseImage(panel) {
    const current = panel.querySelector('[data-release-preview]');
    if (!current || current.dataset.checked) return;
    current.dataset.checked = 'true';
    const url = releaseAssets + current.dataset.releasePreview;
    const image = new Image();
    image.onload = () => {
      current.src = url;
      current.closest('a').href = url;
      if (panel.id === 'preview-review') document.getElementById('hero-screen').src = url;
    };
    image.src = url;
  }

  function showPreview(index) {
    tabs.forEach((tab, position) => {
      const active = position === index;
      tab.setAttribute('aria-selected', active);
      tab.tabIndex = active ? 0 : -1;
      panels[position].hidden = !active;
    });
    showReleaseImage(panels[index]);
  }

  tabs.forEach((tab, index) => {
    panels[index].setAttribute('role', 'tabpanel');
    panels[index].setAttribute('aria-labelledby', tab.id);
    tab.addEventListener('click', () => showPreview(index));
    tab.addEventListener('keydown', event => {
      let next = index;
      switch (event.key) {
        case 'ArrowLeft': next = (index + tabs.length - 1) % tabs.length; break;
        case 'ArrowRight': next = (index + 1) % tabs.length; break;
        case 'Home': next = 0; break;
        case 'End': next = tabs.length - 1; break;
        default: return;
      }
      event.preventDefault();
      showPreview(next);
      tabs[next].focus();
    });
  });

  showPreview(0);
  picker.hidden = false;
}
