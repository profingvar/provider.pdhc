"""PDHC Clinical Note v1.0 (T-0015): free text from the provider.

Two ways in, one set of rules:

* scheduled   — a CarePlan measurement whose concept is the canonical Clinical
                Note. Sent as an ordinary observation in the report, with the
                CarePlan's ``note_header`` beside the value.
* spontaneous — written by the provider without a task asking for it, sent to
                gateway's ``POST /provider/clinical-note``.

Every note names the patient's ongoing CarePlan (``care_plan_guid``). A note
that cannot name one is refused here, before anything is sent.
"""
import copy
from datetime import datetime, timedelta, timezone

from flask import current_app

from ..errors import APIError

CONCEPT_GUID = '00000000-0000-4000-8000-00000000c101'
CONCEPT_NAME = 'Clinical Note'
DEFAULT_HEADER = 'Clinical Note'
MAX_TEXT = 1024
MAX_HEADER = 120
HEADER_EXTENSION = 'urn:pdhc:fhir:extension:clinical-note-header'
CARE_PLAN_SYSTEM = 'https://request.pdhc.se/fhir/CarePlan'

#: Set by the request mapper on a contained CarePlan's performedActivity: what
#: the download says about this note and the FHIR shape does not.
SIDECAR = '_pdhc_clinical_note'

OPEN_TASK_STATUSES = ('dispatched', 'acknowledged', 'in_progress')
ENDED_PLAN_STATUSES = ('completed', 'revoked', 'entered-in-error')

NO_CARE_PLAN = ('This Clinical Note cannot be sent: no ongoing CarePlan could '
                'be identified for the patient.')

SCOPE_REASON = ('Clinical Note report-back is not permitted by the active '
                'contract.')
ASK_ORDERER = ('Contact the ordering organisation if notes should be part of '
               'the contract.')
SCOPE_REFUSED = f'{SCOPE_REASON} The note was not saved. {ASK_ORDERER}'
REPORT_REFUSED = (f'{SCOPE_REASON} Nothing in this report was saved. '
                  f'{ASK_ORDERER}')
PARTLY_SAVED = (f'Only part of the report was saved. The Clinical Note was NOT '
                f'saved: {SCOPE_REASON} {ASK_ORDERER}')

#: TaskAuditLog actions. None of them ever holds the note or its header.
REFUSED = 'clinical_note_refused'          # dropped from a report otherwise saved
NOT_PERMITTED = 'clinical_note_denied'     # refused with everything sent
RESENT = 'clinical_note_resent'            # a REFUSED note saved afterwards


def is_clinical_note(concept_guid, concept_name=None):
    return (str(concept_guid or '').strip().lower() == CONCEPT_GUID
            or str(concept_name or '').strip().lower() == CONCEPT_NAME.lower())


# ── validation ───────────────────────────────────────────────────────────

def _invalid(field, message):
    return APIError(message, code='VALIDATION_ERROR', status_code=422,
                    details=[{'field': field, 'message': message}])


def clean_text(raw):
    """The trimmed note, 1..1024 Unicode characters, or APIError 422."""
    if not isinstance(raw, str):
        raise _invalid('text', 'The Clinical Note must be text')
    # A browser posts every line break as CR LF but counts it as one character.
    text = raw.replace('\r\n', '\n').replace('\r', '\n').strip()
    if not text:
        raise _invalid('text', 'The Clinical Note is empty')
    if len(text) > MAX_TEXT:
        raise _invalid('text', f'The Clinical Note is {len(text)} characters; '
                               f'the maximum is {MAX_TEXT}')
    return text


def clean_header(raw):
    """The trimmed header, 1..120 characters; blank means the default."""
    if raw is None:
        return DEFAULT_HEADER
    if not isinstance(raw, str):
        raise _invalid('note_header', 'The header must be text')
    header = raw.strip()
    if len(header) > MAX_HEADER:
        raise _invalid('note_header', f'The header is {len(header)} characters; '
                                      f'the maximum is {MAX_HEADER}')
    return header or DEFAULT_HEADER


# ── reading the CarePlan ─────────────────────────────────────────────────

