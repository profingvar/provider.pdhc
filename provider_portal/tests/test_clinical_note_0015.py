# ruff: noqa: S101, S105, S106 - pytest asserts; every credential here is fake
"""T-0015: PDHC Clinical Note v1.0, scheduled and spontaneous."""
import copy
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
import requests

from app.errors import APIError
from app.extensions import db
from app.models import (CarePlanCache, InboundRequest, ProviderTask,
                        SubmissionReceipt, TaskAuditLog)
from app.services import RequestMapper, clinical_note, plan_client

NOTE = '00000000-0000-4000-8000-00000000c101'
CARE_PLAN = '7b0c2a50-0000-4000-8000-0000000000c1'
PATIENT = '7b0c2a50-0000-4000-8000-0000000000a1'
CONTRACT = '7b0c2a50-0000-4000-8000-0000000000d1'
CSRF = 't0015-csrf-token'
SCHEDULED_HEADER = 'Samtal med skolsköterska'
EXT = 'urn:pdhc:fhir:extension:clinical-note-header'


def performed(code, display, **extra):
    return {'concept': {'coding': [{'system': 'urn:pdhc:concept', 'code': code,
                                    'display': display}], 'text': display}, **extra}


def service_request(sr, entries, care_plan_guid=CARE_PLAN):
    """What request.pdhc's fhir_builder_service emits: the contained CarePlan's
    id is the ORDER's; the real plan is in basedOn and identifier."""
    careplan = {'resourceType': 'CarePlan', 'id': f'careplan-{sr}', 'status': 'active',
                'title': 'Uppföljning', 'activity': [{'performedActivity': entries}]}
    resource = {'resourceType': 'ServiceRequest', 'id': sr, 'status': 'active',
                'contained': [careplan]}
    if care_plan_guid:
        careplan['identifier'] = [{'system': 'https://request.pdhc.se/fhir/CarePlan',
                                   'value': care_plan_guid}]
        resource['basedOn'] = [{'reference': f'CarePlan/{care_plan_guid}',
                                'type': 'CarePlan'}]
    return resource


class Answer:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.text = status, body, str(body)

    def json(self):
        if self._body is None:
            raise ValueError('no json')
        return self._body


ACCEPTED = Answer(202, {'status': 'accepted', 'receipt_guid': 'rcpt-1',
                        'action': 'created', 'care_plan_guid': CARE_PLAN,
                        'note_header': 'Clinical Note', 'note_origin': 'spontaneous'})


@pytest.fixture
def gateway():
    """The outbound HTTP boundary; everything on this side is the real code."""
    with patch('requests.Session.post', return_value=ACCEPTED) as post:
        yield post


@pytest.fixture
def web(app, client, provider):
    app.config['PROVIDER_GUID'] = provider.guid
    app.config['GATEWAY_SERVICE_URL'] = 'https://gateway.test/api/v1'
    user = app.extensions['keyauth']['User'](
        guid=str(uuid.uuid4()), username='t0015', role='admin', is_active=True)
    db.session.add(user)
    db.session.commit()
    with client.session_transaction() as sess:
        sess['keyauth_user'] = {'guid': user.guid, 'username': user.username,
                                'role': user.role}
        sess['_keyauth_csrf'] = CSRF
    return client


@pytest.fixture
def order(provider):
    def make(entries=None, status='acknowledged', care_plan_guid=CARE_PLAN,
             provider_guid=None, **inbound):
        sr = str(uuid.uuid4())
        fhir = service_request(sr, entries or [performed(NOTE, 'Clinical Note')],
                               care_plan_guid)
        careplan = fhir['contained'][0]
        pguid = provider_guid or provider.guid
        db.session.add(ProviderTask(
            receipt_token=sr, request_guid=sr, provider_guid=pguid, status=status,
            patient_guid=PATIENT, patient_name='Test Testsson',
            careplan_guid=f'careplan-{sr}', careplan_title='Uppföljning'))
        db.session.add(InboundRequest(**{
            'request_guid': sr, 'receipt_token': sr, 'provider_guid': pguid,
            'careplan_json': careplan, 'fhir_resource': fhir, 'checksum': 'x' * 64,
            'patient_guid': PATIENT, 'contract_guid': CONTRACT,
            'grant_token': 'test-grant', **inbound}))
        db.session.add(CarePlanCache(receipt_token=sr, careplan_json=careplan))
        db.session.commit()
        return sr
    return make


