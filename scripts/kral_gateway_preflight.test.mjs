import test from 'node:test';
import assert from 'node:assert/strict';
import {preflight} from './kral_gateway_preflight.mjs';
const sha='0e38ffedc68baddb1b0b6453ada41acdfc9cda11';
const panel='https://kral-genesis-kontrol-20261027.cerdikmehmet476.chatgpt.site';
const input={expectedSha:sha,deployment:{repository:'https://github.com/mehmetcerdik457-ctrl/Gpt-asistan',commit:sha,status:'live',id:'synthetic-deploy',url:'https://gateway.example.test'}};
const payload={contract:'OMEGA-OWNER-API-V1',status:'ok',provider_verified:false,authentication:'dual-p256-request-signature'};
function response(origin, body=payload, extra={}) {
  const headers={'Content-Type':'application/json','Cache-Control':'no-store','Vary':'Origin','X-Content-Type-Options':'nosniff',...extra};
  if(origin) headers['Access-Control-Allow-Origin']=origin;
  return new Response(JSON.stringify(body),{status:200,headers});
}
test('exact allowed origin and wrong origin: health only, never provider or command proof',async()=>{
  const seen=[];
  const r=await preflight(input,async(url,opts)=>{seen.push(opts.headers.Origin);assert.equal(url,input.deployment.url+'/api/health');assert.equal(opts.redirect,'error');assert.equal(opts.method,'GET');return response(opts.headers.Origin===panel?panel:null);});
  assert.equal(r.status,'HEALTH_ONLY');assert.equal(r.providerVerified,false);assert.equal(r.commandVerified,false);assert.deepEqual(seen,[panel,'https://untrusted.invalid']);
});
test('wrong repository and SHA deny before network',async()=>{
  const never=()=>{throw Error('network must not be used')};
  assert.equal((await preflight({...input,deployment:{...input.deployment,repository:'https://github.com/mehmetcerdik457-ctrl/benim-uygulamam'}},never)).reason,'WRONG_REPOSITORY');
  assert.equal((await preflight({...input,deployment:{...input.deployment,commit:'a'.repeat(40)}},never)).reason,'SOURCE_SHA_MISMATCH');
});
test('non-live or non-HTTPS deployment rejected',async()=>{
  assert.equal((await preflight({...input,deployment:{...input.deployment,status:'pending'}})).reason,'DEPLOYMENT_NOT_LIVE');
  assert.equal((await preflight({...input,deployment:{...input.deployment,url:'http://gateway.example.test'}})).reason,'INVALID_GATEWAY_ORIGIN');
});
test('wildcard, missing CORS or second-origin allowance rejected',async()=>{
  assert.equal((await preflight(input,async()=>response('*'))).reason,'PANEL_CORS_NOT_CONFIGURED');
  assert.equal((await preflight(input,async()=>response(null))).reason,'PANEL_CORS_NOT_CONFIGURED');
  assert.equal((await preflight(input,async()=>response(panel))).reason,'UNEXPECTED_CORS_ALLOWANCE');
});
test('health cannot pretend to verify provider',async()=>{
  assert.equal((await preflight(input,async()=>response(panel,{...payload,provider_verified:true}))).reason,'HEALTH_CONTRACT_INVALID');
});
test('credentials or missing security header rejected',async()=>{
  assert.equal((await preflight(input,async()=>response(panel,payload,{'Access-Control-Allow-Credentials':'true'}))).reason,'HEALTH_HEADERS_INVALID');
});
test('timeout and invalid HTTP response never pass',async()=>{
  assert.equal((await preflight(input,async()=>{throw Error('timeout')})).reason,'HEALTH_REQUEST_FAILED');
  assert.equal((await preflight(input,async()=>new Response('{}',{status:401}))).reason,'HEALTH_HEADERS_INVALID');
});
test('oversize body rejected',async()=>{
  assert.equal((await preflight(input,async()=>response(panel,{...payload,extra:'x'.repeat(17000)}))).reason,'HEALTH_BODY_LIMIT');
});
