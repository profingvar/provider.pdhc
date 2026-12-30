import os
from flask import render_template, request, flash, redirect, url_for, session, current_app, send_file, g
from . import web_bp
from ..models import Provider, ProviderTask, SubmissionReceipt, TaskAuditLog, SyncState, InboundRequest, GatewayReceipt
from ..services import AcknowledgementService, ReportSubmissionService, clinical_note
from ..errors import APIError
from pdhc_keyauth import login_required


def _get_provider_guid():
    """Return the provider GUID for this instance (from config)."""
    return current_app.config.get('PROVIDER_GUID')


@web_bp.route('/')
@login_required
def dashboard():
    pguid = _get_provider_guid()
    task_count = ProviderTask.query.filter_by(provider_guid=pguid).count() if pguid else 0
    pending_count = ProviderTask.query.filter_by(provider_guid=pguid, status='dispatched').count() if pguid else 0
    completed_count = ProviderTask.query.filter_by(provider_guid=pguid, status='completed').count() if pguid else 0
    receipt_count = SubmissionReceipt.query.filter_by(provider_guid=pguid).count() if pguid else 0
    gateway_receipt_count = GatewayReceipt.query.count()
    sync_status = None

    if pguid:
        state = SyncState.query.filter_by(provider_guid=pguid).first()
        sync_status = {
            'provider_name': current_app.config.get('PROVIDER_NAME', '—'),
            'provider_guid': pguid,
            'sync_enabled': current_app.config.get('SYNC_ENABLED', False),
            'last_sync_at': state.last_sync_at if state else None,
            'requests_synced': state.requests_synced if state else 0,
            'last_error': state.last_error if state else None,
            'inbound_count': InboundRequest.query.filter_by(provider_guid=pguid).count(),
        }

    return render_template('dashboard.html',
                           provider_name=current_app.config.get('PROVIDER_NAME', '—'),
                           task_count=task_count,
                           pending_count=pending_count,
                           completed_count=completed_count,
                           receipt_count=receipt_count,
                           gateway_receipt_count=gateway_receipt_count,
                           sync_status=sync_status)


@web_bp.route('/tasks')
@login_required
def task_list():
    pguid = _get_provider_guid()
    status_filter = request.args.get('status')
    query = ProviderTask.query.filter_by(provider_guid=pguid)
    if status_filter:
        query = query.filter_by(status=status_filter)
    tasks = query.order_by(ProviderTask.created_at.desc()).all()
    return render_template('tasks.html', tasks=tasks, status_filter=status_filter)


@web_bp.route('/tasks/<receipt_token>')
@login_required
def task_detail(receipt_token):
    from ..models import CarePlanCache
    pguid = _get_provider_guid()
    task = ProviderTask.query.filter_by(
        receipt_token=receipt_token, provider_guid=pguid
    ).first_or_404()
    audit_entries = TaskAuditLog.query.filter_by(
        receipt_token=receipt_token, provider_guid=pguid
    ).order_by(TaskAuditLog.created_at.desc()).all()
    inbound = InboundRequest.query.filter_by(
        receipt_token=receipt_token, provider_guid=pguid
    ).first()

    # Load careplan + goals for the detail view
    careplan = None
    goals_by_id = {}
    sr_notes = None
    cached = CarePlanCache.query.filter_by(receipt_token=receipt_token).first()
    if cached and cached.careplan_json:
        careplan = cached.careplan_json
    # Extract Goal resources and requester notes from the full FHIR resource
    if inbound and inbound.fhir_resource:
        fhir = inbound.fhir_resource
        for res in fhir.get('contained', []):
            if res.get('resourceType') == 'Goal':
                goals_by_id[res['id']] = res
        notes = fhir.get('note', [])
        if notes:
            sr_notes = notes[0].get('text', '')

    return render_template('task_detail.html', task=task,
                           unsaved_notes=clinical_note.unsaved_notes(receipt_token, pguid),
                           audit_entries=audit_entries, inbound=inbound,
                           careplan=careplan, goals_by_id=goals_by_id,
                           sr_notes=sr_notes,
                           can_write_note=clinical_note.note_plan(task, inbound) is not None)


