// Private ChatGPT operator harness for a single disposable trial. No deployment or timers.
// Load only from a reviewed immutable git commit. The connector is NOT a restricted identity.
(async function trial(config, answers) {
  const {sha,db,kv,label,day} = config;
  if (!/^[0-9a-f]{40}$/.test(sha) || !/^[0-9a-f-]{36}$/.test(db) ||
      !/^[0-9a-f]{32}$/.test(kv) || !/^jw-66-cycle-[a-z0-9]{8}$/.test(label) ||
      !/^\d{4}-\d{2}-\d{2}$/.test(day)) throw Error('invalid trial');
  const scale=config.operation==='scale';
  if(scale && (!/^[a-f0-9]{32}$/.test(config.slot)||!Number.isSafeInteger(config.observed)))
    throw Error('missing window');
  const slot = 'trial-'+db+(scale?'-'+config.slot:'');
  let state = load(slot);
  if (state && (state.sha!==sha || state.kv!==kv || state.label!==label || state.day!==day))
    throw Error('trial identity changed');
  const github = async path => {
    const r = await tools.mcp__codex_apps__github_fetch_file({
      path,ref:sha,repository_full_name:'giacodmr/job-watch-milano'
    });
    const data = r.structuredContent || r.content[0]?.structuredContent;
    if (typeof data?.content!=='string') throw Error('source unavailable '+path);
    return data.content;
  };
  async function checkout() {
    const files = ['collector','collection_freshness','pipeline_state','location_policy',
      'enrich_semantic_jds','jd_retry','checkout_collector','dojo_collector','fineco_collector',
      'nexi_collector','paypal_collector','revolut_collector','unicredit_collector','worldline_collector'
    ].map(n=>n+'.py').concat(
      ['__init__','archive','backend','budget','collection','daily','details','operations','pages','pilot',
       'postings','queries','runner','scheduled','semantic','service','usage'].map(n=>'jw_backend/'+n+'.py'),
      ['companies_job_watch_v2','job_watch_rules','job_watch_batches','ats_mapping_jw1',
       'ats_mapping_jw2','ats_mapping_jw3','ats_mapping_jw4'].map(n=>n+'.json'));
    const dir = (await tools.exec_command({cmd:'mktemp -d /tmp/jwtrial.XXXXXXXXXX'})).output.trim();
    if (!/^\/tmp\/jwtrial\.[A-Za-z0-9]+$/.test(dir)) throw Error('workspace unavailable');
    for (let i=0;i<files.length;i+=4) {
      await Promise.all(files.slice(i,i+4).map(async path=>{
        const src = await github(path);
        for (let offset=0;offset<src.length;offset+=32000) {
          const chunk = src.slice(offset,offset+32000).replaceAll("'","'\\''");
          const r = await tools.exec_command({cmd:"cd "+dir+" && mkdir -p jw_backend && printf %s '"+
            chunk+"' >> "+path});
          if (r.exit_code!==0) throw Error('checkout failed');
        }
      }));
    }
    return dir;
  }
  async function cf(body) {
    const r=await tools.mcp__codex_apps__cloudflare_execute({truncate:false,
      code:"async()=>{const p='/accounts/'+accountId+'/';"+body+"}"});
    if (r.isError) throw Error('connector stopped');
    try { return JSON.parse(r.content[0].text); } catch { throw Error('unconfirmed connector result'); }
  }
  const limits = scale ? {query:720,put:220,get:220,delete:120} : {query:420,put:20,get:120,delete:20};
  async function remote(op,arg) {
    if(scale) {
      const now=Date.now();
      state.recent=state.recent.filter(t=>now-t<300000);
      if(state.recent.length>=500 || now>=(config.observed+1500)*1000)
        throw Error('rate or window cap');
      state.recent.push(now);
    }
    if (!Object.hasOwn(limits,op) || ++state.used[op]>limits[op] || ++state.used.api>(scale?720:490))
      throw Error('trial cap');
    store(slot,state);
    if (op==='query') {
      if (!/^(INSERT|UPDATE|DELETE|SELECT|WITH)\b/i.test(arg.sql.trim()) || !/jw_/.test(arg.sql))
        throw Error('unexpected statement');
      const out = await cf("let d=await cloudflare.request({method:'POST',path:p+'d1/database/"+
        db+"/query',body:"+JSON.stringify(arg)+"});let r=d.result[0];if(!r?.success||d.result.length!==1)"+
        "throw Error('SQL');return [r.results,r.meta]");
      if (!Array.isArray(out)||!out[1]) throw Error('query failed');
      state.used.reads+=out[1].rows_read;
      state.used.writes+=out[1].rows_written;
      if (!(state.used.reads<300000 && state.used.writes<15000)) throw Error('row cap');
      return out;
    }
    const key=op==='put'?arg[0]:arg;
    if (!/^jd1_[a-f0-9]{32}_[a-f0-9]{64}_[a-f0-9]{16}$/.test(key)) throw Error('invalid handle');
    const req={method:op.toUpperCase(),path:'storage/kv/namespaces/'+kv+'/values/'+key};
    if(op==='put') Object.assign(req,{body:arg[1],query:scale?{expiration:1797850800}:{expiration_ttl:7200},headers:{'Content-Type':'text/plain'}});
    const result=await cf('let x='+JSON.stringify(req)+';x.path=p+x.path;let r=await cloudflare.request(x);'+
      "return [x.method==='GET'?(typeof r==='string'?r:new TextDecoder().decode(r)):r.success]");
    if(!Array.isArray(result)) throw Error('KV failed');
    return result[0];
  }
  const send = async value => {
    const chars=JSON.stringify(value)+'\n';
    let line='';
    for(let i=0;i<35;i++) {
      const r=await tools.write_stdin({session_id:state.sid,chars:i?'':chars,
        yield_time_ms:i?3000:100,max_output_tokens:300000});
      line+=r.output;
      if(line.endsWith('\n')) return JSON.parse(line);
      if(!r.session_id) break;
    }
    throw Error('operator interrupted');
  };
  let frame;
  if (!state) {
    if(answers!==undefined) throw Error('no active batch');
    const dir=await checkout();
    const guard=await cf("let a=await cloudflare.request({method:'GET',path:p+'d1/database/"+db+
      "'});let k=await cloudflare.request({method:'GET',path:p+'storage/kv/namespaces'});"+
      "return [a.result.name,k.result.some(s=>s.id==='"+kv+"'&&s.title==='"+label+"')]");
    if(guard[0]!==label||guard[1]!==true) throw Error('unverified targets');
    const r=await tools.exec_command({cmd:'cd '+dir+' && stty raw -echo && exec /usr/bin/python3 -B -u -m jw_backend.scheduled',
      tty:true,yield_time_ms:1000});
    if(!r.session_id || !r.output.includes('["init",null]')) throw Error('operator unavailable');
    state={sha,kv,label,day,recent:[],sid:r.session_id,used:{query:0,put:0,get:0,delete:0,api:0,reads:0,writes:0}};
    store(slot,state);
    frame=await send(config);
  } else {
    if(state.done) return state.done;
    if(answers===undefined) return load(slot+'-pending');
    if(!state.batch || state.batch!==answers.batch || !Array.isArray(answers.rows)) throw Error('wrong batch');
    state.batch=null;
    store(slot,state);
    frame=await send(answers.rows);
  }
  for(;;) {
    const [op,data]=frame;
    if(op==='wait') {
      const ms=data*1000-Date.now();
      if(config.operation!=='acceptance' || state.waited || !Number.isSafeInteger(data) ||
         data>config.observed+1500 || ms>1500000) throw Error('trial timer refused');
      state.waited=true;
      store(slot,state);
      await new Promise(resolve=>setTimeout(resolve,Math.max(0,ms)+1000));
      frame=await send(true);
      continue;
    }
    if(op==='read') {
      state.batch=data.batch;
      store(slot,state);
      store(slot+'-pending',data);
      return data;
    }
    if(op==='done'||op==='stop') {
      const result={op,data,used:state.used};
      state.done=result;
      store(slot,state);
      store(slot+'-pending',null);
      await tools.write_stdin({session_id:state.sid,chars:'null\n',yield_time_ms:400});
      return result;
    }
    const reply=await remote(op,data);
    frame=await send(reply);
  }
})
