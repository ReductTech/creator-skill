(function () {
  'use strict';
  const canvas = window.reuseCanvas;
  const seed = document.getElementById('paperfigure-initial-scene');
  const feedback = document.getElementById('status');
  const button = document.createElement('button');
  button.id = 'paperfigure-save-html';
  button.textContent = '保存可编辑 HTML';
  button.className = 'primary';
  document.querySelector('.toolbar').append(button);
  window.paperfigureHTMLReady = (async () => {
    const state = JSON.parse(seed.textContent);
    if (state) await canvas.importState(state);
    await canvas.whenReady();
    document.documentElement.dataset.paperfigureReady = 'true';
    return true;
  })();
  window.paperfigureHTMLReady.catch(error => {
    feedback.dataset.kind = 'error';
    feedback.textContent = 'HTML 恢复失败：' + error.message;
  });
  window.paperfigureExportHTML = async function () {
    await window.paperfigureHTMLReady;
    await canvas.whenReady();
    const state = canvas.exportState();
    const root = document.documentElement.cloneNode(true);
    root.querySelector('#canvas').replaceChildren();
    root.querySelectorAll('.pf-group-tools,.pf-group-sidebar,#paperfigure-save-html').forEach(el => el.remove());
    root.querySelector('#count').textContent = '0 个实例';
    root.querySelector('#metadata').textContent = '正在恢复保存的画布…';
    root.querySelector('#paperfigure-initial-scene').textContent = JSON.stringify(state).replace(/</g, '\\u003c');
    root.removeAttribute('data-paperfigure-ready');
    return '<!doctype html>\n' + root.outerHTML;
  };
  button.addEventListener('click', async () => {
    try {
      const text = await window.paperfigureExportHTML();
      const url = URL.createObjectURL(new Blob([text], {type: 'text/html;charset=utf-8'}));
      const link = document.createElement('a');
      link.href = url; link.download = 'paperfigure-editable.html'; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      feedback.dataset.kind = 'success';
      feedback.textContent = '已保存完整 HTML 源码，可离线重新打开并继续编辑。';
    } catch (error) {
      feedback.dataset.kind = 'error'; feedback.textContent = error.message;
    }
  });
})();
