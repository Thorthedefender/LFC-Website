import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { SourceTextModule, createContext } from 'node:vm';

const context = createContext({});
const root = process.env.LFC_TEST_ASSETS;
const upstream = new SourceTextModule(readFileSync(root + '/foundation.mjs','utf8'),{context});
const website = new SourceTextModule(readFileSync(root + '/website.mjs','utf8'),{context});
await website.link(specifier => {
  assert.equal(specifier, '/assets/foundation/lfc-presentation/navigation.mjs');
  return upstream;
});
await website.evaluate();
test('actual served Foundation and consumer navigation enforce public-only enhancement', () => {
  const route = website.namespace.currentRoute;
  assert.equal(route('public','/'),'home');
  assert.equal(route('public','/schedule'),'schedule');
  assert.equal(route('public','/staff'),null);
  assert.equal(route('staff','/staff/operations'),null);
  assert.equal(route('attendee','/attendee/orders'),null);
  assert.throws(()=>route('invalid','/'));
});