def report_form(value, concept=NOTE, **over):
    return {'keyauth_csrf_token': CSRF, 'obs_count': '1', 'transaction_guid_0': concept,
            'activity_guid_0': '', 'concept_guid_0': concept, 'kind_0': 'clinical_note',
            'response_type_0': 'text', 'value_0_0': value, **over}


def new_note(task, text='Patienten mår bättre.', **over):
    return {'keyauth_csrf_token': CSRF, 'task': task, 'note_header': 'Clinical Note',
            'text': text, **over}


def sent(gateway):
    assert gateway.call_count == 1
    return gateway.call_args.args[0], gateway.call_args.kwargs['json']


# ── validation ───────────────────────────────────────────────────────────

@pytest.mark.parametrize('raw,length', [
    ('x', 1), ('x' * 1024, 1024), ('  ' + 'å' * 1024 + '\n', 1024),
    ('🙂' * 1024, 1024), ('a\r\n' * 341 + 'b', 683)])
def test_text_accepts_1_to_1024_characters(raw, length):
    assert len(clinical_note.clean_text(raw)) == length


@pytest.mark.parametrize('raw', ['', '   \r\n\t ', 'x' * 1025, None, 120.0])
def test_text_refuses_empty_too_long_and_non_text(raw):
    with pytest.raises(APIError) as e:
        clinical_note.clean_text(raw)
    assert e.value.status_code == 422


def test_header_default_and_limit():
    assert clinical_note.clean_header(None) == 'Clinical Note'
    assert clinical_note.clean_header('  ') == 'Clinical Note'
    assert clinical_note.clean_header(' ' + 'h' * 120) == 'h' * 120
    with pytest.raises(APIError) as e:
        clinical_note.clean_header('h' * 121)
    assert e.value.details[0]['field'] == 'note_header'


# ── which CarePlan ───────────────────────────────────────────────────────

def test_care_plan_guid_is_never_the_contained_snapshot_id():
    fhir = service_request('sr-1', [])
    careplan = fhir['contained'][0]
    assert clinical_note.resolve_care_plan_guid(fhir, careplan) == CARE_PLAN
    assert clinical_note.resolve_care_plan_guid({}, careplan) == CARE_PLAN
    bare = service_request('sr-1', [], care_plan_guid=None)
    assert clinical_note.resolve_care_plan_guid(bare, bare['contained'][0]) is None


def download(care_plan_transactions, entries):
    fhir = service_request('sr-1', entries)
    return {'service_request_guid': 'sr-1', 'patient_guid': PATIENT, 'fhir_resource': fhir,
            'care_plan_guid': CARE_PLAN,
            'care_plan': {'care_plan_guid': CARE_PLAN,
                          'activities': [{'transactions': care_plan_transactions}]}}


def test_mapper_keeps_care_plan_guid_and_each_notes_header(app):
    bundle = download(
        [{'transaction_guid': 'tx-hr', 'concept_guid': 'c-hr', 'concept_name': 'Puls'},
         {'transaction_guid': 'tx-1', 'concept_guid': NOTE, 'note_header': 'Första'},
         {'transaction_guid': 'tx-2', 'concept_guid': NOTE, 'note_header': 'Andra'}],
        [performed('c-hr', 'Puls'), performed(NOTE, 'Clinical Note'),
         performed(NOTE, 'Clinical Note')])
    before = copy.deepcopy(bundle)
    inbound, task = RequestMapper.from_downloaded_bundle(bundle, 'p')
    assert task['careplan_guid'] == CARE_PLAN
    pa = inbound['careplan_json']['activity'][0]['performedActivity']
    assert [clinical_note.find_header(x) for x in pa] == [None, 'Första', 'Andra']
    assert [clinical_note.sidecar(x).get('transaction_guid') for x in pa] == [
        None, 'tx-1', 'tx-2']
    assert bundle == before                       # the FHIR resource is untouched


