'use strict';

const byId = (id) => document.getElementById(id);
function selectAppView(name) {
  if(name!=='experiment') window.dispatchEvent(new Event('leave-experiment'));
  for (const section of ['review', 'lab', 'hub', 'experiment']) {
    byId(`${section}-view`).hidden = section !== name;
    byId(`${section}-tab`).setAttribute('aria-pressed', String(section === name));
  }
}
const form = byId('review-form');
const report = byId('report');
const historyKey = 'tft-review.rounds.v1';
const phases = ['미지정', '전투 전', '전투 중', '전투 후'];
const imageTypes = new Set(['image/png', 'image/jpeg', 'image/webp']);
let captures = [];
let archive = loadArchive();
let activeRound = null;
let configured = false;

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function setStatus(message, error = false) {
  byId('status').textContent = message;
  byId('status').classList.toggle('error', error);
}

function loadArchive() {
  try {
    const saved = JSON.parse(localStorage.getItem(historyKey) || '[]');
    return Array.isArray(saved) ? saved.filter((entry) => entry?.id && entry.review?.boards) : [];
  } catch {
    return [];
  }
}

function storeArchive() {
  try {
    localStorage.setItem(historyKey, JSON.stringify(archive));
    return true;
  } catch {
    return false;
  }
}

function renderArchive() {
  const list = byId('history');
  list.replaceChildren();
  list.className = 'history-list';
  if (!archive.length) list.append(element('p', '분석을 마친 라운드가 여기에 표시됩니다.', 'fine'));
  const matches = new Map();
  for (const entry of archive) {
    if (!matches.has(entry.match)) matches.set(entry.match, []);
    matches.get(entry.match).push(entry);
  }
  for (const [match, entries] of matches) {
    const group = element('div', '', 'round-group');
    if (match || matches.size > 1) group.append(element('h3', match || '이름 없는 경기'));
    if (match) entries.sort((a, b) => roundOrder(a.review) - roundOrder(b.review));
    for (const entry of entries) {
      const button = element('button', '', 'round');
      button.type = 'button';
      button.setAttribute('aria-current', String(entry.id === activeRound));
      button.append(element('span', roundLabel(entry.review)), element('small', entry.review.verdict));
      button.addEventListener('click', () => selectRound(entry));
      group.append(button);
    }
    list.append(group);
  }
}

function roundOrder(review) {
  const stage = /^(\d+)-(\d+)$/.exec(review.state.stage?.trim());
  return stage ? Number(stage[1]) * 100 + Number(stage[2]) : 10000;
}

function selectRound(entry) {
  activeRound = entry.id;
  renderArchive();
  renderReport(entry.review, entry);
}

function renderPreviews() {
  byId('previews').replaceChildren();
  captures.forEach((capture, index) => {
    const row = element('div', '', 'preview');
    const image = element('img');
    image.src = capture.url;
    image.alt = '';
    const label = element('label');
    const name = element('span', `${index + 1}. ${capture.file.name}`);
    name.title = capture.file.name;
    const phase = element('select');
    phase.setAttribute('aria-label', `캡처 ${index + 1} 시점`);
    for (const option of phases) phase.append(element('option', option));
    phase.value = capture.phase;
    phase.addEventListener('change', () => { capture.phase = phase.value; });
    label.append(name, phase);
    const remove = element('button', '×', 'remove');
    remove.type = 'button';
    remove.setAttribute('aria-label', `캡처 ${index + 1} 제거`);
    remove.addEventListener('click', () => {
      URL.revokeObjectURL(capture.url);
      captures = captures.filter((item) => item !== capture);
      renderPreviews();
    });
    row.append(image, label, remove);
    byId('previews').append(row);
  });
}

function addFiles(files) {
  if (byId('submit').disabled) return;
  byId('manual-entry').open = true;
  const problems = new Set();
  for (const file of files) {
    if (!imageTypes.has(file.type)) {
      problems.add('PNG, JPG, WebP만 올릴 수 있습니다.');
      continue;
    }
    if (file.size > 5 * 1024 * 1024) {
      problems.add('5MB를 초과한 캡처는 추가할 수 없습니다.');
      continue;
    }
    if (captures.length === 3) {
      problems.add('캡처는 최대 3장까지 추가할 수 있습니다.');
      break;
    }
    captures.push({file, phase: '미지정', url: URL.createObjectURL(file)});
  }
  setStatus([...problems].join(' '), problems.size > 0);
  renderPreviews();
}

