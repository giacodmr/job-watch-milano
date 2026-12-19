// Run from apps/web after dashboard:build. This module has no deployment or disk-write side effects.
import { readFileSync, readdirSync } from 'node:fs';
import { randomBytes } from 'node:crypto';
import { gzipSync } from 'node:zlib';
import assert from 'node:assert/strict';
import { unlock } from './unlock.js';

// A private preview update may reuse the original random code via a trusted
// caller. Never read credentials from the build directory or the browser.
export async function pack(previousRandomCode) {
  const local = (file) => readFileSync(new URL(file, import.meta.url), 'utf8');
  const dir = '.dashboard-build/assets/';
  const files = readdirSync(dir);
  const read = (ext) => {
    const candidates = files.filter((f) => f.endsWith(ext));
    assert.equal(candidates.length, 1);
    return readFileSync(dir + candidates[0], 'utf8');
  };
  assert.equal(files.length, 4);
  const js = read('.js');
  const css = read('.css').replace(/url\(\/assets\/([\w-]+\.woff)\)/g, (_, name) => {
    assert(files.includes(name));
    return 'url(data:font/woff;base64,' + readFileSync(dir + name).toString('base64') + ')';
  });
  assert(!css.includes('/assets/'));
  const fontLicense = readFileSync('src/dashboard-v2/OFL.txt', 'utf8');
  const bundle = { js, css, fontLicense };
  const code = previousRandomCode ?? randomBytes(18).toString('base64url');
  assert(/^[A-Za-z0-9_-]{24}$/.test(code), 'Expected a generated preview code');
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(code));
  const key = await crypto.subtle.importKey('raw', digest, 'AES-GCM', false, ['encrypt']);
  const iv = randomBytes(12);
  const bytes = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, gzipSync(JSON.stringify(bundle)));
  const sealed = Buffer.concat([iv, new Uint8Array(bytes)]).toString('base64');
  assert.deepEqual(await unlock(sealed, code), bundle);
  await assert.rejects(unlock(sealed, 'wrong'));
  const altered = Buffer.from(sealed, 'base64');
  altered[20] ^= 1;
  await assert.rejects(unlock(altered.toString('base64'), code));
  const logo = Array.from(
    { length: 10 },
    (_, i) => '<path transform="rotate(' + i * 36 + ' 16 16)" d="M13.45 0h5.1l-.9 13.6h-3.3Z"/>',
  ).join('');
  const html = local('index.html').replace('<!--logo-->', logo).replace('__SEALED__', sealed);
  const assets = { '/index.html': html, '/unlock.js': local('unlock.js') };
  assert(html.includes(sealed));
  assert(!JSON.stringify(assets).includes(code));
  // Send only assets to the hosting provider. Never log the return object.
  return { code, assets };
}