# ── scheduled ────────────────────────────────────────────────────────────

@pytest.mark.parametrize('extra', [
    {'note_header': SCHEDULED_HEADER},
    {'extension': [{'url': EXT, 'valueString': SCHEDULED_HEADER}]},
    {'_pdhc_clinical_note': {'note_header': SCHEDULED_HEADER}}])
def test_scheduled_note_shows_careplan_header_and_counter(web, order, extra):
    page = web.get(f'/tasks/{order([performed(NOTE, "Clinical Note", **extra)])}/report'
                   ).get_data(as_text=True)
    assert f'<strong>{SCHEDULED_HEADER}</strong>' in page
    assert f'<label for="note-0">{SCHEDULED_HEADER}</label>' in page
    assert 'name="value_0_0"' in page and 'maxlength="1024"' in page
    assert '0 / 1024' in page and 'js/clinical-note.js' in page
    assert 'addReading(0)' not in page


def test_scheduled_header_from_request_pdhc_activity_extension(web, order):
    """The one place request.pdhc's FHIR shape carries the header (T-0011)."""
    sr = order()
    cached = CarePlanCache.query.filter_by(receipt_token=sr).one()
    plan = copy.deepcopy(cached.careplan_json)
    plan['activity'][0]['extension'] = [{'url': EXT, 'valueString': SCHEDULED_HEADER}]
    cached.careplan_json = plan
    db.session.commit()
    page = web.get(f'/tasks/{sr}/report').get_data(as_text=True)
    assert f'<label for="note-0">{SCHEDULED_HEADER}</label>' in page


def test_scheduled_header_defaults(web, order):
    page = web.get(f'/tasks/{order()}/report').get_data(as_text=True)
    assert '<label for="note-0">Clinical Note</label>' in page


def test_scheduled_header_from_plan_definition(web, order):
    answers = {
        '/plandefinitions/pd': {'activities': [{
            'note_header': SCHEDULED_HEADER,
            'transactions': [{'concept_guid': NOTE, 'concept_name': 'Clinical Note'}]}]},
        '/lookup/response-types': [], f'/concepts/{NOTE}': {}}
    plan_client._cache.clear()
    with patch.object(plan_client, '_get', side_effect=answers.__getitem__):
        assert plan_client.concept_form_meta('pd')[NOTE]['note_header'] == SCHEDULED_HEADER
    plan_client._cache.clear()


def test_static_counter_script_is_served(web):
    assert web.get('/static/js/clinical-note.js').status_code == 200


def test_scheduled_note_is_sent_as_text_with_header_and_care_plan(web, order, gateway):
    sr = order([performed(NOTE, 'Clinical Note', note_header=SCHEDULED_HEADER)])
    # A note that looks like a number stays text; the form cannot rename it.
    resp = web.post(f'/tasks/{sr}/report',
                    data=report_form(' 120 ', kind_0='number', note_header_0='Annat'))
    assert resp.status_code == 302
    url, body = sent(gateway)
    assert url == f'https://gateway.test/api/v1/provider/report/{sr}'
    obs = body['report_payload']['observations'][0]
    assert (obs['value'], obs['response_type']) == ('120', 'text')
    assert obs['note_header'] == SCHEDULED_HEADER
    assert obs['care_plan_guid'] == CARE_PLAN
    assert obs['concept_guid'] == NOTE


def test_scheduled_note_uses_its_own_transaction_guid(web, order, gateway):
    sr = order([performed(NOTE, 'Clinical Note', _pdhc_clinical_note={
        'transaction_guid': 'tx-note', 'note_header': 'H'})])
    web.post(f'/tasks/{sr}/report', data=report_form('Hej'))
    assert sent(gateway)[1]['report_payload']['observations'][0][
        'transaction_guid'] == 'tx-note'


