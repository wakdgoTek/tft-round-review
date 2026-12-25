'use strict';

// Closed panels never repeat a trial. Only the selected seed and its matching
// baseline are materialized, regardless of the number of candidates inspected.
function trialReview(current, baseline, { castViewer, portraits, icon, teamNames, format, itemLookup }) {
  const outcomes = ['승', '패', '무'];
  const label = (run, i) => outcomes[run.outcomes[i]];
  const paired = !!baseline;
  const changes = current.outcomes.map((v, i) => paired && baseline.outcomes[i] !== v);
  let index = Math.max(0, changes.indexOf(true)),
    side = 0;
  const panel = element('details', '', 'sim-explain trial-review');
  const count = changes.filter(Boolean).length;
  panel.append(
    element(
      'summary',
      current.trials + '전 상세 · 첫 시전과 탈락 순서' + (paired ? ' · 결과 변화 ' + count + '회' : ''),
    ),
  );
  const nav = element('div', '', 'trial-nav');
  const choices = element('div', '', 'trial-choices');
  choices.setAttribute('role', 'group');
  choices.setAttribute('aria-label', paired ? '실험 번호 · 기준에서 현재로' : '실험 번호 및 승패');
  const toolbar = element('div', '', 'trial-tools');
  const status = element('b');
  const insight = element('div', '', 'trial-insight');
  status.setAttribute('aria-live', 'polite');
  toolbar.append(status);
  const chart = element('div', '', 'trial-grid'),
    scene = element('div', '', 'trial-scene');
  const motion=element('div','','trial-motion');
  let timer;
  function pause(){clearInterval(timer);timer=null;}
  function playback(run){
    pause();
    const ticks=run.timeline;
    if(!ticks?.length)return;
    const team=run.teams.flat(), grid=element('div','','motion-arena');
    const bar=element('div','','motion-bar'),clock=element('span'),seek=element('input');
    seek.type='range';seek.min=0;seek.max=ticks.length-1;seek.value=0;
    seek.setAttribute('aria-label','전투 시점');
    const units=team.map(a=>{
      const cell=element('div','','motion-unit '+(a.team?'enemy':'ally'));
      cell.append(element('span',a.name.slice(0,2)));
      if(portraits[a.id])cell.append(icon(portraits[a.id],'motion-face'));
      const health=element('progress');health.max=1;cell.append(health);
      grid.append(cell);return {cell,health};
    });
    function drawTick(){
      const tick=ticks[Number(seek.value)];
      clock.textContent=tick.t+'초 / '+run.seconds+'초';
      for(const v of units)v.cell.hidden=true;
      for(const u of tick.units){
        const {cell,health}=units[u.index];
        cell.hidden=false;
        cell.style.left=((u.x+u.y%2*.5)/7.5*100)+'%';
        cell.style.top=(u.y*12.5)+'%';
        cell.title=team[u.index].name+' · 체력 '+u.hp+' / '+u.max+' · 보호막 '+u.shield+' · 마나 '+u.mana+' · 시전 '+u.casts;
        health.value=u.hp/u.max;
      }
    }
    const play=button('재생','motion-play',()=>{
      if(timer){pause();play.textContent='재생';return;}
      if(+seek.value===ticks.length-1)seek.value=0;
      play.textContent='정지';
      timer=setInterval(()=>{
        if(!panel.isConnected||!panel.open||!panel.getClientRects().length||document.hidden||+seek.value>=ticks.length-1){
          pause();play.textContent='재생';return;
        }
        seek.stepUp();drawTick();
      },250);
    });
    seek.oninput=drawTick;
    bar.append(play,seek,clock);
    motion.replaceChildren(bar,grid,element('small','현재 모의전 · 위는 상대, 아래는 내 덱 · 기물에 마우스를 올리면 체력·마나와 시전 수를 봅니다.'));
    drawTick();
  }
  const buttons = [];
  let runs;
  function button(text, cls, click) {
    const b = element('button', text, 'secondary ' + cls);
    b.type = 'button';
    b.onclick = click;
    return b;
  }
  function choose(i, focus = false) {
    index = i;
    buttons.forEach((b, k) => {
      b.setAttribute('aria-pressed', String(i === k));
      b.tabIndex = i === k ? 0 : -1;
    });
    if (focus) buttons[index].focus({ preventScroll: true });
    scene.replaceChildren();
    try {
      pause();motion.replaceChildren();
      runs = (paired ? [baseline, current] : [current]).map((r) => Battle.replay(r, index));
    } catch (error) {
      runs = null;
      status.textContent = error.message;
      insight.replaceChildren();
      chart.replaceChildren();
      return;
    }
    playback(runs.at(-1));
    draw();
  }
  current.outcomes.forEach((result, i) => {
    const text = (paired ? label(baseline, i) + '→' : '') + label(current, i);
    const b = button('', 'trial-cell', () => choose(i));
    b.append(element('small', String(i + 1)), element('b', text));
    b.dataset.result = String(result);
    if (changes[i]) b.classList.add('flipped');
    b.setAttribute(
      'aria-label',
      i + 1 + '번 ' + (paired ? '기준 ' + label(baseline, i) + ' 현재 ' : '') + label(current, i),
    );
    b.onkeydown = (e) => {
      const offset = { ArrowLeft: -1, ArrowRight: 1, Home: -i, End: current.trials - 1 - i }[e.key];
      if (typeof offset !== 'number') return;
      e.preventDefault();
      choose((i + offset + current.trials) % current.trials, true);
    };
    buttons.push(b);
    choices.append(b);
  });
  const sides = [];
  if (paired) {
    if (count > 1)
      toolbar.append(
        button('다음 결과 변화 ›', 'trial-next', () => {
          for (let n = 1; n <= current.trials; n++) {
            const candidate = (index + n) % current.trials;
            if (changes[candidate]) return choose(candidate);
          }
        }),
      );
    teamNames.forEach((name, i) => {
      const b = button(name, 'trial-side', () => {
        side = i;
        if (runs) draw();
      });
      toolbar.append(b);
      sides.push(b);
    });
  }
  nav.append(choices, toolbar, insight);
  panel.append(
    nav,
    motion,
    chart,
    element(
      'p',
      '← → 키로 전투 선택 · 막대는 생존 시간, 흰 점은 첫 시전, 금색은 분노·변신입니다. 직접 시전한 기물의 이름을 누르면 장면이 열립니다. 무는 동시 전멸 또는 시간 종료입니다.',
      'fine',
    ),
    scene,
  );
  panel.ontoggle = () => {
    if (panel.open && !runs) choose(index);
    else if (!panel.open) {
      pause();motion.replaceChildren();
      runs = null;
      chart.replaceChildren();
      scene.replaceChildren();
    }
  };
  function showScene(run, report, unit, title) {
    const view = castViewer(
      { average: run.teams, frames: run.frames, choices: report.choices },
      { label: title + ' · ' + (index + 1) + '번', actor: unit.index },
    );
    scene.replaceChildren(view);
    view.open = true;
    view.querySelector('summary').focus({ preventScroll: true });
    view.scrollIntoView({ block: 'nearest' });
  }
  const seconds = (x) => format.format(x) + '초';
  const number = (x) => format.format(Math.round(x));
  function draw() {
    scene.replaceChildren();
    const guide = paired
      ? '같은 기물에 마우스를 올리면 첫 시전과 피해량의 변화를 비교합니다.'
      : '기물에 마우스를 올리면 받은 피해와 회복량, 보호막 흡수량을 볼 수 있습니다.';
    const entries = [];
    function reset() {
      insight.textContent = guide;
      for (const entry of entries) entry.line.classList.remove('linked');
    }
    function highlight(unit, line) {
      reset();
      line.classList.add('linked');
      const group = entries.filter((e) => e.a.id === unit.id && e.a.clone === unit.clone);
      const pair = paired && group.length === 2 && group[0].run !== group[1].run;
      if (pair) {
        const [left, right] = group.map((e) => e.a);
        for (const entry of group) entry.line.classList.add('linked');
        const signed = (n) => (Math.round(n) > 0 ? '+' : '') + number(n);
        const first = (a) => (a.firstCast === null ? '미시전' : seconds(a.firstCast));
        const end = (a) => (a.defeated === null ? '생존' : seconds(a.defeated) + ' 탈락');
        insight.textContent =
          unit.name +
          ' · 첫 시전 ' +
          first(left) +
          ' → ' +
          first(right) +
          ' · ' +
          end(left) +
          ' → ' +
          end(right) +
          ' · 피해 ' +
          signed(right.dealt - left.dealt) +
          ' · 시전 ' +
          signed(right.casts - left.casts) +
          '회';
        return;
      }
      if (!paired && unit.killer !== null)
        entries.find((e) => e.a.index === unit.killer)?.line.classList.add('linked');
      insight.textContent =
        unit.name +
        ' (' +
        unit.row +
        '열 ' +
        unit.column +
        '칸) · 시전 ' +
        unit.casts +
        '회 · 받은 피해 ' +
        number(unit.taken) +
        ' · 회복 ' +
        number(unit.healed) +
        ' · 흡수 ' +
        number(unit.blocked);
    }
    reset();
    const maxTime = Math.max(0.25, ...runs.map((r) => r.seconds));
    const scale = (x) => Math.min(100, (100 * x) / maxTime) + '%';
    status.textContent =
      index +
      1 +
      '번 · ' +
      (paired ? '기준 → 현재 · ' : '') +
      runs.map((r) => outcomes[r.result] + ' ' + seconds(r.seconds)).join(' → ');
    sides.forEach((b, i) => b.setAttribute('aria-pressed', String(i === side)));
    function table(run, report, team, title) {
      const actors = run.teams.flat();
      const available = new Set(run.frames.map((frame) => frame.actor));
      const section = element('section', '', 'trial-team');
      section.dataset.team = String(team);
      const rows = [...run.teams[team]].sort(
        (x, y) => (x.defeated ?? Infinity) - (y.defeated ?? Infinity) || y.dealt - x.dealt,
      );
      const heading = element('div', '', 'trial-caption');
      const survivors = rows.filter((a) => a.hp > 0).length;
      heading.append(
        element('strong', title),
        element('span', survivors + '명 생존 · 남은 체력 ' + format.format(run.hp[team] * 100) + '%'),
      );
      const labels = element('div', '', 'trial-row trial-labels');
      for (const text of ['기물', '첫 시전', '가한 피해', '탈락 · 처치자'])
        labels.append(element('span', text));
      section.append(heading, labels);
      for (const a of rows) {
        const line = element('div', '', 'trial-row');
        const who = available.has(a.index)
          ? button('', 'trial-unit', () => showScene(run, report, a, title))
          : element('span', '', 'trial-unit');
        entries.push({ a, line, run });
        line.onmouseenter = line.onfocusin = () => highlight(a, line);
        line.onmouseleave = line.onfocusout = reset;
        if (!available.has(a.index)) line.tabIndex = 0;
        const face = element('span', '', 'trial-face');
        if (portraits[a.id]) face.append(icon(portraits[a.id], 'sim-face'));
        face.append(element('small', '★'.repeat(a.stars)));
        const name = element('span', a.name);
        const equipment = element('span', '', 'trial-icons');
        for (const id of a.items) {
          const item = itemLookup.get(id);
          if (!item?.icon) continue;
          const art = icon(item.icon, 'sim-gear');
          art.title = art.alt = item.name;
          equipment.append(art);
        }
        if (equipment.childElementCount) name.append(equipment);
        who.append(face, name);
        who.title =
          a.name +
          ' · 시작 ' +
          a.row +
          '열 ' +
          a.column +
          '칸 · 시전 ' +
          a.casts +
          '회' +
          (available.has(a.index) ? ' · 장면 열기' : ' · 직접 시전 장면 없음');
        who.setAttribute('aria-label', who.title);
        const first = element('span', a.firstCast === null ? '—' : seconds(a.firstCast));
        first.title = '자동 시전 포함 ' + a.casts + '회';
        const damage = element('span', number(a.dealt));
        damage.title =
          '스킬 피해 ' +
          number(a.spellDamage) +
          ' · 받은 피해 ' +
          number(a.taken) +
          ' · 회복 ' +
          number(a.healed) +
          ' · 흡수 ' +
          number(a.blocked);
        const end = element('span', '', 'trial-end');
        if (a.defeated === null) {
          end.append(element('strong', '생존'), element('span', number(a.hp) + ' HP'));
        } else {
          end.append(element('b', seconds(a.defeated)));
          if (a.expired) end.append(element('span', '부활 종료'));
          const killer = a.killer === null ? null : actors[a.killer];
          if (killer) {
            if (portraits[killer.id]) end.append(icon(portraits[killer.id], 'sim-face'));
            end.append(element('span', killer.name));
            end.title = '마지막 피해 · ' + killer.name + ' (' + killer.row + '열 ' + killer.column + '칸)';
          }
        }
        const track = element('div', '', 'trial-track');
        track.style.setProperty('--alive', scale(a.defeated ?? run.seconds));
        if (a.firstCast !== null) {
          const marker = element('i');
          marker.style.left = scale(a.firstCast);
          track.append(marker);
        }
        const trigger = a.rageAt ?? a.dragonAt ?? a.shadowAt;
        if (trigger != null) {
          const mark = element('em');
          mark.style.left = scale(trigger);
          mark.title =
            (a.rageAt != null ? '분노 ' : a.shadowAt != null ? '그림자 암살자 ' : '용 형상 ') +
            seconds(trigger);
          track.append(mark);
          who.title += ' · ' + mark.title;
        }
        line.append(who, first, damage, end, track);
        section.append(line);
      }
      return section;
    }
    chart.replaceChildren(
      ...(paired
        ? [
            table(runs[0], baseline, side, '기준 · ' + teamNames[side]),
            table(runs[1], current, side, '현재 · ' + teamNames[side]),
          ]
        : [table(runs[0], current, 0, teamNames[0]), table(runs[0], current, 1, teamNames[1])]),
    );
  }
  return panel;
}
