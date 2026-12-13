// Tests the launch-count worker without Cloudflare: a fake KV stands in for PINGS.
// Run with:  node analytics/test-worker.mjs
import assert from "node:assert/strict";
import worker from "./ping-worker.js";

function fakeKv() {
  const store = new Map();
  return {
    store,
    async put(key, value, options) {
      store.set(key, { value, options });
    },
  };
}

function post(body, raw = false) {
  return new Request("https://example.invalid/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: raw ? body : JSON.stringify(body),
  });
}

const ID = "0123456789abcdef0123456789abcdef";
let passed = 0;
async function check(name, fn) {
  await fn();
  passed += 1;
  console.log(`ok  ${name}`);
}

await check("a good launch is stored under today's date and the install ID", async () => {
  const env = { PINGS: fakeKv() };
  const res = await worker.fetch(post({ id: ID, version: "1.38.0", os: "Windows" }), env);
  assert.equal(res.status, 200);
  const day = new Date().toISOString().slice(0, 10);
  const key = `day:${day}:${ID}`;
  assert.ok(env.PINGS.store.has(key), `missing ${key}`);
  const saved = JSON.parse(env.PINGS.store.get(key).value);
  assert.deepEqual(saved, { version: "1.38.0", os: "Windows" });
});

await check("only id, version and os are kept, even if more is sent", async () => {
  const env = { PINGS: fakeKv() };
  await worker.fetch(post({ id: ID, version: "1.38.0", os: "Windows",
                            name: "someone", ip: "203.0.113.9", path: "C:/x" }), env);
  const [entry] = [...env.PINGS.store.values()];
  assert.deepEqual(Object.keys(JSON.parse(entry.value)).sort(), ["os", "version"]);
});

await check("one record per install per day: the same ID twice is one key", async () => {
  const env = { PINGS: fakeKv() };
  await worker.fetch(post({ id: ID, version: "1.38.0", os: "Windows" }), env);
  await worker.fetch(post({ id: ID, version: "1.38.0", os: "Windows" }), env);
  assert.equal(env.PINGS.store.size, 1);
});

await check("the record expires after about 13 months", async () => {
  const env = { PINGS: fakeKv() };
  await worker.fetch(post({ id: ID, version: "1.38.0", os: "Windows" }), env);
  const [entry] = [...env.PINGS.store.values()];
  assert.ok(entry.options.expirationTtl > 390 * 86400 && entry.options.expirationTtl < 410 * 86400);
});

await check("a bad or missing ID is refused and stores nothing", async () => {
  for (const body of [{ id: "short" }, { id: "x".repeat(32) }, { version: "1.38.0" }, {}]) {
    const env = { PINGS: fakeKv() };
    const res = await worker.fetch(post(body), env);
    assert.equal(res.status, 400, JSON.stringify(body));
    assert.equal(env.PINGS.store.size, 0);
  }
});

await check("text that is not JSON is refused", async () => {
  const env = { PINGS: fakeKv() };
  const res = await worker.fetch(post("not json", true), env);
  assert.equal(res.status, 400);
});

await check("a GET (someone opening the address in a browser) stores nothing", async () => {
  const env = { PINGS: fakeKv() };
  const res = await worker.fetch(new Request("https://example.invalid/", { method: "GET" }), env);
  assert.equal(res.status, 405);
  assert.equal(env.PINGS.store.size, 0);
});

await check("long version and os strings are cut short", async () => {
  const env = { PINGS: fakeKv() };
  await worker.fetch(post({ id: ID, version: "v".repeat(100), os: "o".repeat(100) }), env);
  const [entry] = [...env.PINGS.store.values()];
  const saved = JSON.parse(entry.value);
  assert.ok(saved.version.length <= 16 && saved.os.length <= 16);
});

console.log(`\n${passed} checks passed`);