def find_header(node):
    """The ``note_header`` a CarePlan node carries, or None. Reads the plain
    key and the FHIR extension, on the node or on its concept / coding."""
    if not isinstance(node, dict):
        return None
    found = node.get('note_header')
    if not found:
        for ext in node.get('extension') or []:
            if isinstance(ext, dict) and ext.get('url') == HEADER_EXTENSION:
                found = ext.get('valueString')
                break
    if isinstance(found, str) and found.strip():
        # Plan-defined, so it is shown rather than refused.
        return found.strip()[:MAX_HEADER]
    codings = node.get('coding')
    for child in (node.get(SIDECAR), node.get('concept'),
                  *(codings if isinstance(codings, list) else [])):
        header = find_header(child)
        if header:
            return header
    return None


def sidecar(performed_activity):
    side = (performed_activity.get(SIDECAR)
            if isinstance(performed_activity, dict) else None)
    return side if isinstance(side, dict) else {}


def attach_download_notes(careplan, care_plan):
    """Copy of the contained ``careplan`` whose Clinical Note entries also
    carry the header and the real transaction_guid from the download's
    ``care_plan``. The contained FHIR shape names the concept only, so two
    notes in one plan could not be told apart."""
    activities = care_plan.get('activities') if isinstance(care_plan, dict) else None
    notes = [t for a in activities or [] if isinstance(a, dict)
             for t in a.get('transactions') or [] if isinstance(t, dict)
             and is_clinical_note(t.get('concept_guid'), t.get('concept_name'))]
    if not careplan or not notes:
        return careplan
    careplan = copy.deepcopy(careplan)
    remaining = iter(notes)
    for activity in careplan.get('activity') or []:
        for pa in activity.get('performedActivity') or []:
            concept = pa.get('concept') or {}
            coding = (concept.get('coding') or [{}])[0]
            if not is_clinical_note(coding.get('code'), coding.get('display')):
                continue
            tx = next(remaining, None)
            if tx is None:
                return careplan
            pa[SIDECAR] = {
                'transaction_guid': tx.get('transaction_guid'),
                'note_header': find_header(tx),
                'requirement_type': tx.get('requirement_type'),
            }
    return careplan


def resolve_care_plan_guid(fhir_resource=None, careplan=None, task=None):
    """The guid of the patient's shared CarePlan, or None.

    NOT the contained CarePlan's ``id``: request.pdhc sets that to
    ``careplan-<ServiceRequest guid>``, a snapshot of the order. The real plan
    is named by ServiceRequest.basedOn and by the snapshot's identifier.
    """
    for ref in (fhir_resource or {}).get('basedOn') or []:
        parts = str((ref or {}).get('reference') or '').split('/')
        if 'CarePlan' in parts[:-1]:
            guid = parts[parts.index('CarePlan') + 1]
            if guid:
                return guid
    careplan = careplan if isinstance(careplan, dict) else {}
    identifiers = careplan.get('identifier')
    for ident in identifiers if isinstance(identifiers, list) else []:
        if (isinstance(ident, dict) and ident.get('system') == CARE_PLAN_SYSTEM
                and ident.get('value')):
            return ident['value']
    guid = (careplan.get('care_plan_guid') or careplan.get('careplan_guid')
            or getattr(task, 'careplan_guid', None))
    return guid if guid and not str(guid).startswith('careplan-') else None


# ── scheduled: inside a report ───────────────────────────────────────────

def prepare_report(provider_payload, receipt_token, provider_guid):
    """``provider_payload`` with every Clinical Note observation validated,
    trimmed and tied to its CarePlan. Payloads without one are returned as
    they came."""
    observations = (provider_payload.get('observations')
                    if isinstance(provider_payload, dict) else None)
    if not isinstance(observations, list):
        return provider_payload

    from ..models import CarePlanCache, InboundRequest, ProviderTask
    cached = CarePlanCache.query.filter_by(receipt_token=receipt_token).first()
    careplan = cached.careplan_json if cached else None
    plan_headers = _plan_note_headers(careplan)

    def is_note(obs):
        return isinstance(obs, dict) and (
            is_clinical_note(obs.get('concept_guid'))
            or is_clinical_note(obs.get('transaction_guid'))
            or 'note_header' in obs
            or obs.get('transaction_guid') in plan_headers)

    if not any(is_note(o) for o in observations):
        return provider_payload

    inbound = InboundRequest.query.filter_by(
        receipt_token=receipt_token, provider_guid=provider_guid).first()
    task = ProviderTask.query.filter_by(
        receipt_token=receipt_token, provider_guid=provider_guid).first()
    care_plan_guid = resolve_care_plan_guid(
        inbound.fhir_resource if inbound else None, careplan, task)
    if not care_plan_guid:
        raise APIError(NO_CARE_PLAN, code='CARE_PLAN_MISSING', status_code=422)

    out = []
    for obs in observations:
        if is_note(obs):
            header = obs.get('note_header') or plan_headers.get(obs.get('transaction_guid'))
            obs = dict(obs, value=clean_text(obs.get('value')), response_type='text',
                       note_header=clean_header(header), care_plan_guid=care_plan_guid)
        out.append(obs)
    return dict(provider_payload, observations=out)


