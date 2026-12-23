// Closed numerical protocol. The caller cannot submit prompts, images, names or model settings.
const model = '@cf/meta/llama-3.1-8b-instruct-fp8-fast';
const reply = (status, body) => Response.json(body, {status, headers: {'Cache-Control': 'no-store'}});
const validNumber = (n, low, high) => Number.isInteger(n) && n >= low && n <= high;
function validRow(row, extended) {
  return Array.isArray(row) && (row.length === 9 || (extended && row.length === 15 && row.slice(9).some(Boolean) && row.slice(9).every(x=>validNumber(x,0,45)))) &&
    validNumber(row[0], 0, 99) && validNumber(row[1], -9, 9) && validNumber(row[2], -1, 1) &&
    row.slice(3, 7).every(x => validNumber(x, -1, 100)) &&
    validNumber(row[7], 0, 15) && validNumber(row[8], 0, 3);
}

const instructions = `Coach a TFT player after a completed match. Each row is one combat snapshot.
Fields in order: stage (32 means 3-2), signed pre-combat streak (+win, -loss, 0 unknown),
result (1 win, -1 loss, 0 unknown), allied front horizontal center, allied back center,
enemy center, allied back spread (0 left edge, 100 right edge, -1 unknown), back count, allowed extra drills.
For each rN choose the most useful experiment. A: shift main tank toward enemy when fronts are offset.
B: test first target by staggering front. C: split clustered backliners against area damage.
D: guard the exposed flank when enemy is near the backline's side.
Extra drills: 0 none, 1 C, 2 D, 3 both. Choose focus as the most instructive row, especially a lost winning streak.
Never infer the cause of a win or loss. Each choice must be a single allowed letter.`;

const equipment = ` Rows of length 15 also contain detected completed items on own front, own back, possible role mismatches,
loose components, enemy attack-oriented items, enemy magic-oriented items. These are partial detections.
For these rows return TWO letters: drill then best item review priority. Prefer M to check a mismatch,
C to consider a component recipe, B to check backline damage if investment is front-heavy,
R for resistance against a clear enemy damage bias, F to check tank durability.
Use the allowed pairs for each row. Rows with only 9 fields still need ONE letter.`;

export default {
  async fetch(request, env) {
    const extended = new URL(request.url).pathname === '/v2/review';
    if ((!extended && new URL(request.url).pathname !== '/v1/review') || request.method !== 'POST') return reply(404, {});
    if (!request.headers.get('content-type')?.startsWith('application/json') ||
        !validNumber(Number(request.headers.get('content-length')), 2, 4096)) return reply(400, {});
    let rows;
    try { rows = await request.json(); } catch { return reply(400, {}); }
    if (!Array.isArray(rows) || !rows.length || rows.length > 48 || !rows.every(row => validRow(row, extended))) return reply(400, {});
    const {success} = await env.LIMIT.limit({key: request.headers.get('CF-Connecting-IP') || 'unknown'});
    if (!success) return reply(429, {error: 'rate'});
    const names = rows.map((_, i) => 'r' + i);
    const properties = {focus: {type: 'string', enum: names}};
    rows.forEach((row, i) => {
      const choices = [...['AB','ABC','ABD','ABCD'][row[8]]];
      if (row.length === 15) {
        const [front, back, misplaced, components, physical, magic] = row.slice(9);
        // Focus the model on the strongest observed signals. One incidental
        // offensive item is too weak to suggest building a specific resistance.
        const checks = [];
        if (misplaced) checks.push('M');
        if (Math.max(physical, magic) >= 2 && Math.abs(physical - magic) >= 2) checks.push('R');
        const heavyFront = front >= back + 3;
        if (components && !heavyFront) checks.push('C');
        if ((!front && back) || (heavyFront && !checks.includes('R'))) checks.push('B');
        if (components && !checks.includes('C')) checks.push('C');
        if (front && (!checks.length || front <= back || front === 1)) checks.push('F');
        if (!checks.length) checks.push('R');
        properties[names[i]] = {type:'string',enum:choices.flatMap(c=>checks.map(check=>c+check))};
      } else properties[names[i]] = {type:'string',enum:choices};
    });
    try {
      const output = await env.AI.run(model, {
        messages: [{role:'system', content:instructions + (extended ? equipment : '')}, {role:'user', content:rows.map((r,i)=>names[i]+' '+r.join(',')).join('\n')}],
        temperature: 0, max_tokens: 1024,
        response_format: {type:'json_schema', json_schema: {type:'object', properties, required:Object.keys(properties), additionalProperties:false}}
      });
      const result = typeof output.response === 'string' ? JSON.parse(output.response) : output.response;
      if (!Object.entries(properties).every(([k,s]) => s.enum.includes(result?.[k]))) return reply(502, {error:'format'});
      return reply(200, {picks:names.map(k=>result[k]), focus:names.indexOf(result.focus)});
    } catch (error) {
      if (/quota|neuron|limit exceeded|429/i.test(error.message)) return reply(429, {error:'capacity'});
      return reply(503, {error:'unavailable'});
    }
  }
};
