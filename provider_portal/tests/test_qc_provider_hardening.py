# ruff: noqa: S101, S105, S106 - pytest asserts; every credential here is fake
"""QC Batch #4 (DEBT-61..63): provider hardening.

Covers the boot guards, constant-time X-Push-Secret comparison, CSRF on the
provider's own session-authenticated forms, ProxyFix / session cookie
settings, the pdhc_keyauth pin, the .dockerignore files and the compose
files' `:?` and 127.0.0.1 binds.
"""
import re
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from werkzeug.middleware.proxy_fix import ProxyFix

from app import create_app
from app.boot_guards import (
    InsecureConfigError, secret_key_problem, validate_boot_config,
)
from app.extensions import db
from app.models import ProviderTask
from config import TestConfig

PORTAL = Path(__file__).resolve().parents[1]
REPO = PORTAL.parent
GOOD_KEY = 'x' * 40


# ── Boot guards ──────────────────────────────────────────────────────────

@pytest.mark.parametrize('value', [None, '', '   ', 'change-me', 'CHANGE-ME',
                                   'dev', 'secret', 's' * 15])
def test_secret_key_problem_rejects_unsafe_values(value):
    assert secret_key_problem(value) is not None


def test_secret_key_problem_accepts_long_random_key():
    assert secret_key_problem(GOOD_KEY) is None


def test_secret_key_problem_never_echoes_the_value():
    reason = secret_key_problem('tooshort1')
    assert 'tooshort1' not in reason


@pytest.mark.parametrize('secret,db_url', [
    ('', 'postgresql+psycopg2://u@h/d'),
    ('change-me', 'postgresql+psycopg2://u@h/d'),
    ('dev', 'postgresql+psycopg2://u@h/d'),
    ('abc', 'postgresql+psycopg2://u@h/d'),
    (GOOD_KEY, None),
    (GOOD_KEY, ''),
])
def test_boot_guard_refuses_in_production(secret, db_url):
    with pytest.raises(InsecureConfigError):
        validate_boot_config({'SECRET_KEY': secret,
                              'SQLALCHEMY_DATABASE_URI': db_url,
                              'PROVIDER_ENV': 'production'})


def test_boot_guard_defaults_to_production_when_env_unset():
    with pytest.raises(InsecureConfigError):
        validate_boot_config({'SECRET_KEY': 'change-me',
                              'SQLALCHEMY_DATABASE_URI': 'sqlite://'})


def test_boot_guard_relaxed_for_testing_and_development():
    validate_boot_config({'SECRET_KEY': '', 'SQLALCHEMY_DATABASE_URI': None,
                          'TESTING': True})
    validate_boot_config({'SECRET_KEY': 'dev', 'SQLALCHEMY_DATABASE_URI': None,
                          'PROVIDER_ENV': 'development'})


def test_boot_guard_accepts_safe_production_config():
    validate_boot_config({'SECRET_KEY': GOOD_KEY,
                          'SQLALCHEMY_DATABASE_URI': 'postgresql+psycopg2://u@h/d',
                          'PROVIDER_ENV': 'production'})


def test_create_app_refuses_placeholder_secret_in_production():
    class ProdPlaceholder(TestConfig):
        TESTING = False
        PROVIDER_ENV = 'production'
        SECRET_KEY = 'change-me'

    with pytest.raises(InsecureConfigError):
        create_app(ProdPlaceholder)


def test_create_app_boots_with_safe_production_config():
    class ProdSafe(TestConfig):
        TESTING = False
        PROVIDER_ENV = 'production'
        SECRET_KEY = GOOD_KEY

    app = create_app(ProdSafe)
    assert app.config['SECRET_KEY'] == GOOD_KEY


def test_config_has_no_insecure_secret_default():
    src = (PORTAL / 'config.py').read_text()
    assert "'change-me'" not in src


# ── ProxyFix and session cookie ──────────────────────────────────────────

def test_proxyfix_trusts_exactly_one_hop(app):
    assert isinstance(app.wsgi_app, ProxyFix)
    assert (app.wsgi_app.x_for, app.wsgi_app.x_proto, app.wsgi_app.x_host) == (1, 1, 1)


def test_session_cookie_flags(app):
    assert app.config['SESSION_COOKIE_HTTPONLY'] is True
    assert app.config['SESSION_COOKIE_SAMESITE'] == 'Lax'


# ── X-Push-Secret: constant-time, fail closed ────────────────────────────

def _push(client, secret=None):
    headers = {'Content-Type': 'application/json'}
    if secret is not None:
        headers['X-Push-Secret'] = secret
    return client.post('/api/v1/inbound/push', headers=headers,
                       json={'resourceType': 'Bundle', 'entry': []})


def test_push_secret_uses_hmac_compare_digest(client):
    import app.api.inbound as inbound
    with patch.object(inbound.hmac, 'compare_digest',
                      wraps=inbound.hmac.compare_digest) as spy:
        resp = _push(client, 'wrong-secret')
    assert resp.status_code == 401
    assert spy.called
    a, b = spy.call_args.args
    assert isinstance(a, bytes) and isinstance(b, bytes)


