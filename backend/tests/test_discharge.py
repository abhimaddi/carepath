"""Discharge regression tests. All FHIR and model operations use local fakes."""
import asyncio
from copy import deepcopy
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app import discharge, main
from app.actions import seed, apply_action, coding
from app.auth import mint
from app.db import Encounter, DischargeRecord, Event, Update, now
from app.journey import project, code
from app.discharge_models import DischargeGuide, DischargeReview, DischargeAnswer
from app.advocate import answer_question
from app.worker import process_event
from sqlalchemy import select

TEXT = 'Care team message: Your visit is complete.\nHome care: Rest at home today.\nFollow-up: Call your care team within two days.\nBody region: These instructions refer to the abdomen.'
HOME = 'Home care: Rest at home today.'
GUIDE = {'summary': {'text': 'Your visit is complete.', 'source_quote': 'Your visit is complete.'},
         'home_care': [{'text': HOME, 'source_quote': HOME}],
         'follow_up': [{'text': 'Call your care team within two days.', 'source_quote': 'Call your care team within two days.'}],
         'body_region': {'region': 'abdomen', 'text': 'These instructions refer to the abdomen.', 'source_quote': 'These instructions refer to the abdomen.'}}

class Provider:
    def __init__(self, raw=None, error=None, review=True, on_call=None):
        self.raw = deepcopy(GUIDE if raw is None else raw)
        self.error, self.review, self.on_call = error, review, on_call
        self.calls = []
    async def request(self, instruction, payload, schema):
        self.calls.append((instruction, payload, schema))
        if self.on_call: self.on_call()
        if self.error: raise self.error
        if schema is DischargeReview:
            return {key: self.review for key in DischargeReview.model_fields}
        return self.raw

@pytest.fixture
def visit(database):
    resources, fhir_id, patient_id = seed('triage-ready')
    snapshot = project(resources) | {'encounter_status': 'finished', 'revision': 1}
    with database() as db:
        enc = Encounter(fhir_id=fhir_id, patient_id=patient_id, revision=1, snapshot=snapshot)
        db.add(enc); db.commit()
        return enc.id, snapshot, fhir_id, patient_id

def fhir_communication(e, p, text=TEXT, **overrides):
    return {'resourceType':'Communication', 'id':'instructions', 'status':'completed',
            'encounter':{'reference':'Encounter/'+e}, 'subject':{'reference':'Patient/'+p},
            'topic':coding('discharge-instructions'), 'sent':'2026-09-20T10:00:00Z',
            'payload':[{'contentString':text}], **overrides}

def put_fhir(database, visit, text=TEXT):
    id, snapshot, e, p = visit
    with database() as db:
        stamp=discharge.sync_fhir_source(db,db.get(Encounter,id),snapshot,[fhir_communication(e,p,text)] if text else [])
        db.commit()
        return stamp

def test_discharge_is_engine_state_not_node_index():
    assert not discharge.is_discharged({'encounter_status':'in-progress','nodes':[{'key':'discharged','status':'completed'}]})
    assert discharge.is_discharged({'encounter_status':'finished','nodes':[]})

@pytest.mark.parametrize('change',[
    {'status':'entered-in-error'}, {'subject':{'reference':'Patient/other'}},
    {'encounter':{'reference':'Encounter/other'}}, {'topic':{}},
    {'payload':[{'contentAttachment':{'url':'https://example.invalid/note.pdf'}}]},
    {'payload':[{'contentString':'   '}]}, {'payload':[{'contentString':'x'*16001}]},
])
def test_only_usable_patient_bound_explicit_fhir_instructions(change):
    assert discharge.extract_fhir_source([fhir_communication('e','p',**change)],'e','p') == (None,[])

def test_source_precedence_preserves_patient_input(database,visit):
    id,*_=visit
    assert discharge.read_discharge(id).source_type is None
    saved=discharge.save_patient_source(id,TEXT)
    assert saved.source_type=='patient_text' and saved.status=='pending'
    put_fhir(database,visit,'Care team message: Updated hospital instructions.')
    selected=discharge.read_discharge(id)
    assert selected.source_type=='fhir' and selected.patient_text_saved
    assert selected.source_text=='Care team message: Updated hospital instructions.'
    with database() as db: assert db.get(DischargeRecord,id).patient_text==TEXT
    put_fhir(database,visit,None)
    assert discharge.read_discharge(id).source_text==TEXT

