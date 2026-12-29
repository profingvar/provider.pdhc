"""Tests for TaskReportSubmissionService (3.c)"""
from unittest.mock import patch
from app.errors import APIError
from app.models import ProviderTask, SubmissionReceipt
from app.extensions import db


def test_submit_report(client, provider, api_key, auth_headers, app):
    task = ProviderTask(receipt_token='rpt-001', provider_guid=provider.guid, status='acknowledged')
    db.session.add(task)
    db.session.commit()

    resp = client.post(
        '/api/v1/provider-tasks/rpt-001/report',
        headers=auth_headers,
        json={
            'provider_payload': {'notes': 'All clear'},
            'notes': 'Provider notes',
            'receipt_message': 'Done',
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['task']['status'] == 'completed'
    assert data['receipt']['status'] == 'submitted'


def test_submit_report_idempotent(client, provider, api_key, auth_headers, app):
    task = ProviderTask(receipt_token='rpt-002', provider_guid=provider.guid, status='acknowledged')
    db.session.add(task)
    db.session.commit()

    payload = {'provider_payload': {'result': 'normal'}}
    client.post('/api/v1/provider-tasks/rpt-002/report', headers=auth_headers, json=payload)
    resp = client.post('/api/v1/provider-tasks/rpt-002/report', headers=auth_headers, json=payload)
    assert resp.status_code == 200


def test_submit_report_missing_payload(client, provider, api_key, auth_headers, app):
    task = ProviderTask(receipt_token='rpt-003', provider_guid=provider.guid, status='acknowledged')
    db.session.add(task)
    db.session.commit()

    resp = client.post('/api/v1/provider-tasks/rpt-003/report', headers=auth_headers, json={})
    assert resp.status_code == 400


def test_submit_report_not_found(client, provider, api_key, auth_headers):
    resp = client.post(
        '/api/v1/provider-tasks/nonexistent/report',
        headers=auth_headers,
        json={'provider_payload': {}},
    )
    assert resp.status_code == 404


# ── #1112: upstream-first, no silent completion ──────────────────────────

def test_upstream_rejection_does_not_complete_task(
        client, provider, api_key, auth_headers, app):
    """A report the care system rejects must surface the error AND leave the
    task un-completed with no success receipt. Fails against the old code,
    which marked the task completed before pushing and swallowed the 403."""
    task = ProviderTask(receipt_token='rpt-rej', provider_guid=provider.guid,
                        status='acknowledged')
    db.session.add(task)
    db.session.commit()

    with patch('app.services.status_callback.StatusCallbackService.push_status',
               side_effect=APIError(
                   'Upstream denied report: SCOPE_VIOLATION: '
                   'Missing obligatory concepts for completed status',
                   code='SCOPE_VIOLATION', status_code=502)):
        resp = client.post(
            '/api/v1/provider-tasks/rpt-rej/report',
            headers=auth_headers,
            json={'provider_payload': {'observations': [{'value': 80}]}},
        )

    assert resp.status_code == 502
    assert 'obligatory' in (resp.get_json() or {}).get('message', '').lower()
    t = ProviderTask.query.filter_by(receipt_token='rpt-rej').first()
    assert t.status != 'completed'
    assert t.completed_at is None
    assert SubmissionReceipt.query.filter_by(receipt_token='rpt-rej').count() == 0


def test_interim_report_keeps_task_open_and_pushes_in_progress(
        client, provider, api_key, auth_headers, app):
    task = ProviderTask(receipt_token='rpt-int', provider_guid=provider.guid,
                        status='acknowledged')
    db.session.add(task)
    db.session.commit()

    with patch('app.services.status_callback.StatusCallbackService.push_status') as push:
        resp = client.post(
            '/api/v1/provider-tasks/rpt-int/report',
            headers=auth_headers,
            json={'provider_payload': {'observations': [{'value': 80}]},
                  'final': False},
        )

    assert resp.status_code == 200
    assert push.call_args.args[2] == 'in-progress'
    t = ProviderTask.query.filter_by(receipt_token='rpt-int').first()
    assert t.status == 'in_progress'
    assert t.completed_at is None


def test_final_report_completes_and_pushes_completed(
        client, provider, api_key, auth_headers, app):
    task = ProviderTask(receipt_token='rpt-fin', provider_guid=provider.guid,
                        status='acknowledged')
    db.session.add(task)
    db.session.commit()

    with patch('app.services.status_callback.StatusCallbackService.push_status') as push:
        resp = client.post(
            '/api/v1/provider-tasks/rpt-fin/report',
            headers=auth_headers,
            json={'provider_payload': {'observations': [{'value': 80}]},
                  'final': True},
        )

    assert resp.status_code == 200
    assert push.call_args.args[2] == 'completed'
    t = ProviderTask.query.filter_by(receipt_token='rpt-fin').first()
    assert t.status == 'completed'
    assert t.completed_at is not None