@web_bp.route('/tasks/<receipt_token>/accept', methods=['POST'])
@login_required
def accept_task(receipt_token):
    pguid = _get_provider_guid()
    notes = request.form.get('notes', '').strip() or None
    try:
        AcknowledgementService.acknowledge(receipt_token, pguid, notes=notes)
        flash('Task acknowledged', 'success')
    except APIError as e:
        flash(e.message, 'error')
    return redirect(url_for('web.task_detail', receipt_token=receipt_token))


@web_bp.route('/tasks/<receipt_token>/report', methods=['GET', 'POST'])
@login_required
def submit_report(receipt_token):
    pguid = _get_provider_guid()
    task = ProviderTask.query.filter_by(
        receipt_token=receipt_token, provider_guid=pguid
    ).first_or_404()

    # Extract transaction fields from the cached careplan for the guided form
    from ..models import CarePlanCache
    transactions = []
    cached = CarePlanCache.query.filter_by(receipt_token=receipt_token).first()
    if cached and cached.careplan_json:
        cp = cached.careplan_json
        for activity in cp.get('activity', []):
            activity_guid = activity.get('_pdhc_activity_guid', '')
            pdhc_txns = activity.get('_pdhc_transactions', [])
            if pdhc_txns:
                for tx in pdhc_txns:
                    transactions.append({
                        'transaction_guid': tx.get('transaction_guid', ''),
                        'activity_guid': tx.get('activity_guid', activity_guid),
                        'concept_guid': tx.get('concept_guid', ''),
                        'concept_name': tx.get('concept_name', ''),
                        'unit': tx.get('unit', ''),
                        'requirement_type': tx.get('requirement_type') or 'required',
                        'note_header': clinical_note.find_header(tx),
                    })
            else:
                # Fallback 1: legacy detail.code.coding shape.
                detail = activity.get('detail', {})
                for coding in detail.get('code', {}).get('coding', []):
                    transactions.append({
                        'transaction_guid': coding.get('code', ''),
                        'activity_guid': activity_guid,
                        'concept_guid': coding.get('code', ''),
                        'concept_name': coding.get('display', ''),
                        'unit': '',
                        'requirement_type': 'required',
                    })
                # Fallback 2: the R5 goal-concept shape that request.pdhc /
                # gateway now emit — activity[].performedActivity[].concept.
                # These careplans carry no _pdhc_transactions sidecar, so the
                # guided form used to render empty (only the JSON box showed).
                # The concept code here is the transaction's concept_guid
                # (fhir_builder._build_r5_activity emits txn['concept_guid']),
                # which gateway.report_ingestion maps back to the real
                # transaction via its concept_guid→txn lookup — so sending the
                # concept guid as transaction_guid is resolved correctly on the
                # return leg.
                for pa in activity.get('performedActivity', []):
                    concept = pa.get('concept', {}) if isinstance(pa, dict) else {}
                    codings = concept.get('coding') or []
                    coding = codings[0] if codings else {}
                    code = coding.get('code', '')
                    if not code:
                        continue
                    note = clinical_note.sidecar(pa)
                    transactions.append({
                        'transaction_guid': note.get('transaction_guid') or code,
                        'activity_guid': activity_guid,
                        'concept_guid': code,
                        'concept_name': coding.get('display') or concept.get('text', ''),
                        'unit': '',
                        'requirement_type': note.get('requirement_type') or 'required',
                        'note_header': (clinical_note.find_header(pa)
                                        or clinical_note.find_header(
                                            {'extension': activity.get('extension')})),
                    })

    # Enrich each requested observation with plan.pdhc widget metadata
    # (response widget kind, unit, limits, slider anchors, options,
    # requirement_type) so the form renders proper inputs and the values
    # we emit match the gateway's canonical response_type. Fail-soft: an
    # unreachable plan.pdhc leaves the plain text-input fallback.
    from ..services import plan_client
    _cp = cached.careplan_json if (cached and cached.careplan_json) else {}
    meta_by_concept = plan_client.concept_form_meta(
        plan_client.plandef_guid_from_careplan(_cp))
    for tx in transactions:
        m = meta_by_concept.get(tx.get('concept_guid'))
        if m:
            tx['kind'] = m['kind']
            tx['response_type'] = m['response_type']
            tx['unit'] = m['unit'] or tx.get('unit', '')
            tx['min'] = m['min']
            tx['max'] = m['max']
            tx['step'] = m['step']
            tx['anchor_low'] = m['anchor_low']
            tx['anchor_high'] = m['anchor_high']
            tx['options'] = m['options']
            tx['requirement_type'] = m['requirement_type'] or tx.get('requirement_type')
        else:
            tx.setdefault('kind', 'text')
            tx.setdefault('response_type', 'numeric')
        # T-0015: a Clinical Note is a text box under the CarePlan's header,
        # also when plan.pdhc could not be asked.
        if clinical_note.is_clinical_note(tx.get('concept_guid'), tx.get('concept_name')):
            tx.update(kind='clinical_note', response_type='text', unit='',
                      min=None, max=None, step=None, options=[],
                      note_header=(tx.get('note_header') or (m or {}).get('note_header')
                                   or clinical_note.DEFAULT_HEADER))

    inbound = InboundRequest.query.filter_by(
        receipt_token=receipt_token, provider_guid=pguid).first()

    def _page():
        return render_template(
            'report_form.html', task=task, transactions=transactions,
            payload_raw=request.form.get('provider_payload'),
            note_denied_at=clinical_note.last_denied_at(
                inbound.contract_guid if inbound else None, pguid))

    if request.method == 'POST':
        import json
        from datetime import datetime as dt, timezone as tz

        def _coerce(raw, kind, rtype):
            """(value, response_type) for one reading, or raises ValueError
            for an unparseable numeric. Casts to the JSON type the gateway
            validates the concept's canonical response_type against."""
            if kind in ('number', 'integer', 'slider'):
                return float(raw), 'numeric'
            if kind == 'boolean':
                return (raw.strip().lower() in ('true', '1', 'yes', 'on', 'ja')), 'boolean'
            if kind in ('single_choice', 'multi_choice'):
                return raw, 'categorical'
            # text / unknown: try numeric first (gateway-safe), else text
            try:
                return float(raw), 'numeric'
            except ValueError:
                return raw, (rtype or 'text')

        def _to_iso(s, default_iso):
            if not s:
                return default_iso
            try:
                d = dt.fromisoformat(s)
                if d.tzinfo is None:
                    d = d.replace(tzinfo=tz.utc)
                return d.isoformat()
            except ValueError:
                return default_iso

        # Check if this is a guided form submission (has obs_count)
        obs_count = request.form.get('obs_count')
        if obs_count:
            observations = []
            now_iso = dt.now(tz.utc).isoformat()
            interim = bool(request.form.get('interim'))
            # A refused report must not cost the provider the typed note.
            for i, tx in enumerate(transactions):
                if tx['kind'] == 'clinical_note':
                    tx['value'] = request.form.get(f'value_{i}_0', '')
            for i in range(int(obs_count)):
                transaction_guid = request.form.get(f'transaction_guid_{i}', '')
                activity_guid = request.form.get(f'activity_guid_{i}', '')
                concept_guid = request.form.get(f'concept_guid_{i}', '')
                kind = request.form.get(f'kind_{i}', '') or 'text'
                rtype = request.form.get(f'response_type_{i}', '') or 'numeric'
                concept_name = request.form.get(f'concept_name_{i}', '')
                # Decided by the CarePlan, not by the form's hidden fields.
                note_tx = (transactions[i] if i < len(transactions)
                           and transactions[i]['kind'] == 'clinical_note'
                           and transactions[i]['concept_guid'] == concept_guid else None)
                if note_tx and not request.form.get(f'value_{i}_0', '').strip() \
                        and note_tx['requirement_type'] in ('required', 'obligatory') \
                        and not interim:
                    flash(f'"{note_tx["note_header"]}": the Clinical Note is empty', 'error')
                    return _page()
                # One concept may have several readings (repeatable rows):
                # value_{i}_{j}. Collect every j present rather than tracking
                # a per-concept count, so client-added rows are picked up.
                read_idxs = sorted({
                    int(k.rsplit('_', 1)[1]) for k in request.form
                    if k.startswith(f'value_{i}_') and k.rsplit('_', 1)[1].isdigit()
                })
                for j in read_idxs:
                    value_raw = request.form.get(f'value_{i}_{j}', '').strip()
                    if not value_raw:
                        continue  # skip empty readings
                    try:
                        value, eff_rtype = ((value_raw, 'text') if note_tx
                                            else _coerce(value_raw, kind, rtype))
                    except ValueError:
                        flash(f'"{concept_name or concept_guid}": '
                              f'"{value_raw}" is not a valid number', 'error')
                        return _page()
                    obs = {
                        'transaction_guid': transaction_guid or concept_guid,
                        'activity_guid': activity_guid,
                        'concept_guid': concept_guid,
                        'value': value,
                        'response_type': eff_rtype,
                        'recorded_at': _to_iso(
                            request.form.get(f'recorded_{i}_{j}', '').strip(), now_iso),
                    }
                    if note_tx:
                        obs.update(transaction_guid=note_tx['transaction_guid'],
                                   concept_guid=note_tx['concept_guid'],
                                   note_header=note_tx['note_header'])
                    obs_notes = request.form.get(f'note_{i}_{j}', '').strip()
                    if obs_notes:
                        obs['notes'] = obs_notes
                    observations.append(obs)

            if not observations:
                flash('Please fill in at least one observation value', 'error')
                return _page()

            provider_payload = {'observations': observations}
            notes = request.form.get('notes', '').strip() or None
            receipt_message = None
        else:
            # Manual JSON submission fallback
            payload_raw = request.form.get('provider_payload', '{}')
            notes = request.form.get('notes', '').strip() or None
            receipt_message = request.form.get('receipt_message', '').strip() or None
            try:
                provider_payload = json.loads(payload_raw)
            except json.JSONDecodeError:
                flash('Invalid JSON payload', 'error')
                return _page()

        # "Delrapport" (interim) checkbox: a plan may receive several reports.
        # Checked → interim (in-progress, keeps the task open); unchecked
        # (default) → final report that completes the task. #1112.
        final = not request.form.get('interim')

        try:
            _, receipt = ReportSubmissionService.submit(
                receipt_token=receipt_token,
                provider_guid=pguid,
                provider_payload=provider_payload,
                notes=notes,
                receipt_message=receipt_message,
                final=final,
            )
            if receipt.status == 'partial':
                flash(receipt.message, 'warning')
            else:
                flash('Delrapport mottagen — uppgiften är fortfarande öppen'
                      if not final else 'Rapport skickad och godkänd', 'success')
            not_saved = getattr(receipt, 'notes_not_saved', None)
            if not_saved:
                # Shown, not redirected: the text exists on this page only.
                return _unsaved_notes_page(
                    task, [row for row, _ in not_saved],
                    {row.guid: obs['value'] for row, obs in not_saved})
            return redirect(url_for('web.task_detail', receipt_token=receipt_token))
        except APIError as e:
            flash(e.message, 'error')
            if e.code == 'SCOPE_VIOLATION' and obs_count:
                # Nothing was saved, so a resend is the first attempt again.
                for i, tx in enumerate(transactions):
                    if tx['kind'] == 'clinical_note' and tx.get('value'):
                        tx['recorded_at'] = _to_iso(
                            request.form.get(f'recorded_{i}_0', '').strip(), now_iso)

    return _page()


