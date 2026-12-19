// node jw_backend/test_scale.js — isolated connector and time, no network.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {createHash,webcrypto}=require('node:crypto');
const crypto=webcrypto;
const program=eval(fs.readFileSync(__dirname+'/scale.js','utf8'));
const hash=s=>createHash('sha256').update(s).digest('hex');
const storeMap=new Map(),load=k=>storeMap.get(k),store=(k,v)=>storeMap.set(k,v);
const db='b'.repeat(36),kv='a'.repeat(32),label='jw-66-cycle-abcdefgh';
const pin={dbHash:hash(db),kvHash:hash(kv),baseline:hash('db:fixed|kv:saved'),day:'2026-12-19',sha:'1'.repeat(40),label};
const databases=[{name:label,uuid:db,file_size:1000},{name:'legacy',uuid:'fixed',file_size:2000}];
const spaces=[{id:kv,title:label},{id:'saved',title:'existing'}];
const listing=result=>({success:true,result,result_info:{total_count:result.length}});
let metering=true,active=false;
const accountId='example';
const cloudflare={request:async ({method,path,body})=>{
  const tail=path.replace('/accounts/example/','');
  if(method==='DELETE'){
    if(tail==='d1/database/'+db) databases.shift();
    else if(tail==='storage/kv/namespaces/'+kv) spaces.shift();
    else assert.fail('unexpected target');
    return {success:true};
  }
  if(tail==='d1/database') return listing(databases);
  if(tail==='storage/kv/namespaces') return listing(spaces);
  if(tail==='d1/database/'+db) return {result:databases[0]};
  if(tail==='storage/kv/namespaces/'+kv+'/keys') return listing([]);
  if(tail==='/graphql') return {data:{viewer:{accounts:[{
    d1AnalyticsAdaptiveGroups:[{sum:{rowsRead:10,rowsWritten:10}}],
    kvOperationsAdaptiveGroups:metering?[{dimensions:{actionType:'read'},sum:{requests:3}}]:[],
    kvStorageAdaptiveGroups:[{dimensions:{namespaceId:'saved'},max:{byteCount:32}}]
  }]}}};
  assert.equal(tail,'d1/database/'+db+'/query');
  if(body.batch) return listing(body.batch.map(()=>({success:true,results:[]})));
  const sql=body.sql;
  const rows=sql.startsWith('INSERT')?[{slot:'f'.repeat(32),started:Date.now()/1000}]:
    (sql.includes('jw_control') && active?[{}]:[]);
  return listing([{success:true,results:rows}]);
}};
const tools={
  mcp__codex_apps__cloudflare_execute:async ({code})=>({content:[{text:JSON.stringify(await eval(code)())}]}),
  mcp__codex_apps__github_fetch_file:async ()=>({structuredContent:{
    content:"async cfg=>({op:'done',data:{state:'processing'},used:{api:4}})"}})
};
(async()=>{
  Date.now=()=>Date.parse('2026-12-19T16:00:00Z');
  await assert.rejects(program({...pin,kvHash:hash('wrong')},'run'),/identity/);
  await assert.rejects(program(pin,'backup'),/early/);
  metering=false;
  await assert.rejects(program(pin,'run'),/measurement/);
  metering=true;
  assert.equal((await program(pin,'run')).op,'done');
  Date.now=()=>Date.parse('2026-12-20T13:00:00Z');
  assert.equal((await program(pin,'run')).op,'outside_window');
  active=true;
  assert.equal((await program(pin,'close')).op,'active_lock');
  active=false;
  const result=await program(pin,'close');
  assert.equal(result.report.match,true);
  assert.deepEqual(result.cleanup,{op:'cleanup',absent:true,original:true});
  assert.deepEqual(await program(pin,'backup'),{op:'already_removed',original:true});
  console.log('Scale connector safeguards passed');
})().catch(err=>{console.error(err);process.exitCode=1;});
