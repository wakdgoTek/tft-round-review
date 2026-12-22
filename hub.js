'use strict';

(() => {
  const platform = byId('hub-platform');
  const matchPatch = byId('hub-history-patch');
  const metaPatch = byId('hub-meta-patch');
  const metaStatus = byId('hub-meta-status');
  const historyStatus = byId('hub-history-status');
  let history;
  let tierData;
  let currentMatch;
  let portraitRequest;
  let overviewRequest = 0;
  let ownedId = '';
  const settingsKey = 'tft-review.last-riot-id';

  async function request(path, data) {
    const settings = data ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)} : {};
    const response = await fetch(path, {...settings, signal: AbortSignal.timeout(120000)});
    const value = await response.json();
    if (!response.ok) throw new Error(value.error || '요청을 처리하지 못했습니다.');
    return value;
  }

  function button(text, callback, className = 'secondary') {
    const control = element('button', text, className);
    control.type = 'button';
    control.addEventListener('click', callback);
    return control;
  }

  function dateFor(game) {
    return game.timestamp && !Number.isNaN(new Date(game.timestamp).getTime())
      ? new Date(game.timestamp).toLocaleString('ko-KR', {dateStyle: 'short', timeStyle: 'short'}) : '시간 미확인';
  }

  function metric(label, value) {
    const tile = element('div', '', 'metric');
    tile.append(element('small', label), element('strong', String(value)));
    return tile;
  }

  function lineup(units) {
    const group = element('div', '', 'lineup');
    portraitRequest ??= request('/api/armory').then((data) => data.portraits).catch(() => ({}));
    for (const unit of units) {
      const token = element('span', '', 'lineup-token');
      token.title = `${unit.name}${unit.itemNames?.length ? ' · ' + unit.itemNames.join(', ') : ''}`;
      portraitRequest.then((portraits) => {
        const art = portraits[unit.id];
        if (!art || !token.isConnected) return;
        const portrait = element('img');
        portrait.src = art;
        portrait.alt = '';
        portrait.loading = 'lazy';
        portrait.addEventListener('error', () => { portrait.hidden = true; });
        token.prepend(portrait);
      });
      token.append(element('span', unit.name));
      if (unit.itemNames?.length) token.classList.add('lineup-equipped');
      group.append(token);
    }
    return group;
  }

  function changeHistoryPatch() {
    if (!history) return;
    const games = history.matches.filter((game) => !matchPatch.value || game.patch === matchPatch.value);
    const placements = games.map((game) => game.placement).filter((placement) => Number.isInteger(placement) && placement >= 1 && placement <= 8);
    const total = placements.length;
    const rate = (count) => total ? `${(100 * count / total).toFixed(1)}%` : '—';
    const counts = Array.from({length: 8}, (_, i) => placements.filter((placement) => placement === i + 1).length);
    byId('hub-stats').replaceChildren(metric('조회 경기', games.length), metric('평균 순위', total ? (placements.reduce((a, b) => a + b, 0) / total).toFixed(2) : '—'),
      metric('상위 4위', rate(counts.slice(0, 4).reduce((a, b) => a + b, 0))), metric('1위', rate(counts[0])));
    const list = byId('hub-matches');
    list.replaceChildren();
    if (!games.length) {
      list.append(element('p', '표시할 경기가 없습니다.', 'fine'));
      return;
    }
    const graph = element('div', '', 'placement-graph');
    counts.forEach((count, index) => {
      const bar = element('meter');
      bar.min = 0;
      bar.max = Math.max(1, ...counts);
      bar.value = count;
      bar.title = `${index + 1}위 ${count}회`;
      bar.setAttribute('aria-label', bar.title);
      const col = element('div');
      col.append(bar, element('small', `${index + 1}위`));
      graph.append(col);
    });
    list.append(graph);
    for (const game of games) {
      const line = button('', () => openMatch(game), 'round match-row');
      const rank = element('strong', game.placement ? `${game.placement}위` : '미확인', 'placement-stamp');
      if (game.placement === 1) rank.classList.add('placement-first');
      else if (game.placement && game.placement <= 4) rank.classList.add('placement-top');
      const label = element('span', `${game.patch} · ${game.queue === 1100 ? '랭크' : '기타 모드'} · ${dateFor(game)}`);
      line.append(rank, label, element('small', '복기 ›'));
      list.append(line);
    }
  }

  function reviewSection(title, values) {
    const section = element('div');
    section.append(element('h3', title));
    if (values?.length) {
      const list = element('ul', '', 'detail-list');
      for (const value of values) list.append(element('li', value));
      section.append(list);
    }
    return section;
  }

  async function openMatch(game) {
    currentMatch = game;
    const report = byId('hub-review');
    report.hidden = false;
    const metrics = element('div', '', 'hub-metrics');
    for (const [label, value] of [['순위', game.placement], ['최종 레벨', game.level], ['남은 골드', game.gold], ['플레이어 피해', game.damage]]) {
      metrics.append(metric(label, value ?? '미확인'));
    }
    const roster = element('div', '', 'hub-match-units');
    for (const unit of game.units) {
      const label = `${unit.name} ${unit.stars}성${unit.itemNames.length ? ` · ${unit.itemNames.join(', ')}` : ''}`;
      roster.append(element('span', label, 'badge'));
    }
    const actions = element('div', '', 'hub-buttons');
    if (game.units.length) actions.append(button('최종 조합 연구실에서 열기', () => Lab.loadDeck({title: '최종 조합', units: game.units})));
    const ai = element('section', '', 'hub-panel');
    ai.setAttribute('aria-live', 'polite');
    ai.append(element('h3', 'AI 복기'), element('p', '경기 자료로 복기를 불러오고 있습니다…', 'subtle'));
    report.replaceChildren(element('h2', `${history.name}#${history.tag} · 경기 복기`), element('p', `${game.patch} · ${dateFor(game)}`, 'fine'),
      metrics, roster, actions, ai);
    report.focus();
    try {
      const data = await request('/api/tft/review', {reference: game.reviewRef, apiKey: byId('hub-ai-key').value || byId('api-key').value});
      if (currentMatch !== game) return;
      if (data.linked) actions.append(button(`연결된 자동 기록${data.roundCount ? ` · 라운드 복기 ${data.roundCount}개` : ''}`, () => RecordingView.open(data.linked)));
      if (!data.analysis) {
        ai.replaceChildren(element('h3', 'AI 복기'), element('p', 'OpenAI API 키를 설정하면 이 경기의 AI 복기를 볼 수 있습니다.', 'subtle'),
          button('API 키 입력', () => { byId('hub-keys').open = true; byId('hub-ai-key').focus(); }),
          button('AI 복기 불러오기', () => openMatch(game)));
        return;
      }
      const analysis = data.analysis;
      ai.replaceChildren(element('h3', 'AI 복기'), element('p', analysis.summary, 'subtle'),
        reviewSection('확인된 근거', analysis.evidence), reviewSection('다음 경기에서 시험할 선택', analysis.practice),
        reviewSection('추가 확인', analysis.unknowns));
    } catch (error) {
      if (currentMatch === game) ai.replaceChildren(element('h3', 'AI 복기'), element('p', error.message, 'subtle'),
        button('다시 불러오기', () => openMatch(game)));
    }
  }

  function refreshMetaView() {
    if (!tierData) return;
    const example = metaPatch.value === 'example';
    const source = example ? tierData.examples : tierData.patches[metaPatch.value];
    const list = byId('hub-decks');
    list.replaceChildren();
    metaStatus.textContent = example ? `${source.patch} 조합 예시 · 순위 통계 없이 연구실에서 연습할 수 있습니다.`
      : `선택 서버 챌린저의 최근 랭크 경기 ${source.matches}판 · 최종 보드 ${source.boards}개 표본`;
    for (const [index, deck] of source.decks.entries()) {
      const card = element('article', '', 'tile tier-card');
      const header = element('div', '', 'hub-heading');
      const tag = element('span', deck.tier, 'badge tier-stamp');
      tag.dataset.tier = deck.tier;
      header.append(element('h3', deck.title), tag);
      card.append(header, lineup(deck.units));
      if (!example) {
        const metrics = element('div', '', 'tier-measures');
        metrics.append(element('span', `평균 ${deck.average}위`), element('span', `상위 4위 ${deck.top4}%`), element('span', `1위 ${deck.first}%`), element('small', `표본 ${deck.count}`));
        card.append(metrics);
      }
      const actions = element('div', '', 'hub-buttons');
      const study = button('연구실로 불러오기', () => Lab.loadDeck(deck));
      const pin = button('오버레이에 고정', async () => {
        pin.disabled = true;
        try {
          await request('/api/tft/pin', {platform: tierData.platform, patch: example ? source.patch : metaPatch.value, index, example});
          pin.textContent = '고정됨';
        } catch (error) {
          metaStatus.textContent = error.message;
          pin.disabled = false;
        }
      });
      actions.append(study, pin);
      card.append(actions);
      list.append(card);
    }
  }

  function showTiers(data) {
    const previous = metaPatch.value;
    tierData = data;
    const patches = Object.keys(data.patches).sort((a, b) => b.localeCompare(a, 'ko-KR', {numeric: true}));
    metaPatch.replaceChildren(...patches.map((value) => new Option(value, value)), new Option(`${data.examples.patch} 연구 예시`, 'example'));
    metaPatch.value = patches.includes(previous) ? previous : patches[0] || 'example';
    refreshMetaView();
  }

  async function overview() {
    const sequence = ++overviewRequest;
    try {
      const data = await request(`/api/tft/overview?platform=${encodeURIComponent(platform.value)}`);
      if (sequence === overviewRequest) showTiers(data);
    } catch (error) {
      if (sequence === overviewRequest) metaStatus.textContent = error.message;
    }
  }

  try {
    const saved = JSON.parse(localStorage.getItem(settingsKey));
    if (saved?.id) byId('hub-riot-id').value = saved.id;
    if (saved?.own === true) {
      ownedId = saved.id;
      byId('hub-own-account').checked = true;
    }
    if (saved?.platform && [...platform.options].some((entry) => entry.value === saved.platform)) platform.value = saved.platform;
  } catch {}

  byId('hub-tab').addEventListener('click', () => { selectAppView('hub'); if (!tierData) overview(); });
  platform.addEventListener('change', overview);
  matchPatch.addEventListener('change', changeHistoryPatch);
  metaPatch.addEventListener('change', refreshMetaView);
  byId('hub-riot-id').addEventListener('input', () => {
    if (byId('hub-riot-id').value.trim() !== ownedId) byId('hub-own-account').checked = false;
  });

  byId('hub-search').addEventListener('submit', async (event) => {
    event.preventDefault();
    const control = byId('hub-search-button');
    const riotId = byId('hub-riot-id').value.trim();
    const own = byId('hub-own-account').checked;
    control.disabled = true;
    historyStatus.textContent = 'Riot의 완료된 경기를 가져오고 있습니다…';
    try {
      history = await request('/api/tft/history', {riotId, platform: platform.value, riotKey: byId('hub-riot-key').value, count: 20, own});
      currentMatch = undefined;
      byId('hub-review').hidden = true;
      byId('hub-history').hidden = false;
      byId('hub-player').textContent = `${history.name}#${history.tag}`;
      const patches = [...new Set(history.matches.map((game) => game.patch))];
      matchPatch.replaceChildren(new Option('전체 패치', ''), ...patches.map((value) => new Option(value, value)));
      historyStatus.textContent = `완료 경기 ${history.matches.length}개 · 선택한 경기의 복기를 열 수 있습니다.`;
      changeHistoryPatch();
      ownedId = own ? riotId : '';
      try { localStorage.setItem(settingsKey, JSON.stringify({id: riotId, platform: history.platform, own})); } catch {}
    } catch (error) {
      historyStatus.textContent = error.message;
      byId('hub-keys').open = true;
    } finally {
      control.disabled = false;
    }
  });

  byId('hub-refresh-tiers').addEventListener('click', async () => {
    const control = byId('hub-refresh-tiers');
    const selected = platform.value;
    control.disabled = true;
    metaStatus.textContent = '선택한 서버의 최근 챌린저 랭크 경기를 집계하고 있습니다…';
    try {
      const data = await request('/api/tft/tiers', {platform: selected, riotKey: byId('hub-riot-key').value});
      if (platform.value === selected) showTiers(data);
    } catch (error) {
      if (platform.value === selected) metaStatus.textContent = error.message;
      byId('hub-keys').open = true;
    } finally {
      control.disabled = false;
    }
  });

  request('/api/tft/modes').then((value) => {
    if (value.riotKeyReady) byId('hub-riot-help').textContent = '환경 변수의 Riot API 키를 사용할 수 있습니다.';
  }).catch(() => {});
})();