function section(title, className = '') {
  const panel = element('section', '', `panel ${className}`);
  panel.append(element('h2', title));
  return panel;
}

function line(label, value) {
  const row = element('p');
  row.append(element('strong', `${label} `), document.createTextNode(value || '미확인'));
  return row;
}

function renderBoard(title, board, opponent = false) {
  const panel = element('section', '', opponent ? 'board opponent' : 'board');
  panel.append(element('h3', title), element('p', [board.coverage, board.source].filter(Boolean).join(' · '), 'fine board-source'));
  const grid = element('div', '', 'hex-board');
  grid.setAttribute('aria-hidden', 'true');
  const units = new Map();
  const positions = (board.coverage === '미확인' ? [] : board.units).filter(({row, column, name}) =>
    Number.isInteger(row) && row >= 1 && row <= 4 && Number.isInteger(column) && column >= 1 && column <= 7 && name);
  for (const unit of positions) units.set(`${unit.row}-${unit.column}`, unit);
  for (let row = 1; row <= 4; row += 1) {
    const strip = element('div', '', 'hex-row');
    strip.append(element('small', `${row}열`));
    for (let column = 1; column <= 7; column += 1) {
      const unit = units.get(`${row}-${column}`);
      const color = unit ? 'occupied' : board.coverage === '확인 가능' ? '' : 'unknown';
      const key = unit ? [...unit.name].slice(0, 2).join('') : '';
      const tile = element('span', key, `hex-cell ${color}`);
      if (unit) tile.title = `${unit.name}${unit.detail ? ` · ${unit.detail}` : ''}`;
      if (unit?.portrait) {
        const portrait = element('img', '', 'review-portrait');
        portrait.alt = '';
        portrait.addEventListener('error', () => { portrait.remove(); tile.textContent = key; }, {once: true});
        portrait.src = unit.portrait;
        tile.replaceChildren(portrait);
      }
      strip.append(tile);
    }
    grid.append(strip);
  }
  panel.append(grid);
  const legend = element('div', '', 'board-list');
  if (!units.size) legend.append(element('p', '확인된 배치가 없습니다.'));
  for (const unit of units.values()) {
    const row = element('p', `${unit.row}열 ${unit.column}칸 · `);
    if (unit.unitId) {
      const button = element('button', unit.name, 'inline-unit');
      button.type = 'button';
      button.addEventListener('click', () => Lab.openUnit(unit.name, unit.unitId));
      row.append(button);
    } else {
      row.append(document.createTextNode(unit.name));
    }
    if (unit.stars) row.append(document.createTextNode(` ${unit.stars}성`));
    if (unit.itemNames?.length) row.append(document.createTextNode(` · ${unit.itemNames.join(', ')}`));
    if (!unit.unitId || !unit.stars) row.append(element('small',' · 기물 또는 성급 미확인'));
    if (!unit.items?.length || unit.items.length < (unit.itemNames?.length || 0))
      row.append(element('small',' · 장비 미확인'));
    if (unit.detail) row.append(document.createTextNode(` · ${unit.detail}`));
    legend.append(row);
  }
  panel.append(legend);
  return panel;
}

function roundLabel(data) {
  const {stage} = data.state;
  return stage && stage !== '미확인' ? `${stage} 라운드` : '라운드 미확인';
}

