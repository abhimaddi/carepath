// End-to-end live sponsor acceptance. Private tokens are never logged.
const {chromium}=require('../work/browser/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),{execFileSync}=require('node:child_process');
const root=path.join(__dirname,'..');
(async()=>{
 const cfg=JSON.parse(fs.readFileSync(path.join(root,'work/live-sponsor.json'),'utf8'));
 const browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
 try{
  const contexts=await Promise.all([browser.newContext(),browser.newContext()]);
  const pages=await Promise.all(contexts.map(c=>c.newPage()));
  for(const page of pages){
   await page.addInitScript(()=>{const Native=window.EventSource;window.__journeyEvents=[];window.EventSource=class extends Native{constructor(...args){super(...args);this.addEventListener('journey.updated',e=>window.__journeyEvents.push(JSON.parse(e.data)));}};});
   await page.goto(cfg.patient_url);
   await page.waitForFunction(()=>window.__journeyEvents.length>0);
  }
  const navs=[0,0];pages.forEach((p,i)=>p.on('framenavigated',f=>{if(f===p.mainFrame())navs[i]++;}));
  const staff=await browser.newContext();
  let r=await staff.request.post(cfg.api_origin+'/api/v1/auth/staff',{data:{token:cfg.staff_token}});if(!r.ok())throw Error('Staff auth failed');
  async function api(p){const r=await staff.request.get(cfg.api_origin+'/api/v1'+p);if(!r.ok())throw Error('API read failed');return r.json();}
  const before=await api('/staff/encounters/'+cfg.encounter_id);
  const pre=await api('/network/encounters/'+cfg.encounter_id);
  if(pre.mode!=='live'||pre.interactions.length)throw Error('Expected live ANS with no pre-imaging dispatch');
  r=await staff.request.post(cfg.api_origin+'/api/v1/staff/encounters/'+cfg.encounter_id+'/actions',{headers:{'Idempotency-Key':'live-sponsor-publish-imaging'},data:{action:'publish_imaging_report',expected_revision:before.revision}});if(!r.ok())throw Error('Imaging action failed');
  const started=Date.now();
  async function waitStage(stage){for(let i=0;i<180;i++){const n=await api('/network/encounters/'+cfg.encounter_id);if(n.interactions.some(x=>x.stage===stage))return n;await new Promise(r=>setTimeout(r,500));}throw Error('Timed out waiting for '+stage);}
  async function patientPhase(phase){await Promise.all(pages.map(p=>p.waitForFunction(phase=>window.__journeyEvents.some(s=>s.freshness.source==='webhook'&&s.nodes.some(n=>n.key==='consultation'&&n.phase===phase)),phase,{timeout:90000})));}
  let trace=await waitStage('submitted');
  const receipt=trace.interactions.find(x=>x.stage==='submitted').data.receipt_id;
  await patientPhase('request-sent');console.log('PASS: real discovery, verification, submission -> webhook -> two patient browsers');
  execFileSync(path.join(root,'.venv/bin/python'),[path.join(root,'scripts/specialist_hcp_remote.py'),receipt,'accepted'],{stdio:'pipe',timeout:40000});
  await waitStage('acknowledged');await patientPhase('acknowledged');console.log('PASS: synthetic human acknowledgement -> FHIR -> webhook -> patient SSE');
  execFileSync(path.join(root,'.venv/bin/python'),[path.join(root,'scripts/specialist_hcp_remote.py'),receipt,'completed'],{stdio:'pipe',timeout:40000});
  trace=await waitStage('completed');await patientPhase('specialist-input-received');
  const snapshots=await Promise.all(pages.map(p=>p.evaluate(()=>window.__journeyEvents.at(-1))));
  if(navs.some(n=>n!==0)||snapshots[0].revision!==snapshots[1].revision)throw Error('Refresh or inconsistent patient revision');
  if(snapshots.some(s=>s.current_step!=='clinician_follow_up'))throw Error('Follow-up not ready');
  if(trace.interactions.some(i=>i.mode!=='live'))throw Error('Fixture trace mixed into live flow');
  const networkPage=await staff.newPage();await networkPage.goto(cfg.app_origin+'/network/'+cfg.encounter_id);await networkPage.getByText('completed',{exact:true}).waitFor();
  const result={encounter_id:cfg.encounter_id,receipt_id:receipt,revision:snapshots[0].revision,source:'webhook',browser_count:2,navigations_after_action:navs,duration_ms:Date.now()-started,synthetic_hcp_actions:true,network_screen_verified:true,trace};
  fs.writeFileSync(path.join(root,'work/live-sponsor-result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify({encounter_id:cfg.encounter_id,revision:result.revision,stages:trace.interactions.map(i=>i.stage),source:result.source,navigations_after_action:navs}));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.name+': '+e.message.replace(/https?:\/\/\S+/g,'[URL]'));process.exit(1);});
