import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';

const REPO = 'https://github.com/mehmetcerdik457-ctrl/Gpt-asistan';
const PANEL = 'https://kral-genesis-kontrol-20261027.cerdikmehmet476.chatgpt.site';
const CONTRACT = 'OMEGA-OWNER-API-V1';
const SHA = /^[0-9a-f]{40}$/;
const HOLD = reason => ({ status: 'HOLD', reason, providerVerified: false, commandVerified: false });

function httpsOrigin(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && url.origin === value &&
      !url.username && !url.password ? url.origin : null;
  } catch { return null; }
}

async function health(fetcher, origin, caller) {
  const response = await fetcher(origin + '/api/health', {
    method: 'GET', redirect: 'error',
    headers: { Origin: caller, Accept: 'application/json' },
    signal: AbortSignal.timeout(8000)
  });
  if (response.status !== 200 ||
      !response.headers.get('content-type')?.startsWith('application/json') ||
      !response.headers.get('cache-control')?.split(',').some(x => x.trim() === 'no-store') ||
      !response.headers.get('vary')?.split(',').some(x => x.trim().toLowerCase() === 'origin') ||
      response.headers.has('access-control-allow-credentials') ||
      response.headers.get('x-content-type-options') !== 'nosniff')
    throw new Error('HEALTH_HEADERS_INVALID');
  const reader = response.body?.getReader();
  if (!reader) throw new Error('HEALTH_BODY_INVALID');
  let size = 0; const chunks = [];
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 16384) { await reader.cancel(); throw new Error('HEALTH_BODY_LIMIT'); }
      chunks.push(Buffer.from(value));
    }
  } finally { reader.releaseLock(); }
  const body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  if (body?.contract !== CONTRACT || body?.status !== 'ok' ||
      body?.provider_verified !== false ||
      body?.authentication !== 'dual-p256-request-signature')
    throw new Error('HEALTH_CONTRACT_INVALID');
  return response.headers.get('access-control-allow-origin');
}

export async function preflight(input, fetcher = fetch) {
  if (!input || !SHA.test(input.expectedSha ?? '')) return HOLD('INVALID_EXPECTED_SHA');
  const d = input.deployment;
  if (!d || d.repository !== REPO) return HOLD('WRONG_REPOSITORY');
  if (d.commit !== input.expectedSha) return HOLD('SOURCE_SHA_MISMATCH');
  if (d.status !== 'live' || typeof d.id !== 'string' || !d.id.trim())
    return HOLD('DEPLOYMENT_NOT_LIVE');
  const origin = httpsOrigin(d.url);
  if (!origin || origin === PANEL) return HOLD('INVALID_GATEWAY_ORIGIN');
  try {
    const allowed = await health(fetcher, origin, PANEL);
    if (allowed !== PANEL) return HOLD('PANEL_CORS_NOT_CONFIGURED');
    const denied = await health(fetcher, origin, 'https://untrusted.invalid');
    if (denied !== null) return HOLD('UNEXPECTED_CORS_ALLOWANCE');
    return { status: 'HEALTH_ONLY', reason: 'HEALTH_AND_CORS_VERIFIED',
      sourceEvidence: 'SUPPLIED_DEPLOYMENT_METADATA', providerVerified: false, commandVerified: false };
  } catch (error) {
    return HOLD(['HEALTH_HEADERS_INVALID','HEALTH_BODY_INVALID','HEALTH_BODY_LIMIT',
      'HEALTH_CONTRACT_INVALID'].includes(error?.message) ? error.message : 'HEALTH_REQUEST_FAILED');
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const result = await preflight(JSON.parse(await readFile(process.argv[2], 'utf8')));
    console.log(JSON.stringify(result));
    process.exitCode = result.status === 'HEALTH_ONLY' ? 0 : 1;
  } catch { console.log(JSON.stringify(HOLD('INPUT_UNAVAILABLE'))); process.exitCode = 1; }
}
