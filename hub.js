'use strict';

(() => {
  const platform = byId('hub-platform');
  const matchPatch = byId('hub-history-patch');
  const metaPatch = byId('hub-meta-patch');
  const deckQuery = byId('hub-deck-query');
  const deckSort = byId('hub-deck-sort');
  const metaStatus = byId('hub-meta-status');
  const historyStatus = byId('hub-history-status');
  let history;
  let tierData;
  let deckPage = 0;
  let currentMatch;
  let artRequest;
  let pinnedDeck;
  let overviewRequest = 0;
  let ownedId = '';
  let shared = false;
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

  Lessons.mount(lineup);

  function lineup(units) {
    const group = element('div', '', 'lineup');
    artRequest ??= request('/api/armory').then(({portraits, portraitRoster, costs, items}) => ({
      portraits, portraitRoster, costs, items: new Map(items.map((item) => [item.id, item])),
    })).catch(() => null);
    for (const unit of units) {
      const token = element('span', '', 'lineup-token');
      token.title = `${unit.name}${unit.itemNames?.length ? ' · ' + unit.itemNames.join(', ') : ''}`;
      const frame = element('span', [...unit.name].slice(0, 2).join(''), 'lineup-frame');
      if (unit.stars >= 2) frame.append(element('span', '★'.repeat(unit.stars), 'lineup-stars'));
      const gear = element('span', '', 'lineup-gear');
      token.append(frame, element('span', unit.name, 'lineup-name'), gear);
      if (unit.itemNames?.length) token.classList.add('lineup-equipped');
      artRequest.then((assets) => {
        if (!assets || !token.isConnected) return;
        const portrait = assets.portraits[unit.id];
        const cost = assets.costs?.[unit.id];
        if (Number.isFinite(cost)) {
          frame.dataset.cost = cost;
          frame.append(element('small', String(cost), 'lineup-cost'));
          token.title += ' · ' + cost + '코스트';
        }
        if (assets.portraitRoster?.includes(unit.id)) frame.prepend(GearAdvice.face(assets, {...unit,label:unit.name}));
        else if (portrait) frame.prepend(deckIcon(portrait, ''));
        for (const id of unit.items || []) {
          const item = assets.items.get(id);
          if (item?.icon) gear.append(deckIcon(item.icon, item.name));
        }
      });
      group.append(token);
    }
    return group;
  }

  function deckIcon(url, name) {
    const image = element('img');
    image.src = url;
    image.alt = name;
    image.loading = 'lazy';
    image.addEventListener('error', () => { image.hidden = true; });
    return image;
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
    const equipment = element('section', '', 'hub-panel');
    equipment.hidden = true;
    GearAdvice.historyPanel(equipment, game);
    report.replaceChildren(element('h2', `${history.name}#${history.tag} · 경기 복기`), element('p', `${game.patch} · ${dateFor(game)}`, 'fine'),
      metrics, roster, actions, equipment, ai);
    report.focus();
    try {
      const data = await request('/api/tft/review', {reference: game.reviewRef, apiKey: byId('hub-ai-key').value || byId('api-key').value});
      if (currentMatch !== game) return;
      if (data.linked) actions.append(button(`연결된 자동 기록${data.roundCount ? ` · 라운드 복기 ${data.roundCount}개` : ''}`, () => RecordingView.open(data.linked)));
      if (data.cloud) {
        ai.replaceChildren(element('h3', '공용 AI 복기'), element('p', data.linked ?
          '연결된 자동 기록을 열면 라운드별 배치와 연승·연패를 볼 수 있어요.' :
          '공용 AI는 앱이 직접 기록한 경기에서 사용할 수 있어요. 전적 정보만으로는 라운드 배치를 복원할 수 없습니다.', 'subtle'));
        return;
      }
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
    const query = deckQuery.value.trim().toLocaleLowerCase('ko-KR');
    const sort = deckSort.value;
    deckSort.disabled = example;
    const decks = source.decks.map((deck, index) => ({deck, index})).filter(({deck}) =>
      [deck.title, ...deck.units.map((unit) => unit.name)].some((label) => label.toLocaleLowerCase('ko-KR').includes(query)));
    if (!example && sort === 'average') decks.sort((a, b) => a.deck.average - b.deck.average);
    if (!example && (sort === 'top4' || sort === 'first')) decks.sort((a, b) => b.deck[sort] - a.deck[sort]);
    list.replaceChildren();
    const sourceLabel = tierData.source === 'shared' ? '공용 집계' : '로컬 표본';
    const updated = tierData.updated ? new Date(tierData.updated * 1000).toLocaleString('ko-KR', {dateStyle: 'short', timeStyle: 'short'}) : '';
    const summary = example ? `${source.patch} 연구 예시`
      : `${sourceLabel} · ${source.ranks || '챌린저'} 래더 기준 · ${source.matches}판 · 최종 보드 ${source.boards}개`;
    metaStatus.textContent = [summary, !example && updated, tierData.stale && '저장된 통계',
      example && tierData.sampling && '선택 서버의 랭크 표본을 수집하고 있습니다.'].filter(Boolean).join(' · ');
    if (!decks.length) list.append(element('p', '조건에 맞는 덱이 없습니다.', 'fine tier-empty'));
    const size = 3;
    const pages = Math.max(1, Math.ceil(decks.length / size));
    deckPage = Math.min(deckPage, pages - 1);
    byId('tier-pager').hidden = pages === 1;
    byId('tier-page').textContent = (deckPage + 1) + ' / ' + pages;
    byId('tier-prev').disabled = deckPage === 0;
    byId('tier-next').disabled = deckPage === pages - 1;
    for (const {deck, index} of decks.slice(deckPage * size, (deckPage + 1) * size)) {
      const card = element('article', '', 'tier-card');
      const header = element('div', '', 'tier-head');
      const tag = element('span', deck.tier, 'badge tier-stamp');
      tag.dataset.tier = deck.tier;
      const title = element('div', '', 'tier-title');
      title.append(tag, element('h3', deck.title));
      header.append(title);
      if (!example) header.append(element('small', `표본 ${deck.count}`));
      card.append(header, lineup(deck.units));
      if (!example) {
        const metrics = element('div', '', 'tier-measures');
        metrics.append(metric('평균 순위', `${deck.average.toFixed(2)}위`), metric('상위 4위', `${deck.top4}%`), metric('1위', `${deck.first}%`));
        card.append(metrics);
      }
      const key = `${tierData.platform}/${example ? 'example' : metaPatch.value}/${index}`;
      const actions = element('div', '', 'hub-buttons');
      const study = button('연구실로 불러오기', () => Lab.loadDeck(deck));
      const pin = button(pinnedDeck === key ? '고정됨' : '오버레이에 고정', async () => {
        pin.disabled = true;
        try {
          await request('/api/tft/pin', {platform: tierData.platform, patch: example ? source.patch : metaPatch.value,
            index, example, deckId: deck.id});
          pinnedDeck = key;
          for (const action of list.querySelectorAll('.tier-pin')) {
            action.disabled = action.dataset.key === key;
            action.textContent = action.disabled ? '고정됨' : '오버레이에 고정';
          }
        } catch (error) {
          metaStatus.textContent = error.message;
          pin.disabled = false;
        }
      });
      pin.classList.add('tier-pin');
      pin.dataset.key = key;
      pin.disabled = pinnedDeck === key;
      actions.append(study, pin);
      const placement = element('details', '', 'tier-placement');
      placement.append(element('summary', '배치 미리보기'));
      placement.addEventListener('toggle', async () => {
        if (placement.open && placement.children.length === 1) {
          const assets = await artRequest;
          if (!placement.open || !placement.isConnected || placement.children.length > 1) return;
          const units = deck.units.map(unit => ({...unit, portrait: assets?.portraits[unit.id]}));
          placement.append(renderBoard('연구용 배치', {coverage: '확인 가능', source: '1열이 최전열입니다.', units}));
        }
      });
      card.append(actions, placement);
      list.append(card);
    }
  }

  function showTiers(data, force = false) {
    if (!force && data.source === 'shared' && tierData?.platform === data.platform &&
        tierData.updated === data.updated && tierData.stale === data.stale) return;
    const previous = metaPatch.value;
    const wasViewingExamples = previous === 'example' && Object.keys(tierData?.patches || {}).length > 0;
    tierData = data;
    Lessons.patchesChanged(Object.keys(data.patches));
    const patches = Object.keys(data.patches).sort((a, b) => b.localeCompare(a, 'ko-KR', {numeric: true}));
    metaPatch.replaceChildren(...patches.map((value) => new Option(value, value)), new Option(`${data.examples.patch} 연구 예시`, 'example'));
    const season = data.examples.patch.split('.')[0];
    const activePatch = patches.find(patch => patch.split('.')[0] === season);
    metaPatch.value = wasViewingExamples || patches.includes(previous) ? previous : activePatch || 'example';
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

  byId('hub-tab').addEventListener('click', () => { selectAppView('hub'); if (shared || !tierData) overview(); });
  setInterval(() => { if (shared && !byId('hub-view').hidden) overview(); }, 120000);
  window.addEventListener('hexnote-catalog-change', () => {
    artRequest = undefined;
    tierData = null;
    overview();
  });
  platform.addEventListener('change', overview);
  matchPatch.addEventListener('change', changeHistoryPatch);
  const resetDeckPage = () => { deckPage = 0; refreshMetaView(); };
  metaPatch.addEventListener('change', resetDeckPage);
  deckQuery.addEventListener('input', resetDeckPage);
  deckSort.addEventListener('change', resetDeckPage);
  byId('tier-prev').addEventListener('click', () => { deckPage--; refreshMetaView(); });
  byId('tier-next').addEventListener('click', () => { deckPage++; refreshMetaView(); });
  byId('hub-riot-id').addEventListener('input', () => {
    if (byId('hub-riot-id').value.trim() !== ownedId) byId('hub-own-account').checked = false;
  });

  byId('hub-search').addEventListener('submit', async (event) => {
    event.preventDefault();
    const control = byId('hub-search-button');
    const riotId = byId('hub-riot-id').value.trim();
    const own = !shared && byId('hub-own-account').checked;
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
      if (!shared) byId('hub-keys').open = true;
    } finally {
      control.disabled = false;
    }
  });

  byId('hub-refresh-tiers').addEventListener('click', async () => {
    const control = byId('hub-refresh-tiers');
    const selected = platform.value;
    control.disabled = true;
    metaStatus.textContent = shared ? '공용 서버의 통계를 불러오고 있습니다…'
      : '선택한 서버의 최근 챌린저 랭크 경기를 집계하고 있습니다…';
    try {
      const data = await request('/api/tft/tiers', {platform: selected, riotKey: byId('hub-riot-key').value});
      if (platform.value === selected) showTiers(data, true);
    } catch (error) {
      if (platform.value === selected) metaStatus.textContent = error.message;
      if (!shared) byId('hub-keys').open = true;
    } finally {
      control.disabled = false;
    }
  });

  request('/api/tft/modes').then((value) => {
    shared = value.shared === true;
    byId('hub-riot-config').hidden = shared;
    byId('hub-own-config').hidden = shared;
    if (shared) {
      byId('hub-refresh-tiers').textContent = '서버 통계 새로고침';
      byId('hub-search-button').textContent = '최근 전적 검색';
      historyStatus.textContent = 'Riot ID와 서버로 공개 완료 경기를 검색합니다.';
    } else if (value.riotKeyReady) {
      byId('hub-riot-help').textContent = '환경 변수의 Riot API 키를 사용할 수 있습니다.';
    }
  }).catch(() => {});
})();