def _unsaved_notes_page(task, refusals, texts):
    return render_template('clinical_note_unsaved.html', task=task, notes=[
        {'guid': r.guid, 'text': texts.get(r.guid, ''),
         'header': clinical_note.header_for(task.receipt_token, r),
         'recorded_at': r.payload_snapshot.get('recorded_at'),
         'refused_at': r.created_at} for r in refusals])


@web_bp.route('/tasks/<receipt_token>/unsaved-notes', methods=['GET', 'POST'])
@login_required
def unsaved_notes(receipt_token):
    """Clinical Notes the contract refused in a report that was otherwise
    saved: send them again, with their first time (T-0015)."""
    pguid = _get_provider_guid()
    task = ProviderTask.query.filter_by(
        receipt_token=receipt_token, provider_guid=pguid).first_or_404()
    refusals = clinical_note.unsaved_notes(receipt_token, pguid)
    texts = {}
    if request.method == 'POST':
        typed = [(r, request.form.get(f'text_{r.guid}', '')) for r in refusals]
        typed = [(r, text) for r, text in typed if text.strip()]
        if not typed:
            flash('The Clinical Note is empty', 'error')
        problems = []
        for refusal, text in typed:
            try:
                clinical_note.resend_refused(refusal, text)
                flash('Clinical Note saved', 'success')
            except APIError as e:
                texts[refusal.guid] = text
                if e.message not in problems:
                    problems.append(e.message)
        for message in problems:
            flash(message, 'error')
        if typed and not texts:
            return redirect(url_for('web.task_detail', receipt_token=receipt_token))
        refusals = clinical_note.unsaved_notes(receipt_token, pguid)
    if not refusals:
        return redirect(url_for('web.task_detail', receipt_token=receipt_token))
    return _unsaved_notes_page(task, refusals, texts)