function renderReport(data, entry = null, example = !entry, gearSource = null) {
  const cloud = data.analysisProvider === 'cloud';
  const compact = cloud || data.analysisProvider === 'local';
  const verdictTone = {승리: 'win', 패배: 'loss'}[data.verdict] || '';
  const heading = section(example ? `예시 · ${roundLabel(data)}` : roundLabel(data));
  const header = element('div', '', 'report-head');
  header.append(heading.firstChild, element('span', `${data.verdict} · 확신 ${data.confidence}`, `badge ${verdictTone}`));
  heading.append(header, element('p', data.summary, 'summary'));
  const metrics = element('div', '', 'metrics');
  for (const [key, label] of Object.entries({health: '체력', gold: '골드', level: '레벨'})) {
    const metric = element('div', '', 'metric');
    metric.append(element('small', label), element('strong', data.state[key] || '미확인'));
    metrics.append(metric);
  }
  if (data.streak && data.streak !== '미확인') {
    const streak = element('div', '', 'metric');
    streak.append(element('small', '교전 전 → 종료 · 추정'),
      element('strong', data.streak + ' → ' + (data.endStreak || '미확인')));
    metrics.append(streak);
  }
  heading.append(metrics);
  if (data.analysisModel && Array.isArray(data.perspectives)) {
    const method = element('details', '', 'context');
    const local = data.analysisProvider === 'local';
    method.append(element('summary', 'AI 분석 근거 · ' + (cloud ? '공용 AI / ' : local ? '이 PC / ' : 'OpenAI / ') + data.analysisModel),
      element('p', cloud ? 'PC에서 추정한 위치와 연승·연패 등 숫자로 공용 AI가 배치 연습을 고릅니다. 캡처 원본은 전송하지 않습니다. 골드 운용은 조건별 안내입니다.' : local ? '화면에서 체력 막대와 연승·연패 표시를 읽습니다. 교전 후보가 있으면 이 PC의 AI가 배치 연습을 고릅니다. 골드 운용은 조건별 비교입니다.' :
        '모델이 캡처의 플레이어 표시와 기물 위치를 읽고 패치 목록과 대조합니다. 정찰하거나 시점을 확인할 수 없는 장면은 실제 상대 배치에서 제외합니다.', 'fine'));
    if (compact) method.append(element('p',
      (data.gear?.priority ? '공용 AI가 장비 유형별 개수로 점검 항목을 골랐습니다. ' : '') +
      '장비 배분은 이 PC에서 아이콘을 대조하고 패치별 효과와 역할 규칙으로 비교합니다. 시뮬레이션으로 승패를 검증한 결과는 아닙니다.', 'fine'));
    for (const frame of data.perspectives) {
      method.append(line('캡처 ' + frame.number + ' · ' + frame.view, frame.basis));
    }
    heading.append(method);
  }
  const firstAction = data.adjustments?.[0];
  if (firstAction) {
    const takeaway = element('div', '', 'analysis-notice');
    takeaway.append(element('strong', '다음 라운드 · ' + firstAction.action), element('p', firstAction.reason));
    heading.append(takeaway);
  }
  if (entry) {
    const note = element('div', '', 'report-note');
    const remove = element('button', '이 라운드 삭제', 'remove');
    remove.type = 'button';
    remove.addEventListener('click', () => {
      if (!window.confirm('이 라운드의 저장된 분석 결과를 삭제할까요?')) return;
      archive = archive.filter((item) => item.id !== entry.id);
      if (!storeArchive()) setStatus('브라우저 저장소에 삭제를 반영하지 못했습니다.', true);
      activeRound = null;
      if (archive.length) selectRound(archive[0]);
      else { renderArchive(); showEmpty(); }
    });
    note.append(remove);
    heading.append(note);
  }

  const boards = section('전투 시작 배치', 'board-section');
  boards.append(element('p', '양쪽 모두 1열이 최전열입니다. 빗금은 확인하지 못한 칸입니다.', 'fine'));
  const pair = element('div', '', 'board-pair');
  pair.append(renderBoard('내 덱', data.boards.own), renderBoard('상대 덱', data.boards.opponent, true));
  boards.append(pair);
  const experimentButton=element('button','이 교전 실험하기','primary');
  experimentButton.type='button';
  experimentButton.onclick=()=>ExperimentView.review(data,entry,example,gearSource);
  boards.append(experimentButton,element('small','  관찰한 양쪽 배치와 장비를 확인한 뒤 복사합니다.'));
  if (entry || data.catalogRevision) {
    const labActions = element('div', '', 'battle-actions');
    const toLab = element('button', '이 배치를 연구실에서 열기', 'secondary');
    toLab.type = 'button';
    toLab.addEventListener('click', () => Lab.importReview(data));
    labActions.append(toLab);
    boards.append(labActions);
  }

  const factors = section(compact ? '배치 실험 · 확인할 점' : '승패 요인');
  const factorGrid = element('div', '', 'result-grid');
  for (const factor of data.factors) {
    const tile = element('article', '', 'tile');
    tile.append(element('h3', factor.title), element('p', factor.explanation), element('p', `확신 ${factor.confidence}`));
    factorGrid.append(tile);
  }
  if (!data.factors.length) factorGrid.append(element('p', '승패 요인을 분석할 근거가 부족합니다.', 'subtle'));
  factors.append(factorGrid);

  const decks = section('가능했던 덱 전환');
  const deckGrid = element('div', '', 'deck-grid');
  for (const deck of data.decks) {
    const tile = element('article', '', 'tile');
    tile.append(element('h3', deck.name), line('맞는 점', deck.fit), line('전환 부담', deck.pivot_cost), line('필요 조건', deck.requirements));
    deckGrid.append(tile);
  }
  if (!data.decks.length) deckGrid.append(element('p', '보유 기물·아이템이나 덱 후보를 추가하면 전환 가능성을 비교할 수 있습니다.', 'subtle'));
  decks.append(deckGrid);

  const economy = section('골드 운용 비교');
  economy.append(line(data.economy.best === '판단 보류' ? '판단 보류' : `${data.economy.best} 우세`, data.economy.reason));
  economy.lastChild.className = 'reason';
  const econGrid = element('div', '', 'economy-grid');
  for (const [key, name] of Object.entries({save: '저축', reroll: '리롤', level: '레벨업'})) {
    const option = data.economy[key];
    const tile = element('article', '', data.economy.best === name ? 'tile best' : 'tile');
    tile.append(element('h3', name), line('이득', option.benefit), line('위험', option.risk), line('유리했던 조건', option.when));
    econGrid.append(tile);
  }
  economy.append(econGrid);

  const next = section('다음 라운드에서 바꿀 점');
  for (const advice of data.adjustments || []) {
    const tile = element('article', '', 'tile');
    tile.append(element('h3', advice.action), element('p', advice.reason), line('적용 조건', advice.condition));
    next.append(tile);
  }

  const evidence = section('근거와 확인할 정보');
  const evidenceList = element('ul', '', 'detail-list');
  for (const item of data.evidence) evidenceList.append(element('li', `${item.fact} (${item.source})`));
  for (const item of data.unknowns) evidenceList.append(element('li', `추가 확인 · ${item}`));
  if (!evidenceList.children.length) evidenceList.append(element('li', '확인된 정보가 없습니다.'));
  evidence.append(evidenceList);
  const shortcuts = element('nav', '', 'report-jumps');
  shortcuts.setAttribute('aria-label', '분석 항목으로 이동');
  if (compact) {
    for (const metric of [...metrics.children]) {
      if (metric.lastChild.textContent === '미확인') metric.remove();
    }
    if (!metrics.children.length) metrics.remove();
    const verify = element('div', '', 'battle-actions');
    verify.append(experimentButton, element('small', '시작 배치·착용자 미확인 · 원본과 대조해 직접 입력하세요.'));
    heading.append(verify);
    report.replaceChildren(heading, factors, economy, evidence);
    if (data.gear || (gearSource && data.factors?.length)) {
      const gearPanel = element('section', '', 'panel gear-review');
      heading.after(gearPanel);
      GearAdvice.review(gearPanel, data, gearSource);
    }
    return;
  }
  for (const [name, target] of [['배치', boards], ['승패 요인', factors], ['덱 전환', decks], ['골드 운용', economy]]) {
    const button = element('button', name, 'secondary');
    button.type = 'button';
    button.addEventListener('click', () => { target.tabIndex = -1; target.focus(); target.scrollIntoView({block:'start'}); });
    shortcuts.append(button);
  }
  heading.append(shortcuts);
  report.replaceChildren(heading, boards, factors, decks, economy);
  if (data.adjustments?.length) report.append(next);
  report.append(evidence);
}

