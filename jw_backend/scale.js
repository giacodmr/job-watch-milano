// Pinned two-day experiment. Call from the trusted task only. The reader returns rows.
(async function scale(pin, mode, answers) {
  if (!/^jw-66-cycle-[a-z0-9]{8}$/.test(pin.label) || !/^[0-9a-f]{40}$/.test(pin.sha) ||
      ![pin.dbHash,pin.kvHash,pin.baseline].every(h=>/^[a-f0-9]{64}$/.test(h)) ||
      !['run','close','backup'].includes(mode)) throw Error('invalid experiment');
  const now = Math.floor(Date.now()/1000);
  const local = new Date((now+3600)*1000).toISOString();
  const day = local.slice(0,10);
  if (mode==='run' && (day!==pin.day || !(
      (day==='2026-12-19' && local.slice(11,16)>='16:00' && local.slice(11,16)<'23:55') ||
      (day==='2026-12-20' && local.slice(11,16)>='04:00' && local.slice(11,16)<'12:40'))))
    return {op:'outside_window'};
  if (mode!=='run' && local<'2026-12-20T13:00') throw Error('early cleanup');

  // Serialized into the Cloudflare connector. Never return account ids or names of other resources.
  async function operator(pin, mode, day) {
    const p='/accounts/'+accountId+'/';
    const get=path=>cloudflare.request({method:'GET',path:p+path});
    const digest=async s=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',
      new TextEncoder().encode(s))),n=>n.toString(16).padStart(2,'0')).join('');
    async function catalog() {
      const d=await get('d1/database'),k=await get('storage/kv/namespaces');
      if(!d.success||!k.success||d.result.length!==d.result_info.total_count||
         k.result.length!==k.result_info.total_count) throw Error('incomplete catalog');
      const db=d.result.filter(x=>x.name===pin.label),kv=k.result.filter(x=>x.title===pin.label);
      if(db.length>1||kv.length>1||
         (db.length && await digest(db[0].uuid)!==pin.dbHash)||
         (kv.length && await digest(kv[0].id)!==pin.kvHash)) throw Error('identity mismatch');
      const ids=[...d.result.map(x=>'db:'+x.uuid),...k.result.map(x=>'kv:'+x.id)].sort();
      return {db:db[0]?.uuid,kv:kv[0]?.id,databases:d.result,spaces:k.result,
        original:await digest(ids.join('|'))===pin.baseline};
    }
    const a=await catalog();
    if(mode==='backup' && !a.db && !a.kv) return {op:'already_removed',original:a.original};
    if(mode==='run' && (!a.db||!a.kv)) throw Error('targets unavailable');
    const query=async (sql,params=[])=>{
      const r=await cloudflare.request({method:'POST',path:p+'d1/database/'+a.db+'/query',body:{sql,params}});
      if(!r.success||r.result.length!==1||!r.result[0].success) throw Error('query not confirmed');
      return r.result[0].results;
    };
    if(mode!=='run') {
      if(!a.db&&!a.kv) return {op:'already_removed',original:a.original};
      if(a.db && (await query("SELECT 1 FROM jw_control WHERE expires>unixepoch()")).length)
        return {op:'active_lock'};
      if(mode==='close') return {db:a.db,kv:a.kv,op:'inspect'};
      if(a.kv) {
        const r=await cloudflare.request({method:'DELETE',path:p+'storage/kv/namespaces/'+a.kv});
        if(!r.success) throw Error('KV deletion unconfirmed');
      }
      if(a.db) {
        const r=await cloudflare.request({method:'DELETE',path:p+'d1/database/'+a.db});
        if(!r.success) throw Error('D1 deletion unconfirmed');
      }
      const after=await catalog();
      return {op:'cleanup',absent:!after.db&&!after.kv,original:after.original};
    }
    const existing=await query("SELECT sealed,partial FROM jw_day WHERE day=? AND sealed IS NOT NULL",[day]);
    if(existing.length && !(await query("SELECT 1 FROM jw_document WHERE phase!='live' LIMIT 1")).length)
      return {op:'already_sealed',partial:existing[0].partial};
    const gql='query Usage($tag:String!,$day:Date!) { viewer { accounts(filter:{accountTag:$tag}) { '+
      'd1AnalyticsAdaptiveGroups(limit:1,filter:{date_geq:"2026-12-19",date_leq:$day}){sum{rowsRead rowsWritten}} '+
      'kvOperationsAdaptiveGroups(limit:20,filter:{date_geq:"2026-12-19",date_leq:$day}){dimensions{actionType} sum{requests}} '+
      'kvStorageAdaptiveGroups(limit:1000,filter:{date_geq:"2026-12-17",date_leq:$day}){dimensions{namespaceId} max{byteCount}} }}}';
    const usage=await cloudflare.request({method:'POST',path:'/graphql',body:{query:gql,variables:{tag:accountId,day}}});
    const u=usage.data?.viewer?.accounts?.[0];
    const valid=n=>Number.isSafeInteger(n)&&n>=0;
    if(usage.errors?.length||!u||u.d1AnalyticsAdaptiveGroups.length!==1||
       !u.kvOperationsAdaptiveGroups.length||u.kvOperationsAdaptiveGroups.length>=20||
       !u.kvStorageAdaptiveGroups.length||u.kvStorageAdaptiveGroups.length>=1000||
       a.databases.some(x=>!valid(x.file_size))) throw Error('incomplete measurement');
    const sizes=u.kvStorageAdaptiveGroups;
    if(a.spaces.some(x=>x.id!==a.kv&&!sizes.some(v=>v.dimensions.namespaceId.replaceAll('-','')===x.id)))
      throw Error('missing existing storage');
    // Count both days and allow the entire bounded test namespace even while analytics lags.
    const kvBytes=sizes.reduce((n,x)=>n+(valid(x.max.byteCount)?x.max.byteCount:NaN),220000000);
    const dbBytes=(await get('d1/database/'+a.db)).result.file_size;
    const totalBytes=a.databases.reduce((n,x)=>n+x.file_size,dbBytes);
    const d=u.d1AnalyticsAdaptiveGroups[0].sum;
    const outside={reads:500000+d.rowsRead,writes:15000+d.rowsWritten,gets:10000,
      puts:100,deletes:100,api:700,storage:100000000,growth:30000000};
    for(const x of u.kvOperationsAdaptiveGroups) {
      const key={read:'gets',write:'puts',delete:'deletes',list:'list'}[x.dimensions.actionType];
      if(!key||!valid(x.sum.requests)) throw Error('unknown KV usage');
      if(key!=='list') outside[key]+=x.sum.requests;
    }
    if(![kvBytes,dbBytes,totalBytes,d.rowsRead,d.rowsWritten,...Object.values(outside)].every(valid)||
       outside.reads>4500000||outside.writes>90000||outside.gets>90000||
       outside.puts>950||outside.deletes>950||kvBytes>850000000||
       dbBytes>400000000||totalBytes>4500000000) throw Error('headroom unavailable');
    if((await query("SELECT 1 FROM jw_scale_window WHERE state IN ('integrity_error','failed') LIMIT 1")).length)
      return {op:'integrity_stop'};
    const created=await query("INSERT INTO jw_scale_window(slot,requested,started) "+
      "SELECT lower(hex(randomblob(16))),?1,unixepoch() WHERE "+
      "(SELECT count(*) FROM jw_scale_window WHERE requested=?1)<8 "+
      "AND NOT EXISTS(SELECT 1 FROM jw_scale_window WHERE started>unixepoch()-1850) "+
      "RETURNING slot,started",[day]);
    if(!created.length) return {op:'busy_or_limit'};
    return {db:a.db,kv:a.kv,outside,kv_bytes:kvBytes,db_bytes:dbBytes,total_bytes:totalBytes,
      slot:created[0].slot,observed:created[0].started};
  }
  async function cf(code) {
    const r=await tools.mcp__codex_apps__cloudflare_execute({code,truncate:false});
    if(r.isError) throw Error('connector stopped');
    return JSON.parse(r.content[0].text);
  }
  const invoke=m=>cf('async()=>('+operator.toString()+')('+JSON.stringify(pin)+','+
    JSON.stringify(m)+','+JSON.stringify(day)+')');
  if(mode==='backup') return invoke(mode);
  if(mode==='close') {
    const target=await invoke('close');
    if(target.op!=='inspect') return target;
    let report;
    try {
      if(!target.db||!target.kv) throw Error('missing target');
      const checks=[
        'PRAGMA quick_check','PRAGMA foreign_key_check',
        'SELECT d.day,d.sealed,d.partial,d.delivery,d.selected,p.started,p.advanced,p.frozen,'+
        'coalesce(c.observed,p.observed) AS observed,coalesce(c.fresh,p.fresh) AS fresh,'+
        'coalesce(c.modified,p.modified) AS modified,coalesce(c.unchanged,p.unchanged) AS unchanged,'+
        'coalesce(c.filtered,p.filtered) AS filtered,coalesce(c.available,p.available) AS available,'+
        'p.evaluations,p.second_reads,p.receipts,p.unavailable,p.consumed,'+
        '(SELECT count(*) FROM jw_selection s WHERE s.day=d.day) AS snapshots '+
        'FROM jw_day d JOIN jw_progress p USING(day) LEFT JOIN jw_counts c USING(day) ORDER BY d.day',
        'SELECT f.day,f.source,s.status,f.code,f.observed AS area,t.attempts,t.throttled,t.seconds,'+
        't.rows_seen,t.pages,t.checkpoints FROM jw_fetch f JOIN jw_source s USING(day,source) '+
        'LEFT JOIN jw_scale_source t USING(day,source) ORDER BY f.day,f.priority',
        "SELECT requested,started,finished,state,used FROM jw_scale_window ORDER BY started",
        "SELECT state,count(*) AS n FROM jw_item GROUP BY state",
        "SELECT count(*) AS missing_receipts FROM jw_packet p LEFT JOIN jw_receipt r USING(token) "+
        "WHERE p.reply IS NOT NULL AND (r.n IS NOT p.n OR r.digest IS NULL)",
        "SELECT (SELECT count(*) FROM jw_recovery) AS recoveries,(SELECT count(*) FROM jw_budget WHERE blocked) AS blocked,"+
        "(SELECT count(*) FROM jw_item WHERE state IS NULL AND (info IS NOT NULL OR assessment IS NOT NULL)) AS residual,"+
        "(SELECT count(*) FROM jw_item WHERE lease IS NOT NULL) AS leased,"+
        "(SELECT count(*) FROM jw_document WHERE phase != 'live') AS garbage",
        "SELECT count(*) AS receipts,coalesce(sum(n),0) AS answers FROM jw_receipt",
        "SELECT count(*) AS unbound FROM jw_document d WHERE d.phase='live' AND NOT EXISTS "+
        "(SELECT 1 FROM jw_item j WHERE j.info->>'$.document'=d.handle)",
        "SELECT day,info->>'$.company' AS company,info->>'$.title' AS title,info->>'$.canonical_url' AS url,"+
        "assessment->>'$.score' AS score FROM jw_selection ORDER BY day,score DESC"
      ];
      report=await cf("async()=>{const p='/accounts/'+accountId+'/';const a=await cloudflare.request({method:'POST',"+
        "path:p+'d1/database/"+target.db+"/query',body:{batch:"+JSON.stringify(checks.map(sql=>({sql})))+"}});"+
        "if(!a.success||a.result.some(x=>!x.success))throw Error('check failed');"+
        "const k=await cloudflare.request({method:'GET',path:p+'storage/kv/namespaces/"+target.kv+"/keys'});"+
        "const d=await cloudflare.request({method:'POST',path:p+'d1/database/"+target.db+"/query',"+
        "body:{sql:\"SELECT handle FROM jw_document WHERE phase='live'\"}});"+
        "return {checks:a.result.map(x=>x.results),keys:k.result.length,match:!k.result_info?.cursor&&"+
        "JSON.stringify(k.result.map(x=>x.name).sort())===JSON.stringify(d.result[0].results.map(x=>x.handle).sort())}}");
      store('phase3-report',report);
    } catch { report={error:'inspection_failed'}; }
    const cleanup=await invoke('backup');
    return {op:'closed',report,cleanup};
  }

  const key='scale-'+pin.label+'-'+day;
  let cfg=load(key);
  if(!cfg || (answers===undefined && now-cfg.observed>=1850)) {
    store(key+'-finished',false);
    if(answers!==undefined) throw Error('no active window');
    const guard=await invoke('run');
    if(guard.op) return guard;
    cfg={...guard,label:pin.label,sha:pin.sha,day,trial:'temporary-free',operation:'scale'};
    store(key,cfg);
    const r=await tools.mcp__codex_apps__github_fetch_file({repository_full_name:'giacodmr/job-watch-milano',
      ref:pin.sha,path:'jw_backend/scheduled.js'});
    store(key+'-program',r.structuredContent.content);
  }
  if(cfg.sha!==pin.sha) throw Error('changed code');
  const result=await eval(load(key+'-program'))(cfg,answers);
  if(result && ['done','stop'].includes(result.op) && !load(key+'-finished')) {
    const state=result.op==='done'?result.data.state:'stop';
    const args=JSON.stringify([cfg.slot,state,JSON.stringify(result.used)]);
    await cf("async()=>{const r=await cloudflare.request({method:'POST',path:'/accounts/'+accountId+'/d1/database/"+
      cfg.db+"/query',body:{sql:'UPDATE jw_scale_window SET finished=unixepoch(),state=?2,used=?3 "+
      "WHERE slot=?1 AND finished IS NULL',params:"+args+"}});return {ok:r.success}}");
    store(key+'-finished',true);
  }
  return result;
})
