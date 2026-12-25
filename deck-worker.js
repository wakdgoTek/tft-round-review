'use strict';
importScripts('/hexnote-core.js','/battle-set19.js','/battle-items19.js','/battle.js','/battle-study.js');
self.onmessage=({data})=>BattleStudy.run(data,row=>postMessage(row));
