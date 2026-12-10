/* Text clipboard controller for Selkies WebSocket mode. */
(() => {
  let transport, pending, latest = null, lastSent = null, pasteBusy = false;
  let panel, notice, field, pasteRequest;
  function show(message, text = '') {
    if (!panel) {
      panel = document.createElement('section');
      panel.className = 'allow-native-input';
      panel.style.cssText = 'position:fixed;right:12px;bottom:12px;z-index:2147483647;background:#20242b;color:white;padding:10px;border-radius:8px;font:13px system-ui;width:min(320px,85vw)';
      notice = document.createElement('div');
      field = document.createElement('textarea');
      field.style.cssText = 'width:100%;box-sizing:border-box;min-height:64px;margin:8px 0';
      field.placeholder = 'Вставьте текст сюда';
      const button = (label, action) => {
        const b = document.createElement('button'); b.textContent = label;
        b.style.cssText = 'margin:3px;padding:6px'; b.onclick = action; return b;
      };
      panel.append(notice, field,
        button('В VM', () => { if (sendPaste(field.value)) hide(); }),
        button('Копировать', async () => {
          try { await navigator.clipboard.writeText(field.value); hide(); }
          catch (_) { field.focus(); field.select(); notice.textContent = 'Скопируйте выделенный текст вручную'; }
        }),
        button('Закрыть', () => hide()));
      document.body.append(panel);
    }
    notice.textContent = message; field.value = text; panel.hidden = false;
  }
  function hide() { if (panel) { panel.hidden = true; field.value = ''; } }
  function finish(p, text, error) {
    if (pending !== p) return;
    pending = null; clearTimeout(p.timer);
    if (error) { p.reject(error); return; }
    latest = text; p.text = text; p.resolve(new Blob([text], {type:'text/plain'}));
    if (!p.reserved) write(text);
  }
  function write(text) {
    if (!document.hasFocus() || document.visibilityState !== 'visible') return;
    if (!navigator.clipboard?.writeText) { show('Доступ к буферу недоступен', text); return; }
    navigator.clipboard.writeText(text).catch(() => show('Браузер заблокировал копирование из VM', text));
  }
  function bind(next) {
    transport = next;
    lastSent = null;
    if (pasteRequest) pasteResult(pasteRequest.id, false);
    if (pending) finish(pending, '', new Error('Connection changed'));
  }
  function sendPaste(text) {
    if (!text || !transport?.ready() || !transport.inbound()) return false;
    if (pasteRequest) return false;
    const id = Math.random().toString(36).slice(2) + Date.now().toString(36);
    if (!transport.paste(text, id)) return false;
    lastSent = text;
    pasteRequest = {id, text, timer:setTimeout(() => pasteResult(id, false), 6500)};
    return true;
  }
  function pasteResult(id, ok) {
    if (pasteRequest?.id !== id) return;
    const request = pasteRequest;
    clearTimeout(request.timer); pasteRequest = null;
    if (!ok) {
      lastSent = null;
      show('VM не подтвердила вставку. Повторите вручную', request.text);
    }
  }
  function keydown(event, input) {
    if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey ||
        event.isComposing || !transport?.ready()) return false;
    if (event.code === 'KeyV' && transport.inbound()) {
      if (event.repeat || pasteBusy || pasteRequest) return true;
      const current = transport, socket = current.socket();
      input.resetKeyboard();
      pasteBusy = true;
      // Read synchronously within the user gesture. Never paste stale VM data on denial.
      let read;
      try { read = navigator.clipboard.readText(); }
      catch (_) { read = Promise.reject(new Error('Clipboard unavailable')); }
      Promise.resolve(read).then(text => {
        if (current !== transport || socket !== current.socket() || !current.ready()) {
          show('Соединение изменилось. Повторите вставку', text); return;
        }
        if (!text) return;
        if (!sendPaste(text)) show('Не удалось отправить текст в VM', text);
      }).catch(() => show('Доступ к буферу запрещён. Вставьте текст вручную'))
        .finally(() => { pasteBusy = false; });
      return true;
    }
    if ((event.code === 'KeyC' || event.code === 'KeyX') && transport.outbound() && !event.repeat) {
      if (pending) finish(pending, '', new Error('New copy request'));
      const current = transport, socket = current.socket();
      const id = Math.random().toString(36).slice(2) + Date.now().toString(36);
      const p = {id, reserved:false};
      const data = new Promise((resolve,reject) => { p.resolve=resolve; p.reject=reject; });
      data.catch(() => {});
      pending = p;
      // Safari requires write() to start inside the trusted keyboard event.
      if (typeof ClipboardItem !== 'undefined' && navigator.clipboard?.write) {
        try {
          const operation = navigator.clipboard.write([new ClipboardItem({'text/plain':data})]);
          p.reserved = true;
          operation.catch(() => { p.reserved = false; if (p.text !== undefined) write(p.text); });
        } catch (_) {}
      }
      p.timer = setTimeout(() => {
        finish(p, '', new Error('Copy timeout'));
        show('VM не подтвердила копирование. Повторите Ctrl+C');
      }, 3500);
      // The ordinary Selkies keydown handler sends Ctrl+C before this microtask.
      queueMicrotask(() => {
        if (pending === p && current === transport && socket === current.socket() && current.ready()) current.request(id);
      });
    }
    return false;
  }
  function receive(text) {
    latest = text;
    if (pending || text === lastSent) return;
    lastSent = null;
    // Context-menu copies still use the upstream monitor, but only in the active client.
    write(text);
  }
  function response(id, text) {
    if (pending?.id === id) finish(pending, text);
  }
  window.flyFallbackClipboard = {bind, keydown, receive, response, pasteResult};
})();
