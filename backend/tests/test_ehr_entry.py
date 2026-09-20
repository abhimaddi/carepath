from fastapi.testclient import TestClient
from app.main import app
from app.db import Encounter


def test_current_demo_requires_staff_and_only_reads_active_encounter(database):
    client = TestClient(app)
    assert client.get('/api/v1/staff/demo/current').status_code == 401
    client.post('/api/v1/auth/staff', json={'token': 'test-staff'})
    assert client.get('/api/v1/staff/demo/current').json()['encounter_id'] is None
    with database() as db:
        old = Encounter(fhir_id='old', patient_id='old-patient', active=False)
        current = Encounter(fhir_id='current', patient_id='current-patient', revision=7)
        db.add_all([old, current]); db.commit()
        current_id = current.id
    result = client.get('/api/v1/staff/demo/current')
    assert result.status_code == 200
    assert result.json()['encounter_id'] == current_id
    assert set(result.json()) == {'encounter_id', 'fhir_destination'}
    with database() as db:
        assert db.get(Encounter, current_id).revision == 7
        db.add(Encounter(fhir_id='another', patient_id='another-patient'))
        db.commit()
    assert client.get('/api/v1/staff/demo/current').status_code == 409