@pytest.mark.parametrize('value', ['', '  \r\n ', 'x' * 1025])
def test_scheduled_note_invalid_is_refused_and_kept_on_screen(web, order, gateway, value):
    sr = order()
    resp = web.post(f'/tasks/{sr}/report', data=report_form(value))
    page = resp.get_data(as_text=True)
    assert 'flash-error' in page and gateway.call_count == 0
    assert ProviderTask.query.filter_by(receipt_token=sr).one().status == 'acknowledged'
    if value.strip():
        assert value in page


def test_scheduled_note_without_care_plan_is_refused(web, order, gateway):
    sr = order(care_plan_guid=None)
    page = web.post(f'/tasks/{sr}/report', data=report_form('Hej')).get_data(as_text=True)
    assert 'no ongoing CarePlan' in page and gateway.call_count == 0


def test_other_measurements_are_unchanged(web, order, gateway):
    sr = order([performed('c-hr', 'Puls')], care_plan_guid=None)
    web.post(f'/tasks/{sr}/report',
             data=report_form('72', concept='c-hr', kind_0='text'))
    obs = sent(gateway)[1]['report_payload']['observations'][0]
    assert obs['value'] == 72.0
    assert 'note_header' not in obs and 'care_plan_guid' not in obs


REFUSED = 'Clinical Note report-back is not permitted by the active contract'


def test_scheduled_scope_violation_is_explained(web, order, gateway):
    gateway.return_value = Answer(403, {
        'code': 'SCOPE_VIOLATION', 'error': 'SCOPE_VIOLATION',
        'message': 'All observations are outside the contract return scope',
        'details': [{'observation_index': 0, 'concept_guid': NOTE,
                     'message': 'Concept not in contract return scope'}]})
    sr = order()
    page = web.post(f'/tasks/{sr}/report', data=report_form('Behåll mig')
                    ).get_data(as_text=True)
    assert REFUSED in page and 'Behåll mig' in page
    assert ProviderTask.query.filter_by(receipt_token=sr).one().status == 'acknowledged'


def test_missing_obligatory_concept_is_not_called_a_note_problem(web, order, gateway):
    gateway.return_value = Answer(403, {
        'code': 'SCOPE_VIOLATION', 'message': 'Missing obligatory concepts for completed status',
        'details': [{'missing_concept_guids': ['c-hr'], 'message': 'x'}]})
    page = web.post(f'/tasks/{order()}/report', data=report_form('Hej')
                    ).get_data(as_text=True)
    assert 'Missing obligatory concepts' in page and REFUSED not in page


SECRET = 'Hemlig anteckning om patienten'
TX_NOTE = '7b0c2a50-0000-4000-8000-0000000000e1'
NOTE_ENTRY = performed(NOTE, 'Clinical Note', _pdhc_clinical_note={
    'transaction_guid': TX_NOTE, 'note_header': SCHEDULED_HEADER})
NOTE_REFUSED = {'code': 'SCOPE_VIOLATION', 'concept_guid': NOTE, 'transaction_guid': TX_NOTE,
                'message': 'The contract does not name Clinical Note in its return scope'}
DENIED = Answer(403, {'code': 'SCOPE_VIOLATION', 'message': 'x',
                      'details': [{'observation_index': 0, **NOTE_REFUSED}]})


def partial(*others):
    """gateway 09166e7: the rest is stored, the note is listed."""
    return Answer(202, {'status': 'accepted', 'action': 'partial', 'observations_stored': 1,
                        'observations_rejected': [
                            *others, {'observation_index': 1, **NOTE_REFUSED}]})


def mixed_form(**over):
    return {**report_form('72', concept='c-hr', kind_0='number', obs_count='2'),
            'concept_guid_1': NOTE, 'transaction_guid_1': NOTE, 'value_1_0': SECRET, **over}


@pytest.fixture
def mixed_order(order):
    return order([performed('c-hr', 'Puls'), NOTE_ENTRY])


def stored_here(sr):
    return str([(r.payload_snapshot, r.action) for r in TaskAuditLog.query.all()]
               + [(r.message, r.status) for r in SubmissionReceipt.query.all()])