@web_bp.route('/clinical-notes/new', methods=['GET', 'POST'])
@login_required
def new_clinical_note():
    """A spontaneous Clinical Note on a patient's ongoing CarePlan (T-0015)."""
    pguid = _get_provider_guid()
    plans = clinical_note.ongoing_care_plans(pguid)
    plan = clinical_note.find_note_plan(request.values.get('task'), pguid)
    form = {
        'note_header': request.form.get('note_header', clinical_note.DEFAULT_HEADER),
        'text': request.form.get('text', ''),
        'recorded_at': None,
    }
    status = 200
    if request.method == 'POST':
        recorded_at = clinical_note.recorded_at_or_now(request.form.get('recorded_at'))
        try:
            clinical_note.submit_spontaneous(
                plan, pguid, form['note_header'], form['text'], recorded_at)
            flash('Clinical Note sent', 'success')
            return redirect(url_for('web.task_detail',
                                    receipt_token=plan['receipt_token']))
        except APIError as e:
            flash(e.message, 'error')
            status = e.status_code
            if status >= 500 or e.code == 'SCOPE_VIOLATION':
                form['recorded_at'] = recorded_at   # a resend is the same note
            if status >= 500:
                status = 200   # a proxy may replace a 5xx page, and the typed note
    return render_template('clinical_note_form.html', plans=plans,
                           selected=plan, note_denied_at=(
                               clinical_note.last_denied_at(
                                   plan['inbound'].contract_guid, pguid)
                               if plan else None), **form), status


