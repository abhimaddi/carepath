const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),ts=require('typescript');
const output={exports:{}};
new Function('exports',ts.transpileModule(fs.readFileSync(require.resolve('../lib/discharge.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText)(output.exports);
const {isDischarged,completedVisit,dischargeSlides}=output.exports;
const node=(key,status,dependencies=[])=>({key,label:key,status,unknown:false,dependencies});
test('mode depends on committed encounter status, not scenario indexes',()=>{
 assert.equal(isDischarged({encounter_status:'finished'}),true);
 assert.equal(isDischarged({encounter_status:'in-progress'}),false);
});
test('recap is a data-driven dependency order and omits future/uncertain nodes',()=>{
 const nodes=[node('custom-end','completed',['custom-start']),node('never-ordered','not_started'),node('custom-start','completed'),{...node('uncertain','completed'),unknown:true}];
 assert.deepEqual(completedVisit({nodes}).map(n=>n.key),['custom-start','custom-end']);
 assert.equal(nodes.length,4);
});
test('unsupported sections make no empty slides',()=>{
 assert.deepEqual(dischargeSlides({}).map(s=>s.kind),['journey']);
 const text={text:'Rest today.',source_quote:'Rest today.'};
 const slides=dischargeSlides({summary:text,medications:null,home_care:[text],follow_up:[],warning_signs:null});
 assert.deepEqual(slides.map(s=>s.title),['Your visit','Your discharge summary','At home']);
});
test('each medication and instruction has its own screen; region is optional',()=>{
 const text={text:'Source wording',source_quote:'Source wording'};
 const slides=dischargeSlides({medications:[{...text,name:'A'},{...text,name:'B'}],body_region:{...text,region:'abdomen'}});
 assert.deepEqual(slides.map(s=>s.kind),['journey','region','text','text']);
});

const mapping={exports:{}};
new Function('exports',ts.transpileModule(fs.readFileSync(require.resolve('../lib/body-regions.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText)(mapping.exports);
test('anatomy region mapping is allowlisted and uses anatomical left/right',()=>{
 const {regionContains}=mapping.exports;
 assert.equal(regionContains('abdomen',0,1.05),true);
 assert.equal(regionContains('abdomen',0,1.5),false);
 assert.equal(regionContains('left_arm',.22,1.2),true);
 assert.equal(regionContains('right_arm',.22,1.2),false);
 assert.equal(regionContains('liver',0,1.05),false);
});
