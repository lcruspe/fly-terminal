const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../macos/spruthub-cover-click.js'), 'utf8'), ctx);
const {createCoverClickState, coverClick, observeCoverState} = ctx;
test('open -> stop -> close -> stop -> open, from confirmed motor state', () => {
  const m = createCoverClickState();
  assert.equal(coverClick(m, 2, 0, false, 0), 1);
  observeCoverState(m, 1);
  assert.equal(coverClick(m, 1, 40, false, 1000), 2);
  assert.equal(coverClick(m, 1, 40, false, 1100), null);
  observeCoverState(m, 2);
  assert.equal(coverClick(m, 2, 40, false, 1200), 0);
  observeCoverState(m, 0);
  assert.equal(coverClick(m, 0, 20, false, 2200), 2);
  observeCoverState(m, 2);
  assert.equal(coverClick(m, 2, 20, false, 2500), 1);
});
test('inverted dryer preserves existing opening direction and reverses after stop', () => {
  const m = createCoverClickState();
  assert.equal(coverClick(m, 2, 0, true, 0), 0);
  observeCoverState(m, 0);
  assert.equal(coverClick(m, 0, 100, true, 1000), 2);
  observeCoverState(m, 2);
  assert.equal(coverClick(m, 2, 100, true, 1100), 1);
});
test('rapid second click stops even before a movement report', () => {
  const m = createCoverClickState();
  assert.equal(coverClick(m, 2, 100, false, 0), 0);
  assert.equal(coverClick(m, 2, 100, false, 100), 2);
  assert.equal(coverClick(m, 2, 100, false, 200), null);
  assert.equal(coverClick(m, 2, 100, false, 1700), 1);
});
test('external movement and natural endpoint, unknown state and separate devices', () => {
  const m = createCoverClickState(), other = createCoverClickState();
  observeCoverState(m, 1);
  observeCoverState(m, 2);
  assert.equal(coverClick(m, 2, 35, false, 100), 0);
  assert.equal(coverClick(other, 2, 0, false, 100), 1);
  assert.equal(coverClick(createCoverClickState(), 9, 0, false, 100), null);
  assert.equal(coverClick(createCoverClickState(0), 2, 100, false, 100), 0);
});