@pytest.mark.asyncio
@pytest.mark.parametrize('failure',[RuntimeError('429 private details'),RuntimeError('503'),TimeoutError('timeout')])
async def test_saved_before_provider_failure_and_retry_without_resubmission(database,visit,failure):
    id,*_=visit
    saved=discharge.save_patient_source(id,TEXT)
    def persisted():
        with database() as db:
            record=db.get(DischargeRecord,id)
            assert record.patient_text==TEXT and record.attempt_key=='attempt-one'
    provider=Provider(error=failure,on_call=persisted)
    failed=await discharge.generate_discharge(id,saved.source_fingerprint,'attempt-one',provider)
    assert failed.status=='failed' and failed.source_type=='patient_text' and failed.source_text==TEXT
    assert 'private details' not in failed.error
    assert discharge.read_discharge(id).source_text==TEXT
    calls=len(provider.calls)
    assert (await discharge.generate_discharge(id,saved.source_fingerprint,'attempt-one',provider)).status=='failed'
    assert len(provider.calls)==calls
    good=Provider()
    ready=await discharge.generate_discharge(id,saved.source_fingerprint,'attempt-two',good)
    assert ready.status=='ready' and ready.guide.home_care[0].text==HOME
    assert len(good.calls)==2
    assert discharge.read_discharge(id).guide==ready.guide
    await discharge.generate_discharge(id,saved.source_fingerprint,'refresh-key',good)
    assert len(good.calls)==2

@pytest.mark.asyncio
async def test_fhir_generation_failure_keeps_fhir_source(database,visit):
    put_fhir(database,visit)
    state=discharge.read_discharge(visit[0])
    result=await discharge.generate_discharge(visit[0],state.source_fingerprint,'fhir-attempt',Provider(error=RuntimeError()))
    assert result.status=='failed' and result.source_type=='fhir' and result.source_text==TEXT
    assert not result.patient_text_saved

@pytest.mark.asyncio
@pytest.mark.parametrize('raw',[
    {}, {'unexpected':'unsafe'}, {'summary':{'text':'Made up','source_quote':'Absent'}},
    {'home_care':[{'text':'Take 4 pills','source_quote':HOME}]},
    {'body_region':{'region':'liver','text':HOME,'source_quote':HOME}},
    {'body_region':{'region':'head','text':HOME,'source_quote':HOME}},
    {'medications':[{'name':'aspirin','text':HOME,'source_quote':HOME}]},
    {'follow_up':[{'timing':'tomorrow','text':HOME,'source_quote':HOME}]},
])
async def test_malformed_or_unsupported_guide_fails_without_losing_source(visit,raw):
    saved=discharge.save_patient_source(visit[0],TEXT)
    result=await discharge.generate_discharge(visit[0],saved.source_fingerprint,'bad-attempt',Provider(raw=raw))
    assert result.status=='failed' and result.guide is None and result.source_text==TEXT

@pytest.mark.asyncio
async def test_unsafe_semantic_review_rejected(visit):
    saved=discharge.save_patient_source(visit[0],TEXT)
    result=await discharge.generate_discharge(visit[0],saved.source_fingerprint,'review-fail',Provider(review=False))
    assert result.status=='failed' and result.source_text==TEXT

def test_optional_sections_and_region_enum():
    guide=discharge.validate_guide({'summary':GUIDE['summary']},'Care team message: Your visit is complete.').model_dump(exclude_none=True)
    assert list(guide)==['summary']
    with pytest.raises(ValidationError):
        DischargeGuide.model_validate({'body_region':{'region':'brain','text':HOME,'source_quote':HOME}})

@pytest.mark.asyncio
async def test_duplicate_inflight_and_expired_lease(visit,database):
    id,*_=visit
    saved=discharge.save_patient_source(id,TEXT)
    entered,release=asyncio.Event(),asyncio.Event()
    class Slow(Provider):
        async def request(self,*args):
            entered.set(); await release.wait(); return await super().request(*args)
    provider=Slow()
    task=asyncio.create_task(discharge.generate_discharge(id,saved.source_fingerprint,'slow-attempt',provider))
    await entered.wait()
    duplicate=await discharge.generate_discharge(id,saved.source_fingerprint,'other-attempt',Provider(error=AssertionError()))
    assert duplicate.generating
    assert discharge.read_discharge(id).generating
    release.set(); await task
    with database() as db:
        row=db.get(DischargeRecord,id);row.status='pending';row.started_at=now()-timedelta(minutes=10);row.guide=None;db.commit()
    assert discharge.read_discharge(id).status=='failed'
    assert (await discharge.generate_discharge(id,saved.source_fingerprint,'after-crash',Provider())).status=='ready'

