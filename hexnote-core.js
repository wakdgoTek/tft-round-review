'use strict';

// Canonical source for both desktop clients. No DOM, SDK, network or storage.
const HexNoteCore = (() => {
  const rows = 4, columns = 7, capacity = rows * columns, slots = 3;
  const within = (n, max) => Number.isInteger(n) && n >= 1 && n <= max;
  const validCell = n => within(n, capacity);
  const validStars = n => within(n, 4);
  const validCode = id => typeof id === 'string' && /^[A-Za-z][A-Za-z0-9_]{0,99}$/.test(id)
    && !Object.hasOwn(Object.prototype, id);
  function cell(row, column) {
    return within(row, rows) && within(column, columns) ? (row - 1) * columns + column : null;
  }
  function position(n) {
    if (!validCell(n)) throw Error('보드 칸 번호를 확인하세요.');
    return {row: Math.floor((n - 1) / columns) + 1, column: (n - 1) % columns + 1};
  }

  function openingPoint(p,observed) {
    return !!p && !p.frame && !p.later && p.opening!==false &&
      (p.capture==null || (Number.isSafeInteger(p.capture) && p.capture>0 && p.capture===observed?.capture));
  }
  // "Leave unknown" is a review decision, not evidence for the location.
  // The raw unitId may still contain the name the user just rejected.
  function openingRack(h, observed) {
    if(!openingPoint(h,observed))return false;
    if((h.manualName && h.unit?.id) || h.manualGear || h.manualStars)return true;
    return (observed?.points||[]).filter(p=>openingPoint(p,observed) && p.team===h.team &&
      Math.abs(p.x-h.x)*observed.aspect<.006 && Math.abs(p.y-h.y)<.006).length===1;
  }

  function isGlove(item) {
    const id=item?.id??item;
    return id==='DA_ThiefsGloves' || id==='DA_ThiefsGlovesRadiant';
  }
  // Displayed rolls belong to the glove. Keep the same rule for captured
  // item objects, experiment IDs, and both desktop clients.
  function captureItems(items) {
    const glove=items.find(isGlove);
    return glove?[glove]:[...items];
  }

  // Keep result-only and reconstructed icons in the editor. Drop their
  // individual slots from combat evidence: real copies can be stacked.
  function combatLoadout(piece) {
    if(!Array.isArray(piece?.items) || (!Number.isInteger(piece.resultItemIndex) &&
        !(Array.isArray(piece.recoveredItemIndices) && piece.recoveredItemIndices.length)))return piece;
    const {resultItemIndex,recoveredItemIndices,...observed}=piece;
    const excluded=new Set(Array.isArray(recoveredItemIndices)?recoveredItemIndices:[]);
    if(Number.isInteger(resultItemIndex))excluded.add(resultItemIndex);
    // If the glove itself is uncertain, its two rolls cannot become fixed
    // equipment just because the glove was omitted from a combat draft.
    const possibleRolls=piece.items.some((m,i)=>excluded.has(i) && isGlove(m));
    return {...observed,slotUnverified:true,items:possibleRolls?[]:piece.items.filter((_,i)=>!excluded.has(i))};
  }

  function fixedLoadout(piece) {
    const seen=combatLoadout(piece);
    if(!Array.isArray(seen?.items) || seen.items.length<2 || !seen.items.some(isGlove))return seen;
    return {...seen,items:captureItems(seen.items)};
  }

  // Missing evidence must survive the round trip. null = unknown, [] = confirmed empty.
  function reviewDraft(review) {
    return ['own', 'opponent'].map(side => {
      const board = review?.boards?.[side];
      if (!board || board.coverage === '미확인' || !Array.isArray(board.units)) return [];
      // A unit may already have moved by the time a later frame reveals it.
      // Older reports use frame, and the review board maps it to later.
      return board.units.filter(u => u && !u.later && !u.frame && u.opening!==false).map(combatLoadout).map(u => ({
        row: u.row, column: u.column, unitId: u.unitId || '', stars: u.stars || 0,
        ...(u.slotUnverified===true?{slotUnverified:true}:{}),
        itemIds: Array.isArray(u.items) && (u.items.length || u.gearConfirmed === true)
          && u.items.length >= (u.itemNames?.length || 0) ? captureItems(u.items) : null,
      }));
    });
  }

  // Preserve source order to keep saved drafts aligned even for duplicate champions.
  function readCells(list) {
    if (!Array.isArray(list) || !within(list.length, capacity)) return null;
    const seen = new Set(), result = [];
    for (const p of list) {
      if (!p || !validCell(p.cell) || seen.has(p.cell) || !validCode(p.id) || !validStars(p.stars)
          || !Array.isArray(p.items) || p.items.length > slots || !p.items.every(validCode)) return null;
      seen.add(p.cell);
      result.push({cell:p.cell, id:p.id, stars:p.stars, items:[...p.items]});
    }
    return result;
  }
  // Caller must establish the mapping. A raw GEP board is not a verified game layout.
  function fromCells(list, layout) {
    if (layout !== 'row-major') throw Error('보드 방향이 확인되지 않았습니다.');
    const pieces = readCells(list);
    if (!pieces) throw Error('기물, 성급, 장비 또는 칸 정보를 확인하세요.');
    return pieces.map(p => ({...position(p.cell),unitId:p.id,stars:p.stars,itemIds:p.items}));
  }
  function toCells(team) {
    if (!Array.isArray(team)) return null;
    return readCells(team.map(p => p && ({
      cell:cell(p.row,p.column),id:p.unitId,stars:p.stars,items:p.itemIds
    })));
  }

  function version(c, a, rulesRevision) {
    return {set:c.set, patch:c.patchAtSync, dataVersion:c.dataVersion, catalogRevision:c.dataRevision,
      skillRevision:c.skillRevision, traitRevision:c.traitRevision, itemRevision:a.combatRevision,
      notesRevision:c.notes?.revision, rulesRevision};
  }
  const matchingCatalog = (c,a) => within(c?.set,999) && c.set === a?.set &&
    !!c.dataVersion && c.dataVersion === a.version && !!c.patchAtSync && !!c.dataRevision;
  function matchesReview(v, review, recordingPatch) {
    const patches = [recordingPatch, review.reviewPatch, review.patch];
    return [review.set,review.season].every(n => n == null || n === v.set)
      && patches.every(p => !p || p === v.patch || p === v.dataVersion)
      && (!review.catalogRevision || review.catalogRevision === v.catalogRevision)
      && (!review.dataVersion || review.dataVersion === v.dataVersion);
  }
  // No guessed patch for old recordings. Only a verified group can pool games.
  function sameCohort(a,b) {
    if (!a?.patch || !b?.patch) return false;
    return ['set','patch','dataVersion','catalogRevision'].every(k => (a[k] ?? '') === (b[k] ?? ''));
  }
  function equipmentConflict(items, id, exclusive, repeatable) {
    if (!items.length) return false;
    if (exclusive(id) || items.some(exclusive)) return true;
    return items.includes(id) && !repeatable(id);
  }
  // HN1 wire format. Clients validate their own season-specific modifiers before encoding.
  function encodeDeck(season,patch,{boards,modifiers,spells,traits}) {
    if (!within(season,999) || typeof patch !== 'string' || patch.length > 32)
      throw Error('덱 시즌과 패치를 확인하세요.');
    const teams=boards.map(t=>t.map(u=>[u.id,u.row,u.column,u.stars,u.items,!!u.contract]));
    if (!teams.some(t=>t.length)) throw Error('먼저 기물을 배치하세요.');
    const body=JSON.stringify([season,patch,teams,modifiers,spells,traits]);
    return 'HN1.'+btoa(String.fromCharCode(...new TextEncoder().encode(body))).replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'');
  }
  return Object.freeze({schema:1,rows,columns,capacity,slots,validCell,validStars,validCode,
    cell,position,openingPoint,openingRack,isGlove,captureItems,combatLoadout,fixedLoadout,reviewDraft,readCells,fromCells,toCells,version,matchingCatalog,matchesReview,
    sameCohort,equipmentConflict,encodeDeck});
})();
if (typeof module !== 'undefined') module.exports = HexNoteCore;