@web_bp.route('/receipts')
@login_required
def receipt_list():
    pguid = _get_provider_guid()
    receipts = SubmissionReceipt.query.filter_by(
        provider_guid=pguid
    ).order_by(SubmissionReceipt.submitted_at.desc()).all()
    return render_template('receipts.html', receipts=receipts)


@web_bp.route('/audit')
@login_required
def audit_log():
    pguid = _get_provider_guid()
    entries = TaskAuditLog.query.filter_by(
        provider_guid=pguid
    ).order_by(TaskAuditLog.created_at.desc()).limit(100).all()
    return render_template('audit.html', entries=entries)


@web_bp.route('/sync', methods=['POST'])
@login_required
def trigger_sync():
    from ..services.subscription import RequestSubscriptionService
    svc = RequestSubscriptionService(app=current_app._get_current_object())
    try:
        new, updated, skipped = svc.sync()
        flash(f'Sync complete: {new} new, {updated} updated, {skipped} unchanged', 'success')
    except Exception as e:
        flash(f'Sync failed: {e}', 'error')
    return redirect(url_for('web.dashboard'))


@web_bp.route('/gateway-receipts')
@login_required
def gateway_receipts():
    receipts = GatewayReceipt.query.order_by(GatewayReceipt.created_at.desc()).limit(200).all()
    return render_template('gateway_receipts.html', receipts=receipts)


@web_bp.route('/docs')
def docs_page():
    return render_template('docs.html')


@web_bp.route('/docs/download/<doc_name>')
def download_doc(doc_name):
    docs_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'docs')
    docs_dir = os.path.abspath(docs_dir)
    allowed = {
        'user-guide': 'provider_user_guide.md',
        'technical-guide': 'provider_technical_guide.md',
    }
    filename = allowed.get(doc_name)
    if not filename:
        flash('Document not found', 'error')
        return redirect(url_for('web.docs_page'))
    filepath = os.path.join(docs_dir, filename)
    if not os.path.isfile(filepath):
        flash('Document file not found on server', 'error')
        return redirect(url_for('web.docs_page'))
    return send_file(filepath, as_attachment=True, download_name=filename)
