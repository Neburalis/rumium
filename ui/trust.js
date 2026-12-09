import {sendWithPromise} from 'chrome://resources/js/cr.js';

const $ = id => document.getElementById(id);
let presetHosts = [];
let pending = null;
let exportUrl = null;
let busy = false;

function showList(node, hosts) {
  node.replaceChildren(...hosts.map(host => {
    const row = document.createElement('li');
    row.textContent = host;
    return row;
  }));
}

function clearPreview() {
  pending = null;
  $('preview').hidden = true;
}

function useSavedSettings(settings) {
  $('preset').checked = settings.developer_preset_enabled;
  $('hosts').value = settings.custom_hosts.join('\n');
  if (exportUrl) URL.revokeObjectURL(exportUrl);
  const blob = new Blob([JSON.stringify(settings, null, 2) + '\n'], {
    type: 'application/json',
  });
  exportUrl = URL.createObjectURL(blob);
  $('export').href = exportUrl;
}

async function run(callback) {
  if (busy) return;
  busy = true;
  for (const id of ['settings', 'transfer', 'apply', 'cancel']) {
    $(id).disabled = true;
  }
  $('status').textContent = '';
  try {
    await callback();
  } catch (error) {
    $('status').textContent = typeof error === 'string' ? error : 'Не удалось выполнить действие.';
  } finally {
    for (const id of ['settings', 'transfer', 'apply', 'cancel']) {
      $(id).disabled = false;
    }
    busy = false;
  }
}

async function preview(raw, importing) {
  clearPreview();
  const validated = await sendWithPromise('rumiumPreview', raw);
  const effective = [...new Set([
    ...validated.custom_hosts,
    ...(validated.developer_preset_enabled ? presetHosts : []),
  ])].sort();
  const origin = importing ? 'Импорт заменит сохранённые настройки. ' : '';
  const preset = validated.developer_preset_enabled ? 'включён' : 'выключен';
  $('plan').textContent = `${origin}Список разработчиков: ${preset}. ` +
      (effective.length ? `Доверенных имён: ${effective.length}.` : 'Дополнительное доверие отключено.');
  showList($('effective-hosts'), effective);
  pending = JSON.stringify(validated);
  $('preview').hidden = false;
  $('apply').focus();
}

try {
  const state = await sendWithPromise('rumiumGet');
  presetHosts = state.preset_hosts;
  showList($('preset-list'), presetHosts);
  $('fingerprint').textContent = state.root_fingerprint;
  useSavedSettings(state.settings);
  $('settings').disabled = false;
  $('transfer').disabled = false;

  $('settings').addEventListener('input', clearPreview);
  $('review').addEventListener('click', () => run(async () => {
    const customHosts = $('hosts').value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
    await preview(JSON.stringify({version: 1, developer_preset_enabled: $('preset').checked,
      custom_hosts: customHosts}), false);
  }));
  $('import-file').addEventListener('change', () => run(async () => {
    clearPreview();
    const file = $('import-file').files[0];
    $('import-file').value = '';
    if (!file) return;
    if (file.size > 128 * 1024) throw 'Файл больше 128 КБ.';
    await preview(await file.text(), true);
  }));
  $('apply').addEventListener('click', () => run(async () => {
    if (pending === null) return;
    const saved = await sendWithPromise('rumiumApply', pending);
    clearPreview();
    useSavedSettings(saved);
    $('status').textContent = 'Сохранено. Полностью закройте и заново запустите браузер, чтобы применить изменения.';
  }));
  $('cancel').addEventListener('click', clearPreview);
} catch (error) {
  $('status').textContent = typeof error === 'string' ? error : 'Не удалось загрузить настройки.';
}
