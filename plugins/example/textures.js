// Injected into the Texture Viewer (see "inject" in plugin.json).
// Everything on that page is available here: $, api(), DT and the viewer's own variables (CUR = open texture).
(function () {
  const b = document.createElement('button');
  b.className = 'btn sec'; b.textContent = 'Copy texture path'; b.style.marginLeft = '8px';
  b.onclick = () => {
    if (typeof CUR === 'undefined' || !CUR) return DT.toast('Open a texture first', true);
    navigator.clipboard.writeText(CUR).then(() => DT.toast('Copied ' + CUR), () => DT.toast(CUR));
  };
  document.querySelector('header').appendChild(b);
})();
