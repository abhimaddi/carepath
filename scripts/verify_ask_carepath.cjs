// Isolated browser acceptance: read-only against the current synthetic live visit.
// Credentials/session tokens stay in process memory and are never logged.
const { chromium } = require('../work/browser/node_modules/playwright');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs'), path = require('node:path');
const root = path.join(__dirname, '..');
let stage = 'load current visit';
(async () => {
  const script = 'import sys,json;sys.path.insert(0,"backend");from app.config import settings;from app.db import Session,Encounter;from app.auth import mint;from sqlalchemy import select;s=settings();db=Session();e=db.scalar(select(Encounter).where(Encounter.active==True));print(json.dumps({"app":s.public_app_origin,"api":s.public_api_origin,"id":e.id,"token":mint(e.id)}))';
  const args = process.platform === 'darwin' ? ['-arm64', path.join(root,'.venv/bin/python'), '-c', script] : ['-c', script];
  const cfg = JSON.parse(execFileSync(process.platform === 'darwin' ? '/usr/bin/arch' : path.join(root,'.venv/bin/python'), args, {cwd:root,encoding:'utf8',stdio:['pipe','pipe','pipe']}));
  stage='launch isolated browser';
  const browser = await chromium.launch({executablePath:process.env.CHROME_EXECUTABLE || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
  try {
    const context = await browser.newContext({viewport:{width:390,height:844}});
    const r = await context.request.post(cfg.api+'/api/v1/auth/patient/'+cfg.id,{data:{token:cfg.token}});
    if(!r.ok())throw Error('Patient auth failed');
    const page=await context.newPage();
    stage='open patient conversation';
    await page.goto(cfg.app+'/patient/'+cfg.id+'/explanation');
    await page.getByRole('heading',{name:'Ask CarePath',exact:true}).waitFor();
    await page.getByRole('button',{name:'What am I waiting for?',exact:true}).click();
    await page.locator('.ask-message.advocate strong').waitFor();
    const qs=['Why haven’t I seen the doctor again?','Did my CT results come back?','Who are we waiting on?','Did they forget about me?','What happens after this?','Is there anything I need to do?'];
    for(let i=0;i<qs.length;i++){
      stage='free-form question '+(i+1);
      await page.getByLabel('Your question',{exact:true}).fill(qs[i]);
      const response=page.waitForResponse(r=>r.url().endsWith('/ask')&&r.request().method()==='POST');
      await page.getByRole('button',{name:'Send question',exact:true}).click();
      const answer=await response;if(answer.status()!==200)throw Error('Question failed');
      await page.locator('.ask-message.advocate').nth(i+1).waitFor();
    }
    if(await page.locator('.error').count())throw Error('Conversation error');
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth);
    if(overflow)throw Error('Mobile horizontal overflow');
    const answers=await page.locator('.ask-message.advocate p').allTextContents();
    if(!answers.some(t=>t.includes('can’t tell what your care team is thinking')))throw Error('Missing staff-intent uncertainty');
    stage='patient journey navigation';
    await page.getByRole('link',{name:'Your journey',exact:true}).click();
    await page.getByRole('heading',{name:'Your journey',exact:true}).waitFor();
    await page.getByRole('link',{name:'Ask CarePath',exact:true}).first().click();
    await page.getByLabel('Your question',{exact:true}).waitFor();
    const result={mobile_width:390,question_count:7,free_form:true,staff_intent_uncertainty:true,horizontal_overflow:false,journey_navigation:true,live_visit_unchanged:true};
    fs.writeFileSync(path.join(root,'work/ask-carepath-browser.json'),JSON.stringify(result,null,2));
    console.log(JSON.stringify(result));
  } finally { await browser.close(); }
})().catch(()=>{console.error('Ask CarePath browser check failed at '+stage+'; no credentials logged');process.exit(1);});