function showEmpty() {
  const empty = element('section', '', 'panel empty');
  const icon = element('span', '◈');
  icon.setAttribute('aria-hidden', 'true');
  empty.append(icon, element('h2', '첫 라운드를 복기해 보세요'), element('p', '양쪽의 전투 시작 배치와 결과 캡처를 함께 올리면 더 자세히 비교할 수 있습니다.'));
  report.replaceChildren(empty);
}

function readImage(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('캡처 파일을 읽지 못했습니다.'));
    reader.readAsDataURL(file);
  });
}

byId('files').addEventListener('change', ({target}) => {
  addFiles(target.files);
  target.value = '';
});
const drop = byId('drop');
drop.addEventListener('dragover', (event) => { event.preventDefault(); drop.classList.add('drag'); });
drop.addEventListener('dragleave', () => drop.classList.remove('drag'));
drop.addEventListener('drop', (event) => {
  event.preventDefault();
  drop.classList.remove('drag');
  addFiles(event.dataTransfer.files);
});
document.addEventListener('paste', (event) => {
  const files = event.clipboardData?.files;
  if (files?.length && !event.target.closest('input, textarea, [contenteditable]')) {
    event.preventDefault();
    addFiles(files);
  }
});

byId('demo').addEventListener('click', async () => {
  try {
    const response = await fetch('/demo.json');
    if (!response.ok) throw new Error();
    const demo = await response.json();
    activeRound = null;
    renderArchive();
    renderReport(demo);
    report.focus();
  } catch {
    setStatus('예시를 불러오지 못했습니다.', true);
  }
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!captures.length) return setStatus('라운드 캡처를 한 장 이상 올려 주세요.', true);
  const apiKey = byId('api-settings').hidden ? '' : byId('api-key').value.trim();
  if (!apiKey && !configured) {
    byId('api-settings').open = true;
    byId('api-key').focus();
    return setStatus('실제 캡처 분석에는 OpenAI API 키가 필요합니다.', true);
  }
  const details = Object.fromEntries(new FormData(form));
  const match = byId('match').value.trim();
  const submit = byId('submit');
  const inputControls = [...form.querySelectorAll('input, select, textarea, button')];
  for (const control of inputControls) control.disabled = true;
  report.setAttribute('aria-busy', 'true');
  submit.textContent = '분석 중…';
  setStatus('캡처에서 배치와 경기 정보를 읽고 있습니다.');
  try {
    const images = await Promise.all(captures.map(async ({file, phase}) => ({phase, data: await readImage(file)})));
    const response = await fetch('/api/review', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({captures: images, details, apiKey}),
      signal: AbortSignal.timeout(330000),
    });
    const review = await response.json();
    if (!response.ok) throw new Error(review.error || '분석을 완료하지 못했습니다.');
    const entry = {id: crypto.randomUUID(), match, review};
    archive.unshift(entry);
    const saved = storeArchive();
    selectRound(entry);
    setStatus(saved ? '분석을 저장했습니다. 캡처를 추가해 다른 라운드를 복기할 수 있습니다.' : '분석을 마쳤습니다. 브라우저 저장소를 사용할 수 없어 이 창에만 표시됩니다.');
    for (const capture of captures) URL.revokeObjectURL(capture.url);
    captures = [];
    renderPreviews();
    for (const key of ['stage', 'result', 'health', 'gold', 'level', 'notes']) form.elements.namedItem(key).value = '';
    report.focus();
  } catch (error) {
    setStatus(error.name === 'TimeoutError' ? '분석 시간이 초과됐습니다. 다시 시도해 주세요.' : error.message, true);
  } finally {
    report.removeAttribute('aria-busy');
    for (const control of inputControls) control.disabled = false;
    submit.textContent = '라운드 분석';
  }
});

if (archive.length) selectRound(archive[0]);
else { renderArchive(); showEmpty(); }

fetch('/api/config').then((response) => response.json()).then((config) => {
  configured = config.configured;
  if (configured) byId('api-help').textContent = '환경 변수에 API 키가 설정되어 있습니다. 여기에 입력한 키는 이 창에서만 사용됩니다. 캡처는 분석할 때 OpenAI로 전송됩니다.';
}).catch(() => {});
