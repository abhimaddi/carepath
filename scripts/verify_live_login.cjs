// Browser regression: alias redirect, real form sign-in, and authenticated read.
// Secrets remain in process memory and are never printed.
const { chromium } = require('../work/browser/node_modules/playwright');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
let stage = 'configuration';
const root = path.join(__dirname, '..');
(async () => {
 const cfg = JSON.parse(execFileSync('/usr/bin/arch', ['-arm64', path.join(root,'.venv/bin/python'), '-c',
  'import sys,json;sys.path.insert(0,"backend");from app.config import settings;s=settings();from app.db import Session,Encounter;from sqlalchemy import select;db=Session();e=db.scalar(select(Encounter).where(Encounter.active==True));print(json.dumps({"token":s.staff_token,"app":s.public_app_origin,"api":s.public_api_origin,"encounter_id":e.id}))'], {cwd:root,encoding:'utf8'}));
 const eid=cfg.encounter_id;
 stage="browser launch";
 const browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
 try {
  const page=await browser.newPage();
  const alias=new URL(cfg.app);alias.hostname='localhost';
  stage='alias navigation';await page.goto(alias.origin+'/staff');
  if(new URL(page.url()).origin!==cfg.app)throw Error('Canonical redirect failed');
  stage='form fill';await page.getByLabel('Staff access token').fill(cfg.token);
  const response=page.waitForResponse(r=>r.url()===cfg.api+'/api/v1/auth/staff'&&r.request().method()==='POST');
  stage='login click';await page.getByRole('button',{name:'Sign in',exact:true}).click();
  stage="login response";const login=await response;if(login.status()!==200)throw Error('Login did not return 200');
  await page.getByRole('button',{name:'New triage-ready visit',exact:true}).waitFor();
  stage='authenticated staff page';await page.goto(cfg.app+'/staff/'+eid);
  await page.getByRole('link',{name:/Open Maya/}).waitFor();
  const errors=await page.locator('.error').allTextContents();if(errors.some(Boolean))throw Error('Staff view contains error');
  console.log(JSON.stringify({alias_redirect:'PASS',frontend_origin:cfg.app,api_origin:cfg.api,login_status:200,authenticated_staff_read:'PASS'}));
 }finally{await browser.close();}
})().catch(()=>{console.error('Live login browser verification failed at '+stage+' (credentials redacted)');process.exit(1);});