@pytest.mark.parametrize('final', [True, False])
def test_partial_report_is_not_success_and_keeps_the_text(web, mixed_order, gateway,
                                                         caplog, final):
    gateway.return_value = partial()
    caplog.set_level('DEBUG')
    resp = web.post(f'/tasks/{mixed_order}/report',
                    data=mixed_form(**({} if final else {'interim': '1'})))
    page = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert 'NOT saved' in page and REFUSED in page and 'flash-success' not in page
    assert f'>{SECRET}</textarea>' in page and SCHEDULED_HEADER in page
    assert SubmissionReceipt.query.one().status == 'partial'
    assert SECRET not in stored_here(mixed_order) and SECRET not in caplog.text
    # It stays on the task afterwards.
    task_page = web.get(f'/tasks/{mixed_order}').get_data(as_text=True)
    assert 'Clinical Note NOT saved' in task_page
    assert ('closed without the note' in task_page) is final
    assert f'/tasks/{mixed_order}/unsaved-notes' in task_page
    assert 'badge-warning">partial' in web.get('/receipts').get_data(as_text=True)


def test_other_refused_values_are_said_too(web, order, gateway):
    gateway.return_value = Answer(202, {'action': 'partial', 'observations_rejected': [
        {'observation_index': 0, 'code': 'OUT_OF_SCALE', 'concept_guid': 'c-hr'}]})
    sr = order([performed('c-hr', 'Puls')])
    page = web.post(f'/tasks/{sr}/report', data=report_form('72', concept='c-hr'),
                    follow_redirects=True).get_data(as_text=True)
    assert '1 value(s) were NOT saved' in page and 'flash-success' not in page
    assert REFUSED not in page and 'Clinical Note NOT saved' not in page


def test_retry_sends_only_the_note_with_its_first_time(web, mixed_order, gateway, caplog):
    gateway.return_value = partial()
    web.post(f'/tasks/{mixed_order}/report', data=mixed_form())
    first = gateway.call_args.kwargs['json']['report_payload']['observations'][1]
    row = TaskAuditLog.query.filter_by(action='clinical_note_refused').one()
    url, form = f'/tasks/{mixed_order}/unsaved-notes', {
        'keyauth_csrf_token': CSRF, f'text_{row.guid}': SECRET}
    caplog.set_level('DEBUG')

    gateway.return_value = DENIED                       # contract not updated yet
    page = web.post(url, data=form).get_data(as_text=True)
    assert REFUSED in page and f'>{SECRET}</textarea>' in page

    gateway.side_effect = requests.ConnectionError(SECRET)
    page = web.post(url, data=form).get_data(as_text=True)
    assert 'did not answer' in page and f'>{SECRET}</textarea>' in page
    gateway.side_effect = None

    gateway.return_value = Answer(202, {'action': 'created', 'receipt_guid': 'r2'})
    page = web.post(url, data=form, follow_redirects=True).get_data(as_text=True)
    assert 'Clinical Note saved' in page and 'NOT saved' not in page
    body = gateway.call_args.kwargs['json']
    (obs,) = body['report_payload']['observations']
    for key in ('recorded_at', 'value', 'note_header', 'transaction_guid', 'care_plan_guid'):
        assert obs[key] == first[key]
    assert body['status'] == 'in-progress'
    assert ProviderTask.query.one().status == 'completed'
    assert InboundRequest.query.one().provider_status == 'completed'
    assert SECRET not in stored_here(mixed_order) and SECRET not in caplog.text
    assert web.get(url).status_code == 302              # nothing left to send


