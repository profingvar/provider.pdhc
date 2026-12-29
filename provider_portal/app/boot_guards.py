"""Boot-time configuration guards (DEBT-63).

The app must not start in production with a guessable session-signing key
or without a database URL. Both are allowed only when TESTING is set or
PROVIDER_ENV=development.
"""

PLACEHOLDER_SECRET_KEYS = frozenset({
    'change-me', 'changeme', 'change_me', 'dev', 'development', 'secret',
    'secret-key', 'secret_key', 'test', 'default', 'please-change-me',
})
MIN_SECRET_KEY_LENGTH = 16


class InsecureConfigError(RuntimeError):
    """Raised when the app is asked to boot with an unsafe configuration."""


def _is_relaxed(config):
    if config.get('TESTING'):
        return True
    env = str(config.get('PROVIDER_ENV') or '').strip().lower()
    return env == 'development'


def secret_key_problem(value):
    """Return a short reason the SECRET_KEY is unsafe, or None if it is fine.

    Never includes the value itself in the reason.
    """
    if not isinstance(value, str) or not value.strip():
        return 'SECRET_KEY is empty'
    stripped = value.strip()
    if stripped.lower() in PLACEHOLDER_SECRET_KEYS:
        return 'SECRET_KEY is a placeholder value'
    if len(stripped) < MIN_SECRET_KEY_LENGTH:
        return 'SECRET_KEY is shorter than %d characters' % MIN_SECRET_KEY_LENGTH
    return None


def validate_boot_config(config):
    """Raise InsecureConfigError unless the config is safe to boot with."""
    if _is_relaxed(config):
        return
    problems = []
    reason = secret_key_problem(config.get('SECRET_KEY'))
    if reason:
        problems.append(reason)
    db_url = config.get('SQLALCHEMY_DATABASE_URI')
    if not isinstance(db_url, str) or not db_url.strip():
        problems.append('DATABASE_URL is empty')
    if problems:
        raise InsecureConfigError(
            'Refusing to start: ' + '; '.join(problems) +
            '. Set them in .env (or PROVIDER_ENV=development for local work).'
        )
