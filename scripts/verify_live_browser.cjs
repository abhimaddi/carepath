// Reads private test input; never logs tokens or private patient URLs.
const { chromium } = require('../work/browser/node_modules/playwright');
const fs = require('node:fs');
const path = require('node:path');
(async () => {
 const cfg=JSON.parse(fs.readFileSync(path.join(__dirname,'../work/live-browser.json'),'utf8'));
 const browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
 try {
  const contexts=await Promise.all([browser.newContext(),browser.newContext()]);
  const pages=await Promise.all(contexts.map(c=>c.newPage()));
  for(const page of pages){
   await page.addInitScript(()=>{
    const Native=window.EventSource; window.__journeyEvents=[];
    window.EventSource=class extends Native {constructor(...args){super(...args);this.addEventListener('journey.updated',e=>window.__journeyEvents.push(JSON.parse(e.data)));}};
   });
   await page.goto(cfg.patient_url);
   await page.getByRole('heading',{name:'Triage',exact:true}).waitFor();
  }
  const staffContext=await browser.newContext();
  const auth=await staffContext.request.post(cfg.api_origin+'/api/v1/auth/staff',{data:{token:cfg.staff_token}});
  if(!auth.ok())throw Error('Staff authentication failed');
  const staff=await staffContext.newPage();await staff.goto(cfg.staff_url);
  const button=staff.getByRole('button',{name:'complete triage',exact:true});await button.waitFor();
  const navs=[0,0]; pages.forEach((p,i)=>p.on('framenavigated',f=>{if(f===p.mainFrame())navs[i]++;}));
  const start=Date.now();await button.click();
  await Promise.all(pages.map(p=>p.waitForFunction(()=>window.__journeyEvents.some(s=>s.current_step==='evaluation'&&s.freshness.source==='webhook'),null,{timeout:30000})));
  const snapshots=await Promise.all(pages.map(p=>p.evaluate(()=>window.__journeyEvents.filter(s=>s.current_step==='evaluation').at(-1))));
  const visible=await Promise.all(pages.map(p=>p.locator('h2').allTextContents()));
  if(snapshots[0].revision!==snapshots[1].revision||navs.some(n=>n!==0))throw Error('Revision or navigation assertion failed');
  const result={encounter_id:cfg.encounter_id,revision:snapshots[0].revision,source:snapshots[0].freshness.source,browser_count:2,navigations_after_action:navs,action_to_both_browsers_ms:Date.now()-start,visible_headings:visible};
  fs.writeFileSync(path.join(__dirname,'../work/live-browser-result.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
 } finally {await browser.close();}
})().catch(e=>{console.error(e.name+': live browser validation failed; inspect state without printing private test input');process.exit(1);});
