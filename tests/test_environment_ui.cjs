const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// Execute the browser script against a minimal DOM/fetch fixture, with no Docker
// daemon or external dependencies. Flask tests separately cover real form POSTs.
const script = fs.readFileSync(path.join(__dirname, '../static/app.js'), 'utf8');
const controlIds = ['start', 'open', 'stop', 'refresh'];
const env = (id, status = 'running') => ({
  challenge_id: 'web-starter', container_id: id, status
});
const response = (body, ok = true) => ({ok, json: async () => body});

function fixture() {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, {value: '', textContent: '', disabled: false, dataset: {}, children: []});
    return elements.get(id);
  };
  get('exercise').value = 'price';
  const ready = {};
  const document = {
    documentElement: {lang: 'en'},
    getElementById: get,
    querySelector: () => ({content: 'test-csrf'}),
    querySelectorAll: () => [get('environment-status')],
    addEventListener: (name, callback) => {ready[name] = callback;}
  };
  const pending = [];
  const requests = [];
  const context = vm.createContext({
    document, Headers, localStorage: {setItem() {}},
    window: {addEventListener() {}, location: {assign() {}, reload() {}}},
    fetch: (url, options) => {
      requests.push({url, options});
      assert.ok(pending.length, 'Unexpected fetch: ' + url);
      return pending.shift();
    }
  });
  vm.runInContext(script, context);
  return {
    get, requests,
    queue: (...items) => pending.push(...items),
    run: expression => vm.runInContext(expression, context),
    enabled: () => controlIds.filter(id => !get('environment-' + id).disabled)
  };
}

test('active Alice, empty Bob, and stopped container states update every control', async () => {
  const ui = fixture();
  ui.queue(response({environments: [env('alice')]}));
  await ui.run('refreshLabEnvironment()');
  assert.deepEqual(ui.enabled(), ['open', 'stop', 'refresh']);
  assert.match(ui.get('environment-status').textContent, /alice/);
  ui.queue(response({environments: []}));
  await ui.run('refreshLabEnvironment()');
  assert.deepEqual(ui.enabled(), ['start', 'refresh']);
  assert.doesNotMatch(ui.get('environment-status').textContent, /alice/);
  assert.equal(ui.requests.at(-1).options.cache, 'no-store');
  ui.queue(response({environments: [env('bob', 'exited')]}));
  await ui.run('refreshLabEnvironment()');
  assert.deepEqual(ui.enabled(), ['start', 'stop', 'refresh']);
});

test('start disables actions until the authoritative refreshed status arrives', async () => {
  const ui = fixture();
  let finish;
  ui.queue(new Promise(resolve => { finish = resolve; }), response({environments: [env('bob')]}));
  const starting = ui.run('startLabEnvironment()');
  assert.deepEqual(ui.enabled(), []);
  assert.equal(ui.requests[0].options.headers.get('X-CSRF-Token'), 'test-csrf');
  finish(response(env('bob')));
  await starting;
  assert.deepEqual(ui.enabled(), ['open', 'stop', 'refresh']);
  assert.match(ui.get('environment-status').textContent, /bob/);
  ui.run("applyLanguage('fr')");
  assert.match(ui.get('environment-status').textContent, /bob/);
  ui.queue(response({status: 'stopped'}), response({environments: []}));
  await ui.run('stopLabEnvironment()');
  assert.deepEqual(ui.enabled(), ['start', 'refresh']);
});

test('manager failures clear stale controls and refresh can recover', async () => {
  const ui = fixture();
  ui.queue(response({environments: [env('alice')]}));
  await ui.run('refreshLabEnvironment()');
  ui.queue(response({error: 'Manager unavailable'}, false));
  await ui.run('refreshLabEnvironment()');
  assert.deepEqual(ui.enabled(), ['refresh']);
  assert.equal(ui.get('environment-status').textContent, 'Manager unavailable');
  ui.queue(response({environments: []}));
  await ui.run('refreshLabEnvironment()');
  assert.deepEqual(ui.enabled(), ['start', 'refresh']);
});

test('failed start rechecks status instead of trusting an uncertain result', async () => {
  const ui = fixture();
  ui.queue(response({error: 'Start failed'}, false), response({environments: [env('bob')]}));
  await ui.run('startLabEnvironment()');
  assert.match(ui.get('environment-status').textContent, /Start failed.*bob/);
  assert.deepEqual(ui.enabled(), ['open', 'stop', 'refresh']);
});