def test_push_secret_wrong_or_missing_is_401(client):
    assert _push(client, 'test-push-secreT').status_code == 401
    assert _push(client, '').status_code == 401
    assert _push(client, None).status_code == 401


def test_push_secret_correct_passes_auth(client):
    resp = _push(client, 'test-push-secret')
    assert resp.status_code != 401


@pytest.mark.parametrize('configured', ['', '   ', None])
def test_push_secret_unconfigured_fails_closed(app, client, configured):
    app.config['PUSH_SECRET'] = configured
    resp = _push(client, configured or 'anything')
    assert resp.status_code == 503


def test_push_secret_helper_fails_closed():
    from app.api.inbound import _push_secret_matches
    assert _push_secret_matches('', '') is False
    assert _push_secret_matches(None, 'x') is False
    assert _push_secret_matches('x', None) is False
    assert _push_secret_matches('s3cret-ä', 's3cret-ä') is True


# ── CSRF on the provider's own forms ─────────────────────────────────────

@pytest.fixture
def logged_in(app, client, provider):
    """A session-authenticated keyauth user, with this instance bound to
    `provider` so the task routes resolve."""
    app.config['PROVIDER_GUID'] = provider.guid
    User = app.extensions['keyauth']['User']
    user = User(guid=str(uuid.uuid4()), username='qc-admin', role='admin',
                is_active=True)
    db.session.add(user)
    db.session.commit()
    with client.session_transaction() as sess:
        sess['keyauth_user'] = {'guid': user.guid, 'username': user.username,
                                'role': user.role}
        sess['_keyauth_csrf'] = 'qc-csrf-token-0123456789'
    return 'qc-csrf-token-0123456789'


@pytest.fixture
def task(provider):
    t = ProviderTask(receipt_token='qc-csrf-task', provider_guid=provider.guid,
                     status='dispatched')
    db.session.add(t)
    db.session.commit()
    return t


def test_sync_post_without_csrf_is_rejected(client, logged_in):
    with patch('app.services.subscription.RequestSubscriptionService.sync') as sync:
        resp = client.post('/sync')
    assert resp.status_code == 400
    sync.assert_not_called()


def test_sync_post_with_wrong_csrf_is_rejected(client, logged_in):
    with patch('app.services.subscription.RequestSubscriptionService.sync') as sync:
        resp = client.post('/sync', data={'keyauth_csrf_token': 'nope'})
    assert resp.status_code == 400
    sync.assert_not_called()


def test_sync_post_with_csrf_runs(client, logged_in):
    with patch('app.services.subscription.RequestSubscriptionService.sync',
               return_value=(0, 0, 0)) as sync:
        resp = client.post('/sync', data={'keyauth_csrf_token': logged_in})
    assert resp.status_code == 302
    sync.assert_called_once()


def test_sync_post_with_csrf_header_runs(client, logged_in):
    with patch('app.services.subscription.RequestSubscriptionService.sync',
               return_value=(0, 0, 0)):
        resp = client.post('/sync', headers={'X-CSRF-Token': logged_in})
    assert resp.status_code == 302


def test_accept_post_without_csrf_is_rejected(client, logged_in, task):
    resp = client.post(f'/tasks/{task.receipt_token}/accept', data={'notes': 'x'})
    assert resp.status_code == 400
    assert db.session.get(ProviderTask, task.id).status == 'dispatched'


def test_accept_post_with_csrf_passes_csrf(client, logged_in, task):
    with patch('app.web.views.AcknowledgementService.acknowledge') as ack:
        resp = client.post(f'/tasks/{task.receipt_token}/accept',
                           data={'notes': 'x', 'keyauth_csrf_token': logged_in})
    assert resp.status_code == 302
    ack.assert_called_once()


def test_report_post_without_csrf_is_rejected(client, logged_in, task):
    resp = client.post(f'/tasks/{task.receipt_token}/report',
                       data={'provider_payload': '{"notes": ""}'})
    assert resp.status_code == 400


def test_report_post_with_csrf_passes_csrf(client, logged_in, task):
    resp = client.post(f'/tasks/{task.receipt_token}/report',
                       data={'provider_payload': '{"notes": ""}',
                             'keyauth_csrf_token': logged_in})
    assert b'CSRF token' not in resp.data
    assert resp.status_code in (200, 302)


def test_dashboard_renders_session_csrf_token(client, logged_in):
    resp = client.get('/')
    assert resp.status_code == 200
    assert f'name="keyauth_csrf_token" value="{logged_in}"'.encode() in resp.data


def test_api_routes_are_not_csrf_protected(client, provider, api_key, auth_headers, task):
    """The JSON API is API-key authenticated; CSRF must not break it."""
    resp = client.post(f'/api/v1/provider-tasks/{task.receipt_token}/accept',
                       headers=auth_headers, json={})
    assert resp.status_code != 400


