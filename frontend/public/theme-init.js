// Apply the saved preference before React and styles load to prevent a theme flash.
(() => {
  let theme;
  try {
    theme = localStorage.getItem('fraudops-theme');
  } catch {}
  if (theme !== 'light' && theme !== 'dark')
    theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.colorScheme = theme;
})();