# ── refused: the contract does not name Clinical Note ────────────────────

def names_a_note(refusals):
    """Is one of gateway's refusals about a Clinical Note? A missing
    obligatory measurement has the same code and is something else."""
    return any(isinstance(r, dict) and is_clinical_note(r.get('concept_guid'))
               for r in refusals or [])


def refused_notes(refusals, provider_payload):
    """The observations of ``provider_payload`` that gateway refused as notes."""
    observations = (provider_payload.get('observations')
                    if isinstance(provider_payload, dict) else None) or []
    found = []
    for refusal in refusals or []:
        if not names_a_note([refusal]):
            continue
        i = refusal.get('observation_index')
        if isinstance(i, int) and 0 <= i < len(observations):
            obs = observations[i]
        else:
            obs = next((o for o in observations if 'note_header' in o
                        and not any(o is f for f in found)), None)
        if obs is not None and not any(obs is f for f in found):
            found.append(obs)
    return found


def _contract_guid(receipt_token, provider_guid):
    from ..models import InboundRequest
    inbound = InboundRequest.query.filter_by(
        receipt_token=receipt_token, provider_guid=provider_guid).first()
    return inbound.contract_guid if inbound else None


def log_outcome(action, receipt_token, provider_guid, permitted, **facts):
    """Add (not commit) one audit row saying whether the contract let a note
    through. Callers pass identifiers and times only, never the note."""
    from ..extensions import db
    from ..models import TaskAuditLog
    row = TaskAuditLog(
        receipt_token=receipt_token, provider_guid=provider_guid, action=action,
        payload_snapshot={'note_permitted': permitted,
                          'contract_guid': _contract_guid(receipt_token, provider_guid),
                          **facts})
    db.session.add(row)
    return row


def log_refused(receipt_token, provider_guid, obs, payload_hash):
    return log_outcome(
        REFUSED, receipt_token, provider_guid, False, payload_hash=payload_hash,
        transaction_guid=obs.get('transaction_guid'),
        activity_guid=obs.get('activity_guid'),
        recorded_at=obs.get('recorded_at') or datetime.now(timezone.utc).isoformat())


def unsaved_notes(receipt_token, provider_guid):
    """The REFUSED rows of this task whose note has not been saved since."""
    from ..models import TaskAuditLog
    rows = (TaskAuditLog.query
            .filter(TaskAuditLog.receipt_token == receipt_token,
                    TaskAuditLog.provider_guid == provider_guid,
                    TaskAuditLog.action.in_((REFUSED, RESENT)))
            .order_by(TaskAuditLog.id).all())
    saved = {r.payload_snapshot.get('refusal_guid') for r in rows if r.action == RESENT}
    return [r for r in rows if r.action == REFUSED and r.guid not in saved]


def last_denied_at(contract_guid, provider_guid):
    """When this contract last refused a note, if nothing has passed since.
    Only gateway knows the contract; this is what it last answered."""
    from ..models import TaskAuditLog
    if not contract_guid:
        return None
    last = (TaskAuditLog.query
            .filter(TaskAuditLog.provider_guid == provider_guid,
                    TaskAuditLog.action.in_((REFUSED, NOT_PERMITTED, RESENT,
                                             'clinical_note', 'report',
                                             'interim_report')),
                    TaskAuditLog.payload_snapshot['contract_guid'].as_string()
                    == contract_guid)
            .order_by(TaskAuditLog.id.desc()).first())
    if last is None or last.payload_snapshot.get('note_permitted') is not False:
        return None
    return last.created_at


