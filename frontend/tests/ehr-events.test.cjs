const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs'), ts = require('typescript');
const moduleOutput = {exports:{}};
const js = ts.transpileModule(fs.readFileSync(require.resolve('../lib/ehr-events.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
new Function('exports',js)(moduleOutput.exports);
const {nextHospitalEvent, recordedActivity} = moduleOutput.exports;
const node = (key,status='ready') => ({key,status,unknown:false});
test('uses permitted actions and skips completed FHIR milestones even if an old business phase remains allowed',()=>{
 assert.equal(nextHospitalEvent(['complete_bloodwork','order_ct'],[node('bloodwork','completed'),node('ct_scan','not_started')]).action,'order_ct');
});
test('clinician authorization is presented before CT acquisition and report publication',()=>{
 assert.equal(nextHospitalEvent(['start_ct','authorize_consultation'],[node('ct_scan'),node('consultation','not_started')]).action,'authorize_consultation');
});
test('does not invent available work or act on unknown/cancelled nodes',()=>{
 assert.equal(nextHospitalEvent([],[node('triage')]),undefined);
 assert.equal(nextHospitalEvent(['complete_triage'],[{...node('triage'),unknown:true}]),undefined);
 assert.equal(nextHospitalEvent(['complete_triage'],[node('triage','cancelled')]),undefined);
});

const scenarioKeys = ['check_in','triage','evaluation','bloodwork','ct_scan','imaging_report','consultation','clinician_follow_up','discharge_preparation','discharged'];
const snapshot = (states = {}, ordered = []) => ({
 nodes: scenarioKeys.map(key => node(key, states[key] || 'not_started')),
 journey_context: {nodes: scenarioKeys.map(key => ({key, order_recorded: ordered.includes(key)}))},
});
const visible = state => recordedActivity(state).map(n => n.key);
test('reset exposes completed check-in and ready triage without revealing future scenario nodes',()=>{
 const state = snapshot({check_in:'completed',triage:'ready'});
 assert.deepEqual(visible(state),['check_in','triage']);
 assert.equal(state.nodes.length,10);
 assert.equal(nextHospitalEvent(['complete_triage'],state.nodes).action,'complete_triage');
});
test('early evaluation reveals only recorded activity',()=>{
 assert.deepEqual(visible(snapshot({check_in:'completed',triage:'completed',evaluation:'in_progress'})),['check_in','triage','evaluation']);
});
test('explicit orders remain visible before a task starts; untouched nodes remain hidden',()=>{
 assert.deepEqual(visible(snapshot({},['bloodwork','ct_scan','consultation'])),['bloodwork','ct_scan','consultation']);
 assert.deepEqual(visible({nodes:[node('bloodwork','not_started')]}),[]);
});
test('recorded diagnostics and downstream activation progressively reveal milestones',()=>{
 const state = snapshot({bloodwork:'in_progress',ct_scan:'pending'});
 state.nodes.find(n=>n.key==='bloodwork').phase='processing';
 assert.deepEqual(visible(state),['bloodwork','ct_scan']);
 state.nodes.find(n=>n.key==='ct_scan').status='completed';
 state.nodes.find(n=>n.key==='imaging_report').status='pending';
 assert.deepEqual(visible(state),['bloodwork','ct_scan','imaging_report']);
 state.nodes.find(n=>n.key==='consultation').status='blocked';
 assert.deepEqual(visible(state),['bloodwork','ct_scan','imaging_report','consultation']);
 state.nodes.find(n=>n.key==='clinician_follow_up').status='ready';
 state.nodes.find(n=>n.key==='discharge_preparation').status='in_progress';
 state.nodes.find(n=>n.key==='discharged').status='completed';
 assert.deepEqual(visible(state),['bloodwork','ct_scan','imaging_report','consultation','clinician_follow_up','discharge_preparation','discharged']);
});
test('recorded cancelled or uncertain activity is retained without exposing unknown future status values',()=>{
 const state = snapshot({bloodwork:'cancelled',ct_scan:'blocked',consultation:'unrecognized'});
 state.nodes.find(n=>n.key==='ct_scan').unknown=true;
 assert.deepEqual(visible(state),['bloodwork','ct_scan']);
});
