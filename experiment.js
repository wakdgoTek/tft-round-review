'use strict';

const ExperimentView = (() => {
  const E = Experiment,
    el = element,
    root = byId('xp-content'),
    status = byId('xp-status');
  const kinds = { carry: '후열 이동', front: '전열 보호', gear: '장비 재배치', manual: '직접 이동' };
  const names = ['내 덱', '상대 덱'];
  const pos = (u) => u.row + '열 ' + u.column + '칸';
  const fmt = (n) => (n == null ? '미시전' : n.toFixed(1) + '초');
  const signed = (n) => (n > 0 ? '+' + n : String(n));
  let generation = 0,
    worker,
    state,
    monitor;
  function say(msg) {
    status.textContent = msg;
  }
  function cancel(msg = '') {
    generation++;
    clearInterval(monitor);
    worker?.terminate();
    worker = null;
    say(msg);
  }
  function action(text, handler, css = 'secondary') {
    const b = el('button', text, css);
    b.type = 'button';
    b.onclick = async () => {
      try {
        await handler(b);
      } catch (e) {
        say(e.message);
      }
    };
    return b;
  }
  async function api(path, payload) {
    const response = await fetch(
      path,
      payload
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }
        : {},
    );
    const data = await response.json();
    if (!response.ok) throw Error(data.error || '실험 데이터를 읽지 못했습니다.');
    return data;
  }
  const notes = (payload) => api('/api/experiments', payload);
  const getContext = async (demo) =>
    E.context(await api('/api/experiment/' + (demo ? 'example' : 'context')));
  function start() {
    cancel();
    selectAppView('experiment');
    root.replaceChildren();
    window.scrollTo(0, 0);
    state = null;
    return generation;
  }
  function label(ctx, u) {
    return ctx.units.get(u.unitId)?.label || u.unitId || '미확인';
  }
  function itemLabel(ctx, id) {
    return ctx.items.get(id)?.name || id;
  }
  function describe(ctx, teams, v) {
    const u = teams[0][v.index];
    if (v.kind === 'gear')
      return (
        itemLabel(ctx, v.id) +
        ' · ' +
        label(ctx, u) +
        ' → ' +
        label(ctx, teams[0][v.to]) +
        ' · 제거 수단 필요'
      );
    return label(ctx, u) + ' · ' + pos(u) + ' → ' + pos(v.own[v.index]);
  }
  function restrictions(report) {
    return [
      ...new Set(
        report.example
          .flat()
          .filter((a) => a.uncertain)
          .map((a) => a.name + ' · ' + a.uncertain),
      ),
    ];
  }
  function init(ctx, teams, source) {
    const variants = E.candidates(ctx, teams);
    state = { ctx, teams, source, variants, selected: variants[0], note: '', tab: 2 };
    draw();
  }
  async function demo() {
    const id = start();
    const [ctx, data] = await Promise.all([getContext(true), api('/experiment-demo.json')]);
    if (id !== generation) return;
    init(ctx, E.example(ctx, data), {
      type: 'example',
      round: '예시 교전',
      ref: '',
      verdict: '가상 배치',
      coverage: ['예시', '예시'],
    });
  }
  function picker(title, values, current, onchange) {
    const s = el('select');
    s.setAttribute('aria-label', title);
    for (const [value, text] of values) s.add(new Option(text, value));
    s.value = current;
    s.onchange = () => onchange(s.value);
    return s;
  }
  async function review(data, entry, example, recording) {
    const id = start();
    const ctx = await getContext(false);
    if (id !== generation) return;
    const teams = E.reviewDraft(data);
    const patch = recording?.patch || data.reviewPatch || data.patch || '';
    const version = ctx.version;
    const mismatch = !ctx.valid || !HexNoteCore.matchesReview(version,data,recording?.patch);
    const source = {
      type: 'confirmed',
      round: data.state.stage,
      ref: recording?.key || entry?.id || 'demo',
      verdict: data.verdict,
      coverage: ['own', 'opponent'].map((k) => data.boards[k].coverage),
    };
    const confirmed = [false, false];
    const available = [...ctx.units.values()]
      .sort((a, b) => a.label.localeCompare(b.label, 'ko'))
      .map((u) => [u.id, u.label]);
    const gear = [...ctx.items.values()].filter((i) => i.equipable).map((i) => [i.id, i.name]);
    const back = action('복기로 돌아가기', () => selectAppView('review'));
    if (mismatch || (recording && recording.status !== 'complete')) {
      say(
        mismatch
          ? '패치·카탈로그·규칙이 일치하지 않아 실험을 보류합니다.'
          : '완료한 경기에서만 실험할 수 있습니다.',
      );
      root.append(back);
      return;
    }
    const proceed = action(
      '확정하고 실험하기',
      () => {
        if (!confirmed.every(Boolean)) return;
        E.validate(ctx, teams);
        init(ctx, E.confirmedDraft(teams), source);
        window.scrollTo(0, 0);
      },
      'primary',
    );
    const reason = el('p', '', 'xp-warning');
    function check() {
      proceed.disabled = true;
      try {
        E.validate(ctx, teams);
        if (!confirmed.every(Boolean)) throw Error('양쪽 배치와 장비를 실제로 확인한 뒤 각각 확정하세요.');
        reason.textContent = '사용자 확정 · 복사본으로만 실험합니다.';
        proceed.disabled = false;
      } catch (e) {
        reason.textContent = e.message;
      }
    }
    const rows = el('div', '', 'xp-edit');
    root.append(
      el('h2', source.round + ' · 시작 배치 확인'),
      el(
        'p',
        (patch ? '패치 ' + patch : '패치 미확인 · ' + version.patch + '와 일치하는 경우에만 확정') +
          ' · 원본에 없는 기물은 직접 추가하세요. 정찰 화면이나 이동 후 장면만 있다면 확정하지 마세요.',
        'fine',
      ),
      rows,
      reason,
      proceed,
      back,
    );
    // A captured glove is real, but its rolls cannot be used as a permanent
    // loadout. Keep strict comparison gated and offer the original lab draft.
    let gloveNote;
    if (teams.some(team=>team.some(u=>u.itemIds?.some(Gear19.isGlove)))) {
      gloveNote=el('div','','xp-actions');
      gloveNote.append(el('small','도적의 장갑은 매번 장비가 바뀌어 확정 실험이 어려워요. 연구실에서는 임시 장비를 빼고 비교할 수 있어요.'),
        action('원래 배치로 부분 모의전 열기',()=>Lab.importReview(data)));
      rows.before(gloveNote);
    }
    if (recording?.frames?.length) {
      const gallery = el('div', '', 'xp-actions');
      gallery.append(el('small', '이 교전의 원본 캡처'));
      recording.frames.forEach((frame, index) => {
        gallery.append(action(frame.name, () => RecordingView.zoom(recording.frames, index, source.round)));
      });
      rows.before(gallery);
    }
    function editor(team, i) {
      const card = el('section', '', 'xp-card');
      const title = el('h3', names[i] + ' · 관찰 ' + source.coverage[i]);
      const confirm = el('input');
      confirm.type = 'checkbox';
      const consent = el('label');
      consent.append(confirm, ' 이 패치의 기물·장비와 나머지 빈 칸까지 확인했습니다');
      confirm.onchange = () => {
        confirmed[i] = confirm.checked;
        check();
      };
      const list = el('div');
      function update() {
        // Never silently substitute the original board after a manual change.
        gloveNote?.remove();
        confirm.checked = confirmed[i] = false;
        check();
      }
      function render() {
        list.replaceChildren();
        if (!team.length) list.append(el('p', '시작 배치 미확인 · 원본 캡처와 대조하세요.', 'xp-warning'));
        for (const [index, u] of team.entries()) {
          const row = el('div', '', 'xp-piece');
          const prefix = names[i] + ' ' + (index + 1) + '번 ';
          const numbers = (n, s) => Array.from({ length: n }, (_, k) => [k + 1, k + 1 + s]);
          const field = (name, key, values, numeric = true) =>
            picker(prefix + name, values, u[key], (v) => {
              u[key] = numeric ? Number(v) : v;
              update();
            });
          row.append(
            field('기물', 'unitId', [['', '기물 미확인'], ...available], false),
            field('성급', 'stars', [[0, '?성'], ...numbers(4, '성')]),
            field('열', 'row', numbers(4, '열')),
            field('칸', 'column', numbers(7, '칸')),
            action('삭제', () => {
              team.splice(index, 1);
              render();
              update();
            }),
          );
          const items = el('div', '', 'xp-items');
          if(u.slotUnverified)items.append(el('small','교전 중 확인하지 못한 장비를 뺐어요. 남은 칸을 확인해 주세요.','xp-warning'));
          if (u.itemIds === null) {
            items.append(
              el('small', '장비 미확인', 'xp-warning'),
              action('장비 없음', () => {
                u.itemIds = [];
                delete u.slotUnverified;
                render();
                update();
              }),
            );
          } else {
            for (const [k, code] of u.itemIds.entries())
              items.append(
                action(itemLabel(ctx, code) + ' ×', () => {
                  u.itemIds.splice(k, 1);
                  delete u.slotUnverified;
                  if (!u.itemIds.length) u.itemIds = null;
                  render();
                  update();
                }),
              );
            if (!u.itemIds.length) items.append(el('small', '장비 없음'));
          }
          if ((u.itemIds?.length || 0) < 3 && !u.itemIds?.some(Gear19.isGlove))
            items.append(
              picker(prefix + '장비 추가', [['', '＋ 장비 선택'], ...gear.filter(([id]) => !Gear19.conflicts(u.itemIds || [], id))], '', (v) => {
                if (!v) return;
                (u.itemIds ??= []).push(v);
                delete u.slotUnverified;
                render();
                update();
              }),
            );
          row.append(items);
          list.append(row);
        }
      }
      const add = action('＋ 기물 추가', () => {
        for (let k = 0; k < 28; k++) {
          const row = 1 + Math.floor(k / 7),
            column = (k % 7) + 1;
          if (team.some((u) => u.row === row && u.column === column)) continue;
          team.push({ row, column, unitId: '', stars: 0, itemIds: null });
          break;
        }
        render();
        update();
      });
      render();
      card.append(title, list, add, consent);
      return card;
    }
    rows.append(...teams.map(editor));
    check();
  }
  function face(ctx, u) {
    const ids = Object.keys(ctx.portraits)
      .filter((k) => ctx.portraits[k])
      .sort();
    const n = ids.indexOf(u.unitId);
    if (n < 0 || !ctx.valid) return el('span', label(ctx, u).slice(0, 2));
    const sheet = el('img');
    sheet.src = '/overlay-portraits.png';
    sheet.alt = label(ctx, u);
    sheet.draggable = false;
    sheet.style.left = -(n % 12) * 100 + '%';
    sheet.style.top = -Math.floor(n / 12) * 100 + '%';
    const box = el('span', '', 'xp-face');
    box.append(sheet);
    return box;
  }
  function board(team, i, v) {
    const { ctx, teams, record } = state;
    const box = el('section', '', 'xp-card xp-board xp-b' + i);
    box.append(el('h3', ['원본 · 내 덱', '상대 덱 · 고정', '변경안 · 내 덱'][i]));
    const grid = el('div', '', 'xp-grid');
    const editable = i === 2 && !record && !worker;
    let picked = null;
    function change(index, row, column) {
      const old = teams[0][index];
      if (!old || (old.row === row && old.column === column)) return;
      state.selected = E.move(teams[0], index, row, column);
      state.run = null;
      draw();
    }
    for (let row = 1; row <= 4; row++) {
      const strip = el('div', '', 'xp-row');
      for (let column = 1; column <= 7; column++) {
        const idx = team.findIndex((u) => u.row === row && u.column === column),
          u = team[idx];
        const tile = el(editable ? 'button' : 'div', '', 'xp-cell');
        const desc =
          pos({ row, column }) +
          (u
            ? ' ' +
              label(ctx, u) +
              ' ' +
              u.stars +
              '성 ' +
              u.itemIds.map((id) => itemLabel(ctx, id)).join(', ')
            : ' 빈 칸');
        tile.title = desc;
        tile.setAttribute('aria-label', desc);
        if (u) {
          tile.append(
            face(ctx, u),
            el('b', '★'.repeat(u.stars)),
            el('small', u.itemIds.map((id) => itemLabel(ctx, id).slice(0, 2)).join(' ')),
          );
          if (v && i !== 1 && JSON.stringify(teams[0][idx]) !== JSON.stringify(v.own[idx]))
            tile.classList.add('xp-changed');
        }
        if (editable) {
          tile.type = 'button';
          tile.draggable = !!u;
          tile.ondragstart = (e) => {
            picked = idx;
            e.dataTransfer.setData('text/plain', String(idx));
          };
          tile.ondragend = () => {
            picked = null;
          };
          tile.ondragover = (e) => e.preventDefault();
          tile.ondrop = (e) => {
            e.preventDefault();
            if (picked != null) change(picked, row, column);
          };
          tile.onclick = () => {
            if (picked !== null) {
              grid.querySelector('.xp-picked')?.classList.remove('xp-picked');
              change(picked, row, column);
              picked = null;
              return;
            }
            if (u) {
              picked = idx;
              tile.classList.add('xp-picked');
              say('이동할 칸을 선택하세요. 원본에서 이 기물만 옮깁니다.');
            }
          };
        }
        strip.append(tile);
      }
      grid.append(strip);
    }
    box.append(grid);
    const summary = el('div', '', 'xp-racks');
    for (const u of team.filter((x) => x.itemIds.length)) {
      summary.append(
        el('span', label(ctx, u) + '  ' + u.itemIds.map((id) => itemLabel(ctx, id)).join(' · ')),
      );
    }
    box.append(summary);
    return box;
  }
  function draw() {
    const { ctx, teams, source, selected: v, variants, run, record, old } = state;
    const version = record?.data.version || ctx.version;
    const test = source.type === 'example';
    say('');
    const title = el('div', '', 'xp-actions');
    title.append(
      el(
        'h2',
        source.round +
          ' · ' +
          (test
            ? '연습용 가상 전투'
            : (source.ref === 'demo' ? '예시 복기' : '복기 결과') + ' ' + source.verdict),
      ),
      el('span', '패치 ' + version.patch + ' · ' + (test ? '오프라인 예시' : '사용자 확정'), 'xp-chip'),
    );
    if (record) title.append(el('span', old ? '과거 결과 · 재생 보류' : '저장한 결과', 'xp-chip'));
    const boards = el('div', '', 'xp-boards');
    const tabs = el('div', '', 'xp-actions xp-tabs');
    function tab() {
      boards.dataset.tab = state.tab;
      [...tabs.children].forEach((n, i) => n.setAttribute('aria-pressed', i === state.tab));
    }
    ['원본', '상대', '변경안'].forEach((text, i) =>
      tabs.append(
        action(text, () => {
          state.tab = i;
          tab();
        }),
      ),
    );
    tab();
    boards.append(board(teams[0], 0, v), board(teams[1], 1, v), board(v?.own || teams[0], 2, v));
    const bar = el('div', '', 'xp-actions');
    root.replaceChildren(title, tabs, boards, bar);
    if (!record) {
      const available = run && v?.kind !== 'manual' ? run.results.map((r) => r.variant) : variants;
      for (const option of available) {
        const result = run?.results.find((r) => r.variant === option);
        const b = action(
          kinds[option.kind] + (result ? '  ' + signed(result.gained - result.lost) + '승' : ''),
          () => {
            if (state.selected?.kind === 'manual') state.run = null;
            state.selected = option;
            state.tab = 2;
            draw();
          },
        );
        b.setAttribute('aria-pressed', v === option);
        bar.append(b);
      }
      bar.append(
        action('원본으로 복구', () => {
          state.selected = null;
          state.run = null;
          draw();
        }),
      );
      const go = action(
        v?.kind === 'manual' ? '직접 변경 비교 · 20회' : '대안 ' + variants.length + '개 비교 · 각 20회',
        calculate,
        'primary',
      );
      go.disabled = !variants.length && !v;
      bar.append(go);
    }
    if (v) root.append(el('p', kinds[v.kind] + '  /  ' + describe(ctx, teams, v), 'xp-change'));
    if (source.type === 'confirmed') {
      root.append(
        el(
          'p',
          '관찰 · 내 덱 ' +
            source.coverage[0] +
            ' / 상대 ' +
            source.coverage[1] +
            ' · 사용자가 확인한 시작 배치로 계산합니다.',
          'fine',
        ),
      );
    }
    if (!record)
      root.append(
        el(
          'p',
          '변경안에서 기물을 끌거나 기물과 목적지를 차례로 선택하세요. 매번 원본부터 한 가지씩 바꿉니다.',
          'fine',
        ),
      );
    if (run || record) resultPanel();
    else
      root.append(
        el(
          'p',
          '같은 상대와 시드 20개로 비교합니다. 스킬·특성은 기본 설정이며 실제 승률을 예측하지 않습니다.',
          'xp-help',
        ),
      );
  }
  function stop(msg) {
    if (!worker) return;
    cancel();
    draw();
    say(msg);
  }
  async function calculate() {
    const { ctx, source, teams, variants, selected, record } = state;
    const list = record || selected?.kind === 'manual' ? [selected] : variants;
    cancel();
    const id = generation;
    const fresh = await getContext(source.type === 'example');
    const live = await api('/api/experiment/status');
    if (generation !== id || selected !== state.selected) return;
    if (live.active) throw Error('경기 종료 후에 실험할 수 있습니다.');
    if (!E.compatible(fresh, ctx.version)) throw Error('패치가 변경되어 비교를 보류합니다.');
    const job = (worker = new Worker('/experiment-worker.js'));
    const cancelBtn = action('계산 취소', () => stop('계산을 취소했습니다.'));
    const progress = el('span', '원본 계산 중…');
    root.replaceChildren(progress, cancelBtn);
    cancelBtn.focus();
    const started = performance.now();
    job.onerror = () => {
      if (id === generation) stop('계산을 완료하지 못했습니다. 다시 시도하세요.');
    };
    job.onmessage = ({ data }) => {
      if (id !== generation) return;
      if (data.error) return stop(data.error);
      if (data.progress) {
        progress.textContent = '계산 중 · ' + data.progress + ' / ' + (list.length + 1);
        return;
      }
      const { run, inputs } = data;
      [run.base, ...run.results.map((r) => r.report)].forEach((r, i) => Battle.attachReplay(r, inputs[i]));
      if (
        record &&
        JSON.stringify([run.base.seedSet, run.before, run.results[0].after]) !==
          JSON.stringify([record.data.seedSet, record.data.before, record.data.after])
      )
        return stop('저장한 결과와 달라 재생을 보류합니다.');
      cancel();
      state.run = run;
      state.selected =
        run.results.find((r) => r.variant.kind === selected?.kind)?.variant || run.results[0].variant;
      state.elapsed = performance.now() - started;
      draw();
    };
    let pending = false;
    monitor = setInterval(async () => {
      if (pending) return;
      pending = true;
      try {
        const status = await api('/api/experiment/status');
        if (id === generation && status.active) stop('녹화가 시작되어 계산을 취소했습니다.');
      } catch {
        if (id === generation) stop('녹화 상태를 확인하지 못해 중단했습니다.');
      } finally {
        pending = false;
      }
    }, 250);
    job.postMessage({ ctx, teams, variants: list });
  }
  function resultPanel() {
    const { ctx, teams, run, selected: v, source, record, old } = state;
    const pair = run?.results.find((r) => r.variant === v);
    const data = record?.data || {
      version: ctx.version,
      teams,
      variant: v,
      source,
      carry: run.carry,
      before: run.before,
      after: pair.after,
      seedSet: run.base.seedSet,
      settings: { spells: true, traits: true, choices: [{}, {}] },
      restrictions: restrictions(run.base),
    };
    const { before: b, after: a } = data;
    const gained = pair?.gained ?? a.outcomes.filter((x, i) => !x && b.outcomes[i] !== 0).length;
    const lost = pair?.lost ?? b.outcomes.filter((x, i) => !x && a.outcomes[i] !== 0).length;
    const net = gained - lost;
    const card = el('section', '', 'xp-card xp-result');
    const head = el('div', '', 'xp-actions');
    head.append(el('h3', '모의전 결과'), el('small', '실제 승률이 아닙니다 · 상대와 20개 시드 고정'));
    const metrics = el('div', '', 'xp-metrics');
    for (const [name, value] of [
      ['원본 → 변경안', b.wins + '승 → ' + a.wins + '승'],
      ['새로 이긴 전투', gained + '회'],
      ['새로 진 전투', lost + '회'],
    ]) {
      const box = el('div');
      box.append(el('small', name), el('strong', value));
      metrics.append(box);
    }
    const hypothesis = {
      carry: '후열 위치를 바꿔 첫 시전 전 탈락이 줄었는지 확인하세요.',
      front: '전열을 옮긴 뒤 주력 기물이 더 오래 생존했는지 확인하세요.',
      gear: '장비를 넘겼을 때 주력 기물의 피해와 생존을 비교하세요.',
      manual: '직접 옮긴 기물이 첫 공격 대상과 시전에 미친 영향을 확인하세요.',
    };
    const explanation = el(
      'p',
      (net <= 2 ? '뚜렷한 개선 확인 어려움' : '이번 모의전에서 개선') +
        ' · 순변화 ' +
        signed(net) +
        '승  /  ' +
        hypothesis[v.kind],
    );
    const evidence = el(
      'p',
      label(ctx, teams[0][data.carry]) +
        '  |  평균 생존 ' +
        fmt(b.lifetime) +
        ' → ' +
        fmt(a.lifetime) +
        '   ·   첫 시전 ' +
        fmt(b.firstCast) +
        ' → ' +
        fmt(a.firstCast) +
        ' (시전한 ' +
        b.castTrials +
        ' → ' +
        a.castTrials +
        '회 기준)',
      'fine',
    );
    const details = el('details');
    details.append(
      el('summary', '계산 근거와 한계 · 시행별 승패'),
      el(
        'p',
        '평균 피해 ' +
          Math.round(b.dealt) +
          ' → ' +
          Math.round(a.dealt) +
          ' · 생존 종료 ' +
          b.survived +
          ' → ' +
          a.survived +
          '회 · 평균 시전 ' +
          b.casts.toFixed(1) +
          ' → ' +
          a.casts.toFixed(1) +
          '회',
      ),
      el(
        'p',
        '특성·스킬 기본 설정 · 증강 및 일부 효과 제외 · 같은 시드라도 전투 순서에 따라 난수 사용이 달라질 수 있습니다.',
      ),
      el('p', data.restrictions.join(' / '), 'fine'),
      el(
        'p',
        '규칙 ' +
          data.version.rulesRevision +
          ' · 카탈로그 ' +
          data.version.catalogRevision +
          ' · 장비 ' +
          data.version.itemRevision +
          (run ? ' · 계산 ' + Math.round(state.elapsed) + 'ms' : ''),
        'fine',
      ),
      el(
        'p',
        data.seedSet
          .map((s, i) => s + ' (' + '승패무'[b.outcomes[i]] + '→' + '승패무'[a.outcomes[i]] + ')')
          .join(' · '),
        'fine',
      ),
    );
    card.append(head, metrics, explanation, evidence, details);
    if (run) card.append(Lab.experimentDetail(pair.report, run.base));
    const actions = el('div', '', 'xp-actions');
    const input = el('input');
    input.maxLength = 240;
    input.placeholder = '다음 경기에서 연습할 행동 한 가지';
    input.value = state.note;
    input.setAttribute('aria-label', '실험 메모');
    input.oninput = () => {
      state.note = input.value;
    };
    let savedId = record?.experimentId;
    const save = action(
      record ? '메모 수정' : '실험 노트 저장',
      async (btn) => {
        btn.disabled = true;
        try {
          const saved = await notes(
            savedId
              ? { action: 'edit', id: savedId, note: input.value }
              : { action: 'create', data: { ...data, note: input.value } },
          );
          if (!btn.isConnected) return;
          btn.textContent = '저장 완료';
          input.oninput = () => {
            state.note = input.value;
            btn.disabled = false;
            btn.textContent = '메모 수정';
          };
          savedId = saved.experimentId;
        } catch (e) {
          btn.disabled = false;
          throw e;
        }
      },
      'primary',
    );
    actions.append(input, save);
    if (!old) {
      if (!run) actions.append(action('같은 시드로 재생', calculate));
      actions.append(action('연구실에 복사', () => Lab.experimentDraft([v.own, teams[1]], data.version)));
    }
    if (record) actions.append(action('삭제', () => remove(record.experimentId)));
    card.append(actions);
    root.append(card);
  }
  async function remove(id) {
    if (!confirm('이 실험 노트를 삭제할까요? 원본 복기는 유지됩니다.')) return;
    await notes({ action: 'delete', id });
    await listNotes();
  }
  async function openNote(key) {
    const id = start();
    const record = await notes({ action: 'read', id: key });
    const { teams, variant, source, note, version } = record.data;
    const current = await getContext(false).catch(() => null);
    const ctx = current || (await getContext(true));
    if (id !== generation) return;
    const old = !current || !E.compatible(ctx, version);
    if (!old) E.check(ctx, teams, variant);
    state = { ctx, source, teams, record, old, note, selected: variant, tab: 2 };
    draw();
  }
  async function listNotes() {
    const id = start();
    const { notes: rows, skipped } = await notes({ action: 'list' });
    if (id !== generation) return;
    root.append(el('h2', '실험 노트 · ' + rows.length));
    if (skipped) say('손상되었거나 지원하지 않는 기록 ' + skipped + '개를 보존하고 건너뛰었습니다.');
    if (!rows.length) root.append(el('p', '60초 예시 실험을 열고 첫 변경안을 저장해 보세요.', 'xp-help'));
    for (const r of rows) {
      const row = el('div', '', 'xp-actions xp-card');
      row.append(
        action(r.source.round + ' · ' + kinds[r.kind] + ' · ' + r.wins.join(' → ') + '승', () =>
          openNote(r.id),
        ),
        el('span', r.note),
        el('small', '패치 ' + r.version.patch + ' · ' + new Date(r.createdAt).toLocaleString('ko-KR')),
        action('삭제', () => remove(r.id)),
      );
      root.append(row);
    }
  }
  function bind(id, func) {
    byId(id).onclick = () => func().catch((e) => say(e.message));
  }
  bind('xp-notes', listNotes);
  bind('experiment-example', demo);
  bind('xp-demo', demo);
  bind('experiment-tab', async () => (state ? selectAppView('experiment') : listNotes()));
  window.addEventListener('experiment-recording', () => stop('녹화가 시작되어 계산을 취소했습니다.'));
  window.addEventListener('leave-experiment', () => {
    if (worker) stop('계산을 취소했습니다.');
    else cancel();
  });
  return { review: (...args) => review(...args).catch((e) => say(e.message)) };
})();