@pytest.mark.asyncio
async def test_source_change_discards_old_inflight_result(database,visit):
    saved=discharge.save_patient_source(visit[0],TEXT)
    class Changing(Provider):
        async def request(self,*args):
            if not self.calls: put_fhir(database,visit,'Care team message: New hospital source.')
            return await super().request(*args)
    result=await discharge.generate_discharge(visit[0],saved.source_fingerprint,'old-source',Changing())
    assert result.source_type=='fhir' and result.guide is None and result.status=='pending'
    with database() as db: assert db.get(DischargeRecord,visit[0]).patient_text==TEXT

@pytest.mark.asyncio
async def test_worker_projects_discharge_and_source_in_same_commit(database,monkeypatch):
    # Real action -> FHIR-shaped store -> existing durable worker, without network.
    resources,e,p=seed('triage-ready')
    def advance(action):
        nonlocal resources
        changed=apply_action(resources,action,'fixture-'+action)
        changed_ids={r['id'] for r in changed}
        resources=[r for r in resources if r['id'] not in changed_ids]+changed
    for action in ['complete_triage','start_evaluation','complete_evaluation','order_bloodwork',
                   'collect_sample','start_processing','complete_bloodwork','order_ct',
                   'authorize_consultation','start_ct','complete_ct','publish_imaging_report']:
        advance(action)
    # Simulated human specialist response, never ANS or an automated clinician decision.
    consult=next(r for r in resources if r['resourceType']=='Task' and code(r)=='consultation')
    consult['status']='completed'
    consult['businessStatus']={'text':'specialist-input-received'}
    for action in ['begin_follow_up','complete_follow_up','begin_discharge']:
        advance(action)
    changes=apply_action(resources,'complete_discharge','test-discharge-command')
    ids={r['id'] for r in changes};resources=[r for r in resources if r['id'] not in ids]+changes
    assert any(r['resourceType']=='Communication' and r['payload'][0]['contentString'].startswith('SYNTHETIC') for r in changes)
    with database() as db:
        enc=Encounter(fhir_id=e,patient_id=p);db.add(enc);db.flush()
        event=Event(encounter_id=enc.id,dedupe_key='discharge-event',kind='webhook',payload={});db.add(event);db.commit();id,event_id=enc.id,event.id
    class Gateway:
        async def resources(self,*args):return deepcopy(resources)
    monkeypatch.setattr(discharge.settings(),'ans_mode','disabled')
    await process_event(event_id,Gateway())
    with database() as db:
        enc=db.get(Encounter,id);record=db.get(DischargeRecord,id)
        assert enc.snapshot['encounter_status']=='finished'
        assert enc.snapshot['discharge_source_version']==record.source_fingerprint
        assert record.source_type=='fhir' and 'abdominal' in record.source_text
        assert db.scalar(select(Update).where(Update.encounter_id==id)).snapshot==enc.snapshot
        assert 'payload' not in enc.snapshot and 'source_text' not in enc.snapshot

@pytest.mark.asyncio
async def test_post_discharge_advocate_grounding_and_fallback(visit):
    id,snapshot,*_=visit
    state=discharge.save_patient_source(id,TEXT).model_dump(exclude_none=True)
    answer=await answer_question(snapshot,'What did they tell me to do at home?',discharge=state)
    assert HOME in answer['answer'] and answer['fallback']
    answer=await answer_question(snapshot,'What medications are listed?',discharge=state)
    assert 'cannot see' in answer['answer']
    answer=await answer_question(snapshot,'What did my CT show?',discharge=state)
    assert 'cannot see' in answer['answer']
    good=Provider(raw={'answer':HOME,'source_quotes':[HOME],'patient_instructions':[HOME],'supporting_node_ids':[]})
    answer=await answer_question(snapshot,'What do I do at home?',good,discharge=state)
    assert answer['mode']=='provider'
    bad=Provider(raw={'answer':'Take aspirin','source_quotes':[HOME],'patient_instructions':['Take aspirin'],'supporting_node_ids':[]})
    answer=await answer_question(snapshot,'What medications?',bad,discharge=state)
    assert answer['fallback'] and 'aspirin' not in answer['answer']
    bad=Provider(raw={'answer':'The CT was normal','source_quotes':[],'patient_instructions':[],'supporting_node_ids':['check_in']},review=False)
    answer=await answer_question(snapshot,'What did my CT show?',bad,discharge=state)
    assert answer['fallback'] and 'normal' not in answer['answer']

