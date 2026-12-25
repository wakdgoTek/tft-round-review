'use strict';
importScripts('/hexnote-core.js', '/battle-set19.js', '/battle-items19.js', '/battle.js', '/experiment-core.js');

self.onmessage = ({ data: { ctx, teams, variants } }) => {
  try {
    const run = Experiment.run(ctx, teams, variants, (progress) => postMessage({ progress }));
    const inputs = [run.base, ...run.results.map((r) => r.report)].map(Battle.replayInput);
    postMessage({ run, inputs });
  } catch (error) {
    postMessage({ error: error.message });
  }
};