def test_retry_validates_and_needs_csrf_and_the_providers_own_task(
        web, mixed_order, order, gateway):
    gateway.return_value = partial()
    web.post(f'/tasks/{mixed_order}/report', data=mixed_form())
    row = TaskAuditLog.query.filter_by(action='clinical_note_refused').one()
    url, calls = f'/tasks/{mixed_order}/unsaved-notes', gateway.call_count
    for text in ('', 'x' * 1025):
        page = web.post(url, data={'keyauth_csrf_token': CSRF, f'text_{row.guid}': text}
                        ).get_data(as_text=True)
        assert 'flash-error' in page
    assert web.post(url, data={f'text_{row.guid}': 'Hej'}).status_code in (400, 403)
    other = order(provider_guid=str(uuid.uuid4()))
    assert web.get(f'/tasks/{other}/unsaved-notes').status_code == 404
    assert gateway.call_count == calls


def test_full_refusal_keeps_text_time_and_task(web, order, gateway):
    gateway.return_value = DENIED
    sr = order([NOTE_ENTRY])
    page = web.post(f'/tasks/{sr}/report', data=report_form(SECRET)).get_data(as_text=True)
    assert 'Nothing in this report was saved' in page and SECRET in page
    at = gateway.call_args.kwargs['json']['report_payload']['observations'][0]['recorded_at']
    assert f'name="recorded_0_0" value="{at}"' in page
    assert ProviderTask.query.one().status == 'acknowledged'
    assert SubmissionReceipt.query.count() == 0 and SECRET not in stored_here(sr)
    gateway.return_value = ACCEPTED
    web.post(f'/tasks/{sr}/report', data=report_form(SECRET, recorded_0_0=at))
    assert gateway.call_args.kwargs['json']['report_payload']['observations'][0][
        'recorded_at'] == at


def test_warns_before_when_the_contract_refused_last_time(web, order, gateway):
    warning = 'did not permit Clinical Notes on'
    entries = [performed('c-hr', 'Puls'), NOTE_ENTRY]
    first, second, elsewhere = order(entries), order(entries), order(
        entries, contract_guid=str(uuid.uuid4()))
    form = f'/tasks/{second}/report'
    assert warning not in web.get(form).get_data(as_text=True)
    gateway.return_value = partial()
    web.post(f'/tasks/{first}/report', data=mixed_form())
    page = web.get(form).get_data(as_text=True)
    assert warning in page and 'closes the task without the note' in page
    assert warning in web.get(f'/clinical-notes/new?task={second}').get_data(as_text=True)
    assert warning not in web.get(f'/tasks/{elsewhere}/report').get_data(as_text=True)
    gateway.return_value = ACCEPTED                     # the contract was updated
    web.post(form, data=mixed_form(interim='1'))
    assert warning not in web.get(form).get_data(as_text=True)


def test_a_payload_that_is_not_an_object_still_goes_through(web, order, gateway):
    r = web.post(f'/tasks/{order()}/report', data={
        'keyauth_csrf_token': CSRF, 'provider_payload': '[1]'})
    assert r.status_code == 302 and SubmissionReceipt.query.one().status == 'submitted'


def test_questionnaire_refused_whole_says_nothing_was_saved(web, order, gateway):
    gateway.return_value = Answer(403, {'code': 'SCOPE_VIOLATION', 'message': 'x', 'details': [
        {'concept_guid': NOTE, 'message': 'The contract does not name Clinical Note'}]})
    sr = order([NOTE_ENTRY])
    page = web.post(f'/tasks/{sr}/report', data={
        'keyauth_csrf_token': CSRF, 'provider_payload':
            '{"resourceType": "QuestionnaireResponse", "item": [{"linkId": "%s", '
            '"answer": [{"valueString": "%s"}]}]}' % (NOTE, SECRET)}).get_data(as_text=True)
    assert 'Nothing in this report was saved' in page and SECRET in page
    assert ProviderTask.query.one().status == 'acknowledged'
    assert SubmissionReceipt.query.count() == 0 and SECRET not in stored_here(sr)


