const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = readFileSync(path.join(__dirname, '../docs/store.js'), 'utf8');

function simulate(content) {
  const slots = {};
  const fields = {
    'meta[name="hexnote-store-id"]': { content },
    '.actions .primary': { replaceWith(a) { slots.top = a; } },
    '.download-options .primary': { before(a) { slots.bottom = a; } },
    '.download-note': { textContent: '설치 전 보안 안내 · 친구 베타 테스트' },
    '.download-options small': {}, '#install-guide': {}, '#update-guide': {}
  };
  vm.runInNewContext(source, {
    document: {
      querySelector: s => fields[s],
      createElement: () => ({ append(img) { this.img = img; }, cloneNode() { return {...this}; } })
    },
    Image: class { constructor() { slots.img = this; } }
  });
  return { slots, fields };
}

test('Stay on classic downloads until a valid public ID and a loaded badge exist', () => {
  for (const id of ['', '000000000000', 'https://example.com', 'wrong']) {
    assert.deepEqual(simulate(id).slots, {});
  }
  const { slots, fields } = simulate('9TEST1234567');
  assert.equal(slots.top, undefined);
  assert.equal(slots.bottom, undefined);
  assert.equal(slots.img.src, 'https://get.microsoft.com/images/ko%20dark.svg');
  slots.img.onload();
  for (const link of [slots.top, slots.bottom]) {
    assert.equal(link.href, 'https://get.microsoft.com/installer/download/9TEST1234567?referrer=appbadge');
    assert.equal(link.target, '_self');
  }
  assert.equal(fields['.download-options .primary'].className, 'classic-setup');
  assert.match(fields['.download-note'].textContent, /친구 베타 테스트/);
  assert.match(fields['.download-options small'].textContent, /GitHub 배포 EXE/);
  assert.match(fields['#update-guide'].textContent, /Microsoft Store/);
});