def test_patient_endpoints_scope_save_reload_and_no_implicit_generation(database,visit,monkeypatch):
    id,*_=visit
    provider=Provider()
    monkeypatch.setattr(discharge,'configured_provider',lambda:provider)
    client=TestClient(main.app)
    path=f'/api/v1/journeys/{id}/discharge'
    assert client.get(path).status_code==401
    client.cookies.set('carepath_patient',mint(id))
    assert client.get(path).json().get('source_type') is None
    assert client.post(path+'/source',json={'text':'   '}).status_code==422
    saved=client.post(path+'/source',json={'text':TEXT}).json()
    assert saved['source_type']=='patient_text' and not provider.calls
    assert client.get(path).json()['source_text']==TEXT
    assert client.post(path+'/source',json={'text':TEXT}).status_code==200
    assert client.post(path+'/source',json={'text':'replacement'}).status_code==409
    assert client.post(path+'/generate',json={'source_fingerprint':saved['source_fingerprint']}).status_code==422
    ready=client.post(path+'/generate',headers={'Idempotency-Key':'browser-test'},json={'source_fingerprint':saved['source_fingerprint']})
    assert ready.status_code==200 and ready.json()['status']=='ready'
    assert client.get(path).json()['guide']==ready.json()['guide'] and len(provider.calls)==2
    assert client.get('/api/v1/journeys/someone-else/discharge').status_code==401
    with database() as db:
        e=db.get(Encounter,id);e.snapshot={**e.snapshot,'encounter_status':'in-progress'};db.commit()
    assert client.get(path).status_code==409
    assert client.post(path+'/source',json={'text':TEXT}).status_code==409


def test_multiple_fhir_sources_use_actual_timestamp_and_never_merge():
    newer=fhir_communication('e','p','New instructions',sent='2026-09-20T10:00:00Z')
    older=fhir_communication('e','p','Old instructions',sent='2026-09-20T11:00:00+02:00',id='other')
    text,_=discharge.extract_fhir_source([older,newer],'e','p')
    assert text=='New instructions'
    older['sent']=newer['sent']
    assert discharge.extract_fhir_source([older,newer],'e','p')==(None,[])
    older.pop('sent')
    assert discharge.extract_fhir_source([older,newer],'e','p')==(None,[])


def test_instruction_quote_cannot_drop_negation_or_condition():
    source='Home care: Do not take aspirin unless your care team tells you to.'
    with pytest.raises(ValueError):
        discharge.validate_guide({'home_care':[{'text':'take aspirin','source_quote':'take aspirin'}]},source)
    quote='Do not take aspirin unless your care team tells you to.'
    assert discharge.validate_guide({'home_care':[{'text':quote,'source_quote':quote}]},source).home_care[0].text==quote


@pytest.mark.asyncio
async def test_incomplete_cached_guide_requires_explicit_retry_without_losing_source(database, visit):
    id, *_ = visit
    saved = discharge.save_patient_source(id, TEXT)
    incomplete = {'summary': GUIDE['summary']}
    with pytest.raises(ValueError, match='omitted'):
        discharge.validate_guide(incomplete, TEXT)
    # A guide saved before the coverage check is retryable, never silently regenerated.
    with database() as db:
        record = db.get(DischargeRecord, id)
        record.guide, record.status, record.attempt_key = incomplete, 'ready', 'old-key'
        db.commit()
    state = discharge.read_discharge(id)
    assert state.status == 'failed' and state.guide is None and state.source_text == TEXT
    provider = Provider()
    assert (await discharge.generate_discharge(id, saved.source_fingerprint, 'old-key', provider)).status == 'failed'
    assert not provider.calls
    ready = await discharge.generate_discharge(id, saved.source_fingerprint, 'coverage-retry', provider)
    assert ready.status == 'ready' and ready.guide.follow_up and ready.guide.body_region
    assert len(provider.calls) == 2
    await discharge.generate_discharge(id, saved.source_fingerprint, 'later-key', provider)
    assert len(provider.calls) == 2


def test_coverage_retains_each_explicit_instruction_without_inventing_region_or_medication():
    source = 'Home care: Rest today.\nHome care: Keep the dressing dry.'
    with pytest.raises(ValueError, match='omitted'):
        discharge.validate_guide({'home_care': [{'text': 'Rest today.', 'source_quote': 'Rest today.'}]}, source)
    assert discharge.required_sections('Body region: Not specified.\nMedications: None listed.') == {}