def test_api_partial_then_same_report_again_saves_the_note(
        client, app, mixed_order, api_key, auth_headers, gateway):
    app.config['GATEWAY_SERVICE_URL'] = 'https://gateway.test/api/v1'
    at = '2026-12-30T10:00:00+00:00'
    url, body = f'/api/v1/provider-tasks/{mixed_order}/report', {'provider_payload': {
        'observations': [{'transaction_guid': 'c-hr', 'value': 72, 'recorded_at': at},
                         {'transaction_guid': TX_NOTE, 'value': SECRET, 'recorded_at': at}]}}
    send = lambda: client.post(url, headers=auth_headers, json=body)  # noqa: E731
    gateway.return_value = partial()
    r = send()
    assert r.status_code == 200, r.get_json()
    for r in (r, None):
        if r is None:
            gateway.return_value = DENIED
            r = send()
        assert r.get_json()['action'] == r.get_json()['receipt']['status'] == 'partial'
        (lost,) = r.get_json()['notes_not_saved']
        assert (lost['transaction_guid'], lost['recorded_at']) == (TX_NOTE, at)
    gateway.return_value = Answer(202, {'action': 'created'})
    assert 'action' not in send().get_json()
    (obs,) = gateway.call_args.kwargs['json']['report_payload']['observations']
    assert (obs['transaction_guid'], obs['recorded_at'], obs['value']) == (TX_NOTE, at, SECRET)
    calls = gateway.call_count
    send()
    assert gateway.call_count == calls                  # saved: nothing to resend
    assert SECRET not in stored_here(mixed_order)


@pytest.mark.parametrize('value,status', [('Hej', 200), ('x' * 1025, 422), (' ', 422)])
def test_api_report_obeys_the_same_rule(client, order, api_key, auth_headers, gateway,
                                        app, value, status):
    app.config['GATEWAY_SERVICE_URL'] = 'https://gateway.test/api/v1'
    sr = order([performed(NOTE, 'Clinical Note', _pdhc_clinical_note={
        'transaction_guid': 'tx-note', 'note_header': SCHEDULED_HEADER})])
    resp = client.post(f'/api/v1/provider-tasks/{sr}/report', headers=auth_headers, json={
        'provider_payload': {'observations': [
            {'transaction_guid': 'tx-note', 'value': value}]}})
    assert resp.status_code == status
    if status == 200:
        obs = sent(gateway)[1]['report_payload']['observations'][0]
        assert (obs['note_header'], obs['care_plan_guid']) == (SCHEDULED_HEADER, CARE_PLAN)
    else:
        assert gateway.call_count == 0


# ── spontaneous ──────────────────────────────────────────────────────────

def test_new_note_form(web, order):
    sr = order()
    assert '>New Clinical Note</a>' in web.get(f'/tasks/{sr}').get_data(as_text=True)
    page = web.get(f'/clinical-notes/new?task={sr}').get_data(as_text=True)
    assert f'value="{CSRF}"' in page
    assert 'maxlength="120" value="Clinical Note"' in page
    assert 'maxlength="1024"' in page and '0 / 1024' in page
    assert 'selected' in page and CARE_PLAN in page


def test_new_note_is_sent_on_the_care_plan(web, order, gateway):
    sr = order()
    resp = web.post('/clinical-notes/new', data=new_note(
        sr, text='  Rad 1\r\nRad 2 ', note_header=' Hembesök ',
        patient_guid='someone-else', care_plan_guid='another-plan'))
    assert resp.status_code == 302 and resp.location.endswith(f'/tasks/{sr}')
    url, body = sent(gateway)
    assert url == 'https://gateway.test/api/v1/provider/clinical-note'
    assert datetime.fromisoformat(body.pop('recorded_at')).utcoffset() is not None
    assert body == {'patient_guid': PATIENT, 'care_plan_guid': CARE_PLAN,
                    'contract_guid': CONTRACT, 'service_request_guid': sr,
                    'grant_token': 'test-grant', 'note_header': 'Hembesök',
                    'text': 'Rad 1\nRad 2'}
    # The task goes on, and the text is not stored here.
    assert ProviderTask.query.filter_by(receipt_token=sr).one().status == 'acknowledged'
    assert SubmissionReceipt.query.filter_by(receipt_token=sr).count() == 1
    log = TaskAuditLog.query.filter_by(receipt_token=sr, action='clinical_note').one()
    assert log.payload_snapshot['care_plan_guid'] == CARE_PLAN
    assert 'Rad 1' not in str(log.payload_snapshot)


