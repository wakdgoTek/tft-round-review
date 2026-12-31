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
const phases = ['미지정', '전투 전', '전투 중', '전투 후'];
const imageTypes = new Set(['image/png', 'image/jpeg', 'image/webp']);
let captures = [];
// Manual screenshots and their reports live only for this view.
let archive = [];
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

// Older reviews store the same placement template as a full sentence.
// Keep custom advice intact and retain the source wording under evidence.
function placementSummary(text) {
  const found=/^체력 막대 기준으로 아군 전열의 중심은 (왼쪽|중앙|오른쪽), 후열은 (왼쪽|중앙|오른쪽)입니다\. 상대는 (왼쪽|중앙|오른쪽)에 무게를 뒀습니다\.$/.exec(text);
  if(!found)return text;
  const [,front,back,enemy]=found;
  if(front===back && front===enemy)return `양쪽 모두 ${front}에 집중한 것으로 보여요.`;
  if(front===back)return `내 전열과 후열은 ${front}, 상대는 ${enemy}에 집중한 것으로 보여요.`;
  return `내 전열은 ${front}, 후열은 ${back}에 있었고 상대는 ${enemy}에 집중한 것으로 보여요.`;
}

function renderReport(data, entry = null, example = !entry, gearSource = null) {
  const cloud = data.analysisProvider === 'cloud';
  const compact = cloud || data.analysisProvider === 'local';
  const estimate = gearSource?.estimate;
  const streakHold = gearSource?.streakHold;
  const verdict = estimate?.verdict || data.verdict;
  const verdictTone = {승리: 'win', 패배: 'loss'}[verdict] || '';
  const heading = section(example ? `예시 · ${roundLabel(data)}` : roundLabel(data));
  const header = element('div', '', 'report-head');
  header.append(heading.firstChild, element('span', estimate ? verdict + ' 추정 · 다음 라운드 근거' : `${verdict} · 확신 ${data.confidence}`, `badge ${verdictTone}`));
  const summary=data.viewBlocked ? data.summary : placementSummary(data.summary);
  heading.append(header, element('p', summary, 'summary'));
  const metrics = element('div', '', 'metrics');
  for (const [key, label] of Object.entries({health: '체력', gold: '골드', level: '레벨'})) {
    const metric = element('div', '', 'metric');
    const health=key==='health'?Lessons.healthInfo(data):null;
    metric.append(element('small', label), element('strong', health?.label ?? String(data.state[key] ?? '미확인'),
      health?.estimated?'hp-estimate':''));
    metrics.append(metric);
  }
  if (data.streak && data.streak !== '미확인') {
    const compare = gearSource?.compareStreak && (estimate || data.endStreak) && compact;
    const streak = element(compare ? 'button' : 'div', '', 'metric');
    if (compare) {
      streak.type = 'button';
      streak.onclick = gearSource.compareStreak;
      streak.classList.add('compare-streak');
      streak.title = '연속 기록 캡처 비교';
    }
    if(streakHold)streak.title=streakHold;
    streak.append(element('small', compare ? '연속 기록 비교 ↗' : '연속 기록 추정'),
      element('strong', streakHold ? '판정 보류' : data.streak + ' → ' + (estimate?.streak || data.endStreak || '미확인')));
    metrics.append(streak);
  }
  heading.append(metrics);
  // Only a saved per-round signal establishes a fallback. A user can also
  // choose the built-in review directly, or change providers after the game.
  const fallback = !data.viewBlocked && data.analysisProvider === 'local' && data.builtin === true &&
    data.analysisModel === '배치 규칙 · 온라인 코칭 이용 불가';
  if (data.analysisModel && Array.isArray(data.perspectives)) {
    const method = element('details', '', 'context analysis-method');
    const local = data.analysisProvider === 'local';
    const checkedOnly = compact && data.analysisModel === '화면 확인만 수행';
    const provider = data.builtin ? '기본 복기' : cloud ? '온라인 복기' : local ? '내 PC' : 'OpenAI';
    const methodLabel = data.viewBlocked ? '시점 확인' : checkedOnly ? data.analysisModel :
      provider + ' · ' + (fallback ? '배치 규칙' : data.analysisModel);
    method.append(element('summary', '분석 방법과 참고 장면'),
      element('small', methodLabel),
      element('p', data.viewBlocked ? data.viewBlockedReason || '접힌 상점이 감지된 장면은 자동 복기에서 제외했습니다. 이 구간의 캡처는 AI에 보내지 않았습니다.' :
        checkedOnly ? '교전 장면을 확인할 수 없어 이 라운드의 배치 추천을 보류했어요.' :
        data.builtin ? '이 PC에서 체력 막대, 전열 간격과 연승·연패 표시를 읽고 위치에 맞는 연습을 고릅니다. 생성형 AI를 사용하지 않습니다.' : cloud ? '기물 위치와 연승·연패 등 경기 수치를 토대로 배치 연습을 추천합니다. 분석 서버에 캡처 원본은 전송하지 않습니다. 골드 운용은 조건별 안내입니다.' : local ? '화면에서 체력 막대와 연승·연패 표시를 읽습니다. 교전 후보가 있으면 이 PC의 AI가 배치 연습을 고릅니다. 골드 운용은 조건별 비교입니다.' :
        '모델이 캡처의 플레이어 표시와 기물 위치를 읽고 패치 목록과 대조합니다. 정찰하거나 시점을 확인할 수 없는 장면은 실제 상대 배치에서 제외합니다.', 'fine'));
    if (compact && !data.viewBlocked && !checkedOnly) method.append(element('p',
      (data.gear?.priority ? '장비 유형별 개수로 점검 항목을 골랐습니다. ' : '') +
      '장비 배분은 이 PC에서 아이콘을 대조하고 패치별 효과와 역할 규칙으로 비교합니다. 시뮬레이션으로 승패를 검증한 결과는 아닙니다.', 'fine'));
    for (const frame of data.perspectives) {
      method.append(line('캡처 ' + frame.number + ' · ' + frame.view, frame.basis));
    }
    heading.append(method);
  }
  const firstAction = data.adjustments?.[0];
  if (firstAction) {
    const takeaway = element('div', '', 'analysis-notice');
    takeaway.dataset.roundAdvice='true';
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
      activeRound = null;
      if (archive.length) selectRound(archive[0]);
      else { renderArchive(); showEmpty(); }
    });
    note.append(remove);
    heading.append(note);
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
  // Old archived reports can retain an automatic streak-based spending tip.
  // Preserve custom advice and the raw readings in the evidence view.
  const automaticFlow=compact && data.economy.best==='판단 보류' &&
    /^(?:교전 전 \d+연[승패]|이번 (?:승리|패배)로 \d+연[승패]|연[승패] 중입니다\.)/.test(data.economy.reason);
  economy.append(line(data.economy.best === '판단 보류' ? '판단 보류' : `${data.economy.best} 우세`,
    streakHold && automaticFlow ? streakHold+' 남은 체력과 대기석을 기준으로 비교해 보세요.' : data.economy.reason));
  economy.lastChild.className = 'reason';
  const econGrid = element('div', '', 'economy-grid');
  for (const [key, name] of Object.entries({save: '저축', reroll: '리롤', level: '레벨업'})) {
    const option = data.economy[key];
    const tile = element('article', '', data.economy.best === name ? 'tile best' : 'tile');
    tile.append(element('h3', name), line('이득', option.benefit), line('위험', option.risk), line('유리했던 조건', option.when));
    econGrid.append(tile);
  }
  economy.append(econGrid);
  const learn = element('button', '이 라운드로 골드·체력 계산하기', 'secondary lesson-review');
  learn.type = 'button';
  learn.addEventListener('click', () => Lessons.open('economy', {
    ...data.state, health:Lessons.healthInfo(data).estimated?null:data.state.health
  }));
  economy.append(learn);

  const next = section('다음 라운드에서 바꿀 점');
  next.dataset.roundActions='true';
  for (const advice of data.adjustments || []) {
    const tile = element('article', '', 'tile');
    tile.append(element('h3', advice.action), element('p', advice.reason), line('적용 조건', advice.condition));
    next.append(tile);
  }

  const evidence = section('근거와 확인할 정보');
  if (fallback) evidence.append(line('기본 복기로 전환', '온라인 코칭을 이용할 수 없어 이 PC에서 배치 규칙으로 연습을 골랐어요.'));
  const evidenceList = element('ul', '', 'detail-list');
  if(summary!==data.summary)evidenceList.append(element('li',data.summary));
  if (estimate) evidenceList.append(element('li', '종료 표시가 없어 교전 전 ' + data.streak + '에서 ' +
    estimate.stage + ' 시작 ' + estimate.streak + '로 바뀐 기록을 근거로 ' + verdict + '로 추정했습니다.'));
  for (const item of data.evidence) evidenceList.append(element('li', `${item.fact} (${item.source})`));
  for (const item of data.unknowns) evidenceList.append(element('li', `추가 확인 · ${item}`));
  if (!evidenceList.children.length) evidenceList.append(element('li', '확인된 정보가 없습니다.'));
  evidence.append(evidenceList);
  const info = section('핵심 복기', 'round-brief');
  for (const child of [...heading.children]) {
    if (child.classList.contains('analysis-method') && !data.viewBlocked) evidence.append(child);
    else if (child!==header && child!==metrics) info.append(child);
  }
  for (const metric of [...metrics.children]) {
    if (metric.lastChild.textContent==='미확인') metric.remove();
  }
  if(!metrics.children.length) metrics.remove();
  if(data.economy.best!=='판단 보류') info.append(line('골드 운용',data.economy.best));
  const sections = [[compact?'배치 조언':'승패 요인',factors]];
  if(!compact || data.decks.length) sections.push(['덱 전환',decks]);
  sections.push(['골드 운용',economy]);
  if(data.adjustments?.length) sections.push(['다음 선택',next]);
  sections.push(['분석 근거',evidence]);
  let nav=gearSource?.navigation;
  if(entry?.match){
    const rounds=archive.filter(r=>r.match===entry.match).sort((a,b)=>roundOrder(a.review)-roundOrder(b.review));
    const i=rounds.indexOf(entry);
    if(i>=0 && rounds.length>1){
      nav=element('div','','round-navigation');
      for(const delta of [-1,1]){
        const btn=element('button',delta<0?'‹':'›','secondary');
        btn.type='button';
        btn.setAttribute('aria-label',delta<0?'이전 라운드':'다음 라운드');
        btn.disabled=!rounds[i+delta];
        btn.onclick=()=>selectRound(rounds[i+delta]);
        if(delta>0)nav.append(element('span',(i+1)+' / '+rounds.length));
        nav.append(btn);
      }
    }
  }
  ReviewBoard.mount(report,data,{entry,example,source:gearSource,heading,info,nav,sections});
}

function showEmpty() {
  const empty = element('section', '', 'panel empty');
  Studio.welcome(empty);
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
    selectRound(entry);
    setStatus('수동 복기는 현재 화면에서만 표시돼요. 앱을 닫거나 새로고침하면 사라집니다.');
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
  if (!byId('recorder-panel').hidden) return;
  configured = config.configured;
  if (configured) byId('api-help').textContent = '환경 변수에 API 키가 설정되어 있습니다. 여기에 입력한 키는 이 창에서만 사용됩니다. 캡처는 분석할 때 OpenAI로 전송됩니다.';
}).catch(() => {});