def test_templates_render_csrf_field_and_confirm():
    dash = (PORTAL / 'templates' / 'dashboard.html').read_text()
    detail = (PORTAL / 'templates' / 'task_detail.html').read_text()
    report = (PORTAL / 'templates' / 'report_form.html').read_text()
    for tpl in (dash, detail):
        assert 'keyauth_csrf_token()' in tpl
        assert 'confirm(' in tpl
    assert report.count('keyauth_csrf_token()') == report.count('<form method="post"')


def test_css_base_font_and_focus_ring():
    css = (PORTAL / 'static' / 'css' / 'pdhc.css').read_text()
    assert 'font-size: 15px' in css
    assert ':focus-visible' in css


# ── Packaging: keyauth pin, .dockerignore, .gitignore ────────────────────

def test_pdhc_keyauth_pinned_to_723b396():
    """bd5fb75: the repo is private, so the image uses a vendored copy that the
    Dockerfile checks; dev/test hosts install the pinned commit."""
    req = (PORTAL / 'requirements-keyauth.txt').read_text()
    assert re.search(r'^pdhc-keyauth @ git\+https://github\.com/profingvar/'
                     r'pdhc_keyauth\.git@723b396[0-9a-f]{33}$', req, re.M)
    assert 'test -f pdhc_keyauth/security.py' in (PORTAL / 'Dockerfile').read_text()


@pytest.mark.parametrize('path', [REPO / '.dockerignore', PORTAL / '.dockerignore'])
def test_dockerignore_excludes_secrets_and_backups(path):
    lines = {l.strip() for l in path.read_text().splitlines()}
    for pattern in ('.env', '.env.*', '*.bak*', '*.pre*'):
        assert pattern in lines or f'**/{pattern}' in lines, (path, pattern)


def test_portal_dockerignore_excludes_tests_and_keeps_vendored_keyauth():
    lines = {l.strip() for l in (PORTAL / '.dockerignore').read_text().splitlines()}
    assert 'tests/' in lines
    assert 'pdhc_keyauth' not in lines   # the image needs the vendored copy
    assert '=2.32.0' in lines


def test_gitignore_excludes_secrets_and_backups():
    lines = {l.strip() for l in (REPO / '.gitignore').read_text().splitlines()}
    for pattern in ('.env', '.env.*', '.env.bak*', '*.bak*', '*.pre*', '=2.32.0',
                    '!.env.example'):
        assert pattern in lines, pattern


def test_env_example_documents_new_variables():
    env = (PORTAL / '.env.example').read_text()
    for var in ('PROVIDER_TOKEN', 'GATEWAY_SERVICE_URL', 'GATEWAY_SERVICE_KEY',
                'KEYAUTH_INTERNAL_SERVICE_KEY', 'PROVIDER_ENV'):
        assert re.search(rf'^{var}=', env, re.M), var


# ── Compose: :? password, 127.0.0.1 binds, both instances ────────────────

def _port_lines(text):
    return re.findall(r'^\s*-\s*"([^"]*:\d+)"\s*$', text, re.M)


@pytest.mark.parametrize('name', ['docker-compose.yml', 'docker-compose.skolhalsovard.yml'])
def test_compose_requires_password_and_binds_localhost(name):
    text = (PORTAL / name).read_text()
    assert '${POSTGRES_PASSWORD:?' in text
    assert 'POSTGRES_PASSWORD:-' not in text
    ports = _port_lines(text)
    assert ports, name
    for p in ports:
        assert p.startswith('127.0.0.1:'), (name, p)


def test_compose_defaults_are_provider1():
    text = (PORTAL / 'docker-compose.yml').read_text()
    assert 'name: ${PROVIDER_INSTANCE:-provider1}' in text
    assert '127.0.0.1:${PROVIDER_DB_PORT:-9071}:5432' in text
    assert '127.0.0.1:${PROVIDER_APP_PORT:-9070}:9070' in text
    # Keeps the pre-existing volume name so no data moves on redeploy.
    assert 'name: ${PROVIDER_INSTANCE:-provider1}_${PROVIDER_INSTANCE:-provider1}_pgdata' in text


def test_compose_skolhalsovard_override_matches_live_instance():
    text = (PORTAL / 'docker-compose.skolhalsovard.yml').read_text()
    assert re.search(r'^name: skolhalsovard$', text, re.M)
    assert '127.0.0.1:9190:9070' in text
    assert '127.0.0.1:9191:5432' in text
    assert text.count('ports: !override') == 2
    assert 'name: skolhalsovard_skolhalsovard_pgdata' in text
    assert 'subnet: 10.181.0.0/24' in text


def test_sync_state_migration_present():
    mig = PORTAL / 'migrations' / 'versions' / 'b1c2d3e4f5a6_add_sync_state.py'
    text = mig.read_text()
    assert "revision = 'b1c2d3e4f5a6'" in text
    assert "down_revision = 'a3f9e2b71c04'" in text
    assert "'sync_state'" in text