def header_for(receipt_token, refusal):
    from ..models import CarePlanCache
    cached = CarePlanCache.query.filter_by(receipt_token=receipt_token).first()
    return clean_header(_plan_note_headers(cached.careplan_json if cached else None).get(
        refusal.payload_snapshot.get('transaction_guid')))


def resend_refused(refusal, text, note_header=None):
    """Send a note the contract refused earlier once more, alone and with its
    first recorded_at. Always ``in-progress``: the rest of the report is
    already saved, and gateway never reopens a request that is completed."""
    from ..extensions import db
    from ..models import InboundRequest, SubmissionReceipt
    from .status_callback import StatusCallbackService

    token, provider_guid = refusal.receipt_token, refusal.provider_guid
    first = refusal.payload_snapshot
    obs = {'transaction_guid': first.get('transaction_guid'),
           'concept_guid': CONCEPT_GUID, 'value': text,
           'recorded_at': first.get('recorded_at')}
    if first.get('activity_guid'):
        obs['activity_guid'] = first['activity_guid']
    if note_header:
        obs['note_header'] = note_header
    payload = prepare_report({'observations': [obs]}, token, provider_guid)

    inbound = InboundRequest.query.filter_by(
        receipt_token=token, provider_guid=provider_guid).first()
    before = inbound.provider_status if inbound else None
    try:
        result = StatusCallbackService.push_status(
            token, provider_guid, 'in-progress', report_payload=payload) or {}
        denied = names_a_note(result.get('observations_rejected'))
    except APIError as e:
        if e.code != 'SCOPE_VIOLATION' or not names_a_note(e.details):
            raise
        denied = True
    if denied:
        log_outcome(NOT_PERMITTED, token, provider_guid, False)
        db.session.commit()
        raise APIError(SCOPE_REFUSED, code='SCOPE_VIOLATION', status_code=403)

    if inbound:
        inbound.provider_status = before      # the report's status still stands
    log_outcome(RESENT, token, provider_guid, True, refusal_guid=refusal.guid,
                gateway_receipt_guid=result.get('receipt_guid'),
                gateway_action=result.get('action'))
    receipt = SubmissionReceipt(
        receipt_token=token, provider_guid=provider_guid, status='submitted',
        message='Clinical Note saved',
        payload_hash=SubmissionReceipt.hash_payload(payload))
    db.session.add(receipt)
    db.session.commit()
    return receipt


def _plan_note_headers(careplan):
    """{transaction_guid: header or None} for the plan's Clinical Notes."""
    headers = {}
    for activity in (careplan or {}).get('activity') or []:
        for tx in activity.get('_pdhc_transactions') or []:
            if is_clinical_note(tx.get('concept_guid'), tx.get('concept_name')):
                headers[tx.get('transaction_guid') or CONCEPT_GUID] = find_header(tx)
        for pa in activity.get('performedActivity') or []:
            concept = (pa.get('concept') or {}) if isinstance(pa, dict) else {}
            coding = (concept.get('coding') or [{}])[0]
            if is_clinical_note(coding.get('code'), coding.get('display')):
                guid = sidecar(pa).get('transaction_guid') or coding.get('code')
                headers[guid] = find_header(pa) or find_header(
                    {'extension': activity.get('extension')})
    headers.pop(None, None)
    return headers


# ── spontaneous ──────────────────────────────────────────────────────────

def note_plan(task, inbound):
    """What a spontaneous note written from ``task`` belongs to, or None. An
    order that is completed or cancelled no longer gives the provider a
    CarePlan to write on."""
    if not task or not inbound or task.status not in OPEN_TASK_STATUSES:
        return None
    careplan = inbound.careplan_json or {}
    patient_guid = inbound.patient_guid or task.patient_guid
    guid = resolve_care_plan_guid(inbound.fhir_resource, careplan, task)
    if (not guid or not patient_guid or not inbound.grant_token
            or careplan.get('status') in ENDED_PLAN_STATUSES):
        return None
    return {
        'receipt_token': task.receipt_token,
        'patient_guid': patient_guid,
        'patient_name': task.patient_name,
        'care_plan_guid': guid,
        'careplan_title': task.careplan_title,
        'inbound': inbound,
    }


