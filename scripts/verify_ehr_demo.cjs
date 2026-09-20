// Opt-in live browser acceptance: resets Maya and writes synthetic FHIR via UI.
// Never prints credentials or private links. Uses the existing staff authorization.
const { chromium } = require('../work/browser/node_modules/playwright');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs'), path = require('node:path');
const root = path.join(__dirname, '..');
const python = (args) => execFileSync(process.platform === 'darwin' ? '/usr/bin/arch' : path.join(root,'.venv/bin/python'), process.platform === 'darwin' ? ['-arm64',path.join(root,'.venv/bin/python'),...args] : args, {cwd:root,encoding:'utf8',stdio:['pipe','pipe','pipe']});
let stage = 'configuration';
(async () => {
  if (!process.argv.includes('--live-reset')) throw Error('Explicit --live-reset required');
  const cfg = JSON.parse(python(['-c',
    'import sys,json;sys.path.insert(0,"backend");from app.config import settings;s=settings();print(json.dumps({"app":s.public_app_origin,"api":s.public_api_origin,"staff":s.staff_token}))']));
  const browser = await chromium.launch({ executablePath: process.env.CHROME_EXECUTABLE || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const ehr = await context.newPage();
    stage = 'EHR sign-in';
    await ehr.goto(cfg.app + '/demo/ehr');
    await ehr.getByLabel('Staff access token', {exact:true}).fill(cfg.staff);
    await ehr.getByRole('button',{name:'Sign in',exact:true}).click();
    await ehr.getByRole('button',{name:'Reset Demo',exact:true}).waitFor();
    stage = 'reset through existing endpoint';
    await ehr.getByRole('button',{name:'Reset Demo',exact:true}).click();
    const resetResponse = ehr.waitForResponse(r => r.url().endsWith('/staff/demo/reset') && r.request().method() === 'POST');
    await ehr.getByRole('button',{name:'Reset to triage',exact:true}).click();
    const reset = await resetResponse;
    if (reset.status() !== 200) throw Error('Reset failed');
    const encounterId = (await reset.json()).encounter_id;
    const patientLink = ehr.getByRole('link',{name:'Open private patient view',exact:true});
    await patientLink.waitFor();
    stage = 'open separate patient tab';
    await context.addInitScript(() => {
      const Native = window.EventSource;
      window.__journeyEvents = [];
      window.EventSource = class extends Native {
        constructor(...args) { super(...args); this.addEventListener('journey.updated', e => window.__journeyEvents.push(JSON.parse(e.data))); }
      };
    });
    const popup = context.waitForEvent('page');
    await patientLink.click();
    const patient = await popup;
    await patient.waitForFunction(() => window.__journeyEvents.some(s => s.current_step === 'triage'));
    let navigations = 0;
    patient.on('framenavigated', frame => { if (frame === patient.mainFrame()) navigations++; });
    const before = await patient.evaluate(() => window.__journeyEvents.at(-1).revision);
    await ehr.screenshot({path:path.join(root,'work/ehr-before.png'),fullPage:true});
    async function record(expectedAction) {
      stage = 'record ' + expectedAction;
      const button = ehr.getByTestId('record-event');
      await button.waitFor();
      await ehr.waitForFunction(() => {const b=document.querySelector('[data-testid="record-event"]');return b && !b.disabled;});
      const request = ehr.waitForResponse(r => r.url().endsWith('/actions') && r.request().method() === 'POST');
      await button.click();
      const response = await request;
      const action = response.request().postDataJSON().action;
      if (action !== expectedAction || response.status() !== 202) throw Error('Unexpected action or write failure');
      const receipt = await response.json();
      await ehr.getByText(/CarePath journey revision advanced from/).waitFor();
      return receipt.command_id;
    }
    const started = Date.now();
    const commandId = await record('complete_triage');
    stage = 'patient SSE with no refresh';
    await patient.waitForFunction(baseline => window.__journeyEvents.some(s => s.revision > baseline && s.current_step === 'evaluation' && s.freshness.source === 'webhook'), before, {timeout:45000});
    if(navigations !== 0) throw Error('Patient was refreshed');
    const updated = await patient.evaluate(() => window.__journeyEvents.at(-1));
    const latencyMs = Date.now() - started;
    await patient.locator('.hero').getByRole('heading',{name:'Clinician evaluation',exact:true}).waitFor();
    await patient.screenshot({path:path.join(root,'work/ehr-patient-sse.png'),fullPage:true});
    console.log('PASS: EHR Complete Triage -> hosted Medplum -> webhook -> patient SSE, no refresh');
    stage = 'read back real Medplum resources and correlated DB event';
    const proof = JSON.parse(python(['-c',`
import sys,json,asyncio
sys.path.insert(0,'backend')
from app.db import Session,Encounter,Command,Update,Event
from app.fhir import fhir
from sqlalchemy import select
async def verify():
 with Session() as db:
  e=db.get(Encounter,sys.argv[1]);c=db.get(Command,sys.argv[2])
  resources=await fhir.resources(e.fhir_id,e.patient_id)
  changed=[r for r in resources if any(t.get('code')==c.id for t in r.get('meta',{}).get('tag',[]))]
  assert any(r['resourceType']=='Encounter' and r['status']=='triaged' for r in changed)
  assert any(r['resourceType']=='Task' and r['status']=='completed' for r in changed)
  updates=list(db.scalars(select(Update).where(Update.encounter_id==e.id,Update.revision>int(sys.argv[3]))))
  assert any(db.get(Event,u.event_id).kind=='webhook' for u in updates)
  print(json.dumps({'fhir_readback':True,'correlated_command':c.state,'webhook_projection':True,'resource_types':sorted(set(r['resourceType'] for r in changed))}))
asyncio.run(verify())`,encounterId,commandId,String(before)]));
    let answer = {mode:'skipped',fallback:null,revision:updated.revision};
    if (!process.argv.includes('--skip-advocate')) {
    stage = 'one Advocate question';
    await patient.getByRole('link',{name:'Ask CarePath',exact:true}).first().click();
    await patient.getByLabel('Your question',{exact:true}).fill('What just happened?');
    const questionResponse = patient.waitForResponse(r => r.url().endsWith('/ask') && r.request().method()==='POST');
    await patient.getByRole('button',{name:'Send question',exact:true}).click();
    const question = await questionResponse;
    if(question.status() !== 200)throw Error('Advocate failed');
    answer = await question.json();
    if(answer.revision !== updated.revision)throw Error('Advocate used old journey state');
    console.log(JSON.stringify({advocate_mode:answer.mode,fallback:answer.fallback,revision:answer.revision}));
    // Resume the same patient journey and leave it subscribed during diagnostic events.
    await patient.getByRole('link',{name:'Your journey',exact:true}).click();
    }
    const actions = ['start_evaluation','complete_evaluation','order_bloodwork','collect_sample','start_processing','complete_bloodwork','order_ct','authorize_consultation','start_ct','complete_ct','publish_imaging_report'];
    for(const action of actions) await record(action);
    stage = 'specialist eligibility and existing Network';
    await ehr.getByRole('heading',{name:'Preauthorized consultation is eligible',exact:true}).waitFor();
    const networkPopup = context.waitForEvent('page');
    await ehr.getByRole('link',{name:'Open CarePath Network',exact:true}).click();
    const network = await networkPopup;
    await network.waitForURL(cfg.app+'/network/'+encounterId);
    await network.getByText('submitted',{exact:true}).waitFor({timeout:90000});
    const traceResponse = await context.request.get(cfg.api+'/api/v1/network/encounters/'+encounterId);
    const trace = await traceResponse.json();
    if(trace.mode !== 'live' || trace.interactions.some(i=>i.mode!=='live'))throw Error('Expected production ANS');
    await patient.waitForFunction(() => window.__journeyEvents.some(s => s.nodes.some(n => n.key==='consultation' && n.phase==='request-sent')),null,{timeout:45000});
    await ehr.screenshot({path:path.join(root,'work/ehr-coordination.png'),fullPage:true});
    await network.screenshot({path:path.join(root,'work/ehr-network.png'),fullPage:true});
    const result={encounter_id:encounterId,triage_revision:updated.revision,triage_source:updated.freshness.source,triage_latency_ms:latencyMs,patient_navigations_during_triage:0,proof,advocate:{mode:answer.mode,fallback:answer.fallback,revision:answer.revision},network_stages:trace.interactions.map(i=>i.stage),network_mode:trace.mode,actions:['complete_triage',...actions]};
    fs.writeFileSync(path.join(root,'work/ehr-acceptance.json'),JSON.stringify(result,null,2));
    console.log(JSON.stringify(result));
  } finally { await browser.close(); }
})().catch(() => {console.error('EHR acceptance failed at: '+stage+'; no credentials logged');process.exit(1);});