def test_new_note_needs_csrf(web, order, gateway):
    data = new_note(order())
    del data['keyauth_csrf_token']
    assert web.post('/clinical-notes/new', data=data).status_code in (400, 403)
    assert gateway.call_count == 0


def test_new_note_needs_login(client, gateway):
    assert client.get('/clinical-notes/new').status_code in (302, 401)


@pytest.mark.parametrize('over', [
    {'text': ''}, {'text': ' \r\n '}, {'text': 'x' * 1025}, {'note_header': 'h' * 121}])
def test_new_note_validation(web, order, gateway, over):
    resp = web.post('/clinical-notes/new', data=new_note(order(), **over))
    assert resp.status_code == 422 and gateway.call_count == 0


@pytest.mark.parametrize('kw', [
    {'care_plan_guid': None}, {'status': 'completed'}, {'status': 'cancelled'},
    {'grant_token': None}, {'provider_guid': 'another-provider'}])
def test_new_note_needs_an_ongoing_care_plan_of_this_provider(web, order, gateway, kw):
    sr = order(**kw)
    page = web.get('/clinical-notes/new').get_data(as_text=True)
    assert 'No patient has an ongoing CarePlan' in page
    assert web.post('/clinical-notes/new', data=new_note(sr)).status_code == 422
    assert gateway.call_count == 0


def test_one_choice_per_patient_and_care_plan(web, order):
    first, second = order(), order()
    page = web.get(f'/clinical-notes/new?task={first}').get_data(as_text=True)
    assert page.count(f'({CARE_PLAN})') == 1 and 'selected' in page
    assert second != first


def test_scope_violation_is_explained_and_the_text_kept(web, order, gateway):
    gateway.return_value = Answer(403, {'code': 'SCOPE_VIOLATION', 'message': 'internal'})
    sr = order()
    resp = web.post('/clinical-notes/new', data=new_note(sr, text='Behåll mig'))
    page = resp.get_data(as_text=True)
    assert resp.status_code == 403
    assert 'Clinical Note report-back is not permitted by the active contract' in page
    assert 'internal' not in page and 'Behåll mig' in page
    assert SubmissionReceipt.query.filter_by(receipt_token=sr).count() == 0


def test_another_403_is_not_called_a_scope_problem(web, order, gateway):
    gateway.return_value = Answer(403, {'code': 'GRANT_EXPIRED', 'message': 'Grant expired'})
    page = web.post('/clinical-notes/new', data=new_note(order())).get_data(as_text=True)
    assert 'Grant expired' in page and 'not permitted by the active contract' not in page


def test_gateway_422_reasons_are_shown(web, order, gateway):
    gateway.return_value = Answer(422, {'code': 'VALIDATION_ERROR', 'details': [
        {'field': 'text', 'message': 'too long'}]})
    resp = web.post('/clinical-notes/new', data=new_note(order()))
    assert resp.status_code == 422 and 'too long' in resp.get_data(as_text=True)


def test_resend_after_a_lost_answer_is_the_same_note(web, order, gateway):
    gateway.side_effect = requests.Timeout()
    sr = order()
    page = web.post('/clinical-notes/new', data=new_note(sr)).get_data(as_text=True)
    first = gateway.call_args.kwargs['json']
    assert 'did not answer' in page
    assert f'name="recorded_at" value="{first["recorded_at"]}"' in page.replace('&#43;', '+')
    gateway.side_effect = None
    web.post('/clinical-notes/new', data=new_note(sr, recorded_at=first['recorded_at']))
    assert gateway.call_args.kwargs['json'] == first


def test_recorded_at_only_accepts_a_recent_time_with_offset():
    now = datetime.now(timezone.utc)
    for bad in (None, '', 'x', '2026-12-30T10:00:00',
                (now - timedelta(days=2)).isoformat(), (now + timedelta(hours=1)).isoformat()):
        assert clinical_note.recorded_at_or_now(bad) != bad
