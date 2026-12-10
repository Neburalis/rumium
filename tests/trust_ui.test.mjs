// Copyright 2026 The Rumium Authors. SPDX-License-Identifier: BSD-3-Clause
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {createContext, SourceTextModule, SyntheticModule} from 'node:vm';

class Element {
  constructor() {
    this.handlers = new Map();
  }
  addEventListener(type, handler) { this.handlers.set(type, handler); }
  replaceChildren(...children) { this.children = children; }
  focus() {}
  fire(type) { return this.handlers.get(type)(); }
}

test('an import only changes exported settings after confirmation', async () => {
  const html = await readFile(new URL('../ui/index.html', import.meta.url), 'utf8');
  const js = await readFile(new URL('../ui/trust.js', import.meta.url), 'utf8');
  const elements = new Map([...html.matchAll(/\bid="([\w-]+)"/g)]
    .map(match => [match[1], new Element()]));
  const get = id => elements.get(id);
  const initial = {version: 1, developer_preset_enabled: false, custom_hosts: []};
  const imported = {version: 1, developer_preset_enabled: true, custom_hosts: ['service.example.ru']};
  const initialJSON = JSON.stringify(initial);
  const importedJSON = JSON.stringify(imported);
  let applyCount = 0;
  const context = createContext({document: {getElementById: get, createElement: () => new Element()}, Blob, URL});
  const module = new SourceTextModule(js, {context});
  await module.link(name => {
    assert.equal(name, 'chrome://resources/js/cr.js');
    return new SyntheticModule(['sendWithPromise'], function() {
      this.setExport('sendWithPromise', async (name, raw) => {
        if (name === 'rumiumGet') {
          return {settings: initial, preset_hosts: ['sberbank.ru'], root_fingerprint: 'fixture'};
        }
        assert.ok(name === 'rumiumPreview' || name === 'rumiumApply');
        if (raw !== importedJSON) throw 'Ошибочные настройки';
        if (name === 'rumiumApply') applyCount++;
        return imported;
      });
    }, {context});
  });
  await module.evaluate();
  const exportSettings = async () => JSON.stringify(await (await fetch(get('export').href)).json());
  const selectFile = text => {
    get('import-file').files = [new Blob([text], {type: 'application/json'})];
    return get('import-file').fire('change');
  };

  assert.equal(get('preset').checked, false);
  assert.equal(await exportSettings(), initialJSON);
  await selectFile(importedJSON);
  assert.equal(get('preview').hidden, false);
  assert.deepEqual(Array.from(get('effective-hosts').children, row => row.textContent),
    ['sberbank.ru', 'service.example.ru']);
  assert.equal(await exportSettings(), initialJSON);
  get('cancel').fire('click');
  await get('apply').fire('click');
  assert.equal(applyCount, 0);

  await selectFile(importedJSON);
  await selectFile('invalid');
  assert.equal(get('preview').hidden, true);
  assert.equal(get('status').textContent, 'Ошибочные настройки');

  await selectFile(importedJSON);
  await get('apply').fire('click');
  assert.equal(applyCount, 1);
  assert.equal(get('preset').checked, true);
  assert.equal(await exportSettings(), importedJSON);
  assert.match(get('status').textContent, /Перезапуск не нужен/);
});