def find_note_plan(receipt_token, provider_guid):
    """``note_plan`` for one of this provider's own tasks, or None."""
    from ..models import InboundRequest, ProviderTask
    key = {'receipt_token': receipt_token, 'provider_guid': provider_guid}
    if not receipt_token or not provider_guid:
        return None
    return note_plan(ProviderTask.query.filter_by(**key).first(),
                     InboundRequest.query.filter_by(**key).first())


def ongoing_care_plans(provider_guid):
    """One entry per patient and ongoing CarePlan, newest order first."""
    from ..models import InboundRequest, ProviderTask
    tasks = (ProviderTask.query
             .filter(ProviderTask.provider_guid == provider_guid,
                     ProviderTask.status.in_(OPEN_TASK_STATUSES))
             .order_by(ProviderTask.created_at.desc()).all())
    inbound = {r.receipt_token: r for r in InboundRequest.query.filter(
        InboundRequest.provider_guid == provider_guid,
        InboundRequest.receipt_token.in_([t.receipt_token for t in tasks]))}
    plans = {}
    for task in tasks:
        plan = note_plan(task, inbound.get(task.receipt_token))
        if plan:
            plans.setdefault((plan['patient_guid'], plan['care_plan_guid']), plan)
    return list(plans.values())


def recorded_at_or_now(raw):
    """A resend after a lost answer keeps the first attempt's time: gateway
    ignores an identical note with the same recorded_at. Anything that is not
    a recent time with an offset is replaced by now."""
    now = datetime.now(timezone.utc)
    try:
        at = datetime.fromisoformat(raw or '')
        if now - timedelta(hours=24) <= at <= now + timedelta(minutes=1):
            return at.isoformat()
    except (TypeError, ValueError):   # unparseable, or no offset to compare
        pass
    return now.isoformat()


def submit_spontaneous(plan, provider_guid, note_header, text, recorded_at=None):
    """Send one note to gateway. Raises APIError when it was not accepted.
    ``plan`` comes from ``find_note_plan``: the patient, CarePlan and
    contract are the server's, never the form's."""
    from ..extensions import db
    from ..models import SubmissionReceipt
    from .upstream_client import UpstreamClient

    text, note_header = clean_text(text), clean_header(note_header)
    if not plan or not plan.get('care_plan_guid'):
        raise APIError(NO_CARE_PLAN, code='CARE_PLAN_MISSING', status_code=422)
    base_url = current_app.config.get('GATEWAY_SERVICE_URL')
    token = current_app.config.get('PROVIDER_TOKEN')
    if not base_url or not token:
        raise APIError('Clinical Notes cannot be sent: this portal is not '
                       'connected to the care system.',
                       code='NOT_CONFIGURED', status_code=503)

    inbound = plan['inbound']
    body = {
        'patient_guid': plan['patient_guid'],
        'care_plan_guid': plan['care_plan_guid'],
        # The grant context: gateway checks the patient and CarePlan with it.
        'service_request_guid': inbound.request_guid,
        'grant_token': inbound.grant_token,
        'note_header': note_header,
        'text': text,
        'recorded_at': recorded_at_or_now(recorded_at),
    }
    if inbound.contract_guid:
        body['contract_guid'] = inbound.contract_guid
    try:
        result = UpstreamClient(base_url=base_url,
                                provider_token=token).submit_clinical_note(body)
    except APIError as e:
        if e.code == 'SCOPE_VIOLATION':
            log_outcome(NOT_PERMITTED, plan['receipt_token'], provider_guid, False)
            db.session.commit()
        raise

    # The note itself is kept in the care record only, never here.
    db.session.add(SubmissionReceipt(
        receipt_token=plan['receipt_token'], provider_guid=provider_guid,
        status='submitted', message='Clinical Note sent',
        payload_hash=SubmissionReceipt.hash_payload(body)))
    log_outcome('clinical_note', plan['receipt_token'], provider_guid, True,
                care_plan_guid=plan['care_plan_guid'],
                gateway_receipt_guid=result.get('receipt_guid'),
                gateway_action=result.get('action'))
    db.session.commit()
    return result
