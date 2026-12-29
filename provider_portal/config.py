import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # DEBT-63: no insecure default. create_app() refuses to boot with an
    # empty/placeholder SECRET_KEY or an empty DATABASE_URL unless TESTING or
    # PROVIDER_ENV=development (see app/boot_guards.py).
    SECRET_KEY = os.environ.get('SECRET_KEY', '')
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL')
    PROVIDER_ENV = os.environ.get('PROVIDER_ENV', 'production').strip().lower()

    # Session cookie hardening (DEBT-63). SESSION_COOKIE_SECURE is left to
    # the deployment (true behind the HTTPS reverse proxy) so local HTTP
    # development keeps working; set SESSION_COOKIE_SECURE=true in .env.
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() in ('true', '1', 'yes')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    BOOTSTRAP_API_KEY = os.environ.get('BOOTSTRAP_API_KEY')
    BOOTSTRAP_PROVIDER_NAME = os.environ.get('BOOTSTRAP_PROVIDER_NAME', 'System Administrator')

    # Instance identity
    PROVIDER_GUID = os.environ.get('PROVIDER_GUID')
    PROVIDER_NAME = os.environ.get('PROVIDER_NAME')

    # Upstream request service
    REQUEST_SERVICE_URL = os.environ.get('REQUEST_SERVICE_URL', 'https://request.pdhc.se/api/v1')
    SSO_API_KEY = os.environ.get('SSO_API_KEY')  # legacy — kept for backward compat
    PROVIDER_TOKEN = os.environ.get('PROVIDER_TOKEN')  # PAT issued by request.pdhc

    # Push reception
    PUSH_SECRET = os.environ.get('PUSH_SECRET')  # shared secret for validating inbound pushes

    # Gateway — report submissions go here for full context enrichment
    GATEWAY_SERVICE_URL = os.environ.get('GATEWAY_SERVICE_URL', 'https://gateway.pdhc.se/api/v1')
    GATEWAY_SERVICE_KEY = os.environ.get('GATEWAY_SERVICE_KEY')  # internal key for gateway.pdhc receipts

    # plan.pdhc — authority on per-concept response type / unit / limits.
    # Used to render the guided report form's widgets (number/slider/
    # boolean/choice) with the care plan's units and limits.
    PLAN_BASE_URL = os.environ.get('PLAN_BASE_URL', 'https://plan.pdhc.se')
    # #1011: plan's reads are no longer public. plan admits this instance as
    # a read_only service key: X-Source-Service + X-Service-Key, the pair
    # request/dashboard/cdr send since #931. The key must be byte-identical
    # to PROVIDER1_PDHC_SERVICE_KEY in plan's .env. Unset: the client still
    # calls (fail-soft) and logs one WARNING naming the variable.
    PLAN_SOURCE_SERVICE = os.environ.get('PLAN_SOURCE_SERVICE', 'provider1.pdhc')
    PLAN_SERVICE_KEY = os.environ.get('PLAN_SERVICE_KEY', '')

    # Sync settings
    SYNC_INTERVAL_SECONDS = int(os.environ.get('SYNC_INTERVAL_SECONDS', '60'))
    SYNC_ENABLED = os.environ.get('SYNC_ENABLED', 'false').lower() in ('true', '1', 'yes')


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = 'test-secret-key-not-for-production'
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    BOOTSTRAP_API_KEY = 'test-bootstrap-key'
    PROVIDER_GUID = 'test-instance-guid'
    PROVIDER_NAME = 'Test Provider Instance'
    REQUEST_SERVICE_URL = 'http://mock-request-service/api/v1'
    SSO_API_KEY = 'test-sso-key'
    PROVIDER_TOKEN = 'test-provider-token'
    PUSH_SECRET = 'test-push-secret'
    GATEWAY_SERVICE_KEY = 'test-gateway-key'
    SYNC_ENABLED = False
