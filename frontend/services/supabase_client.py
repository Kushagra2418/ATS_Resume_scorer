import os
import logging
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse
import httpx
import streamlit as st
from supabase import Client, create_client

logger = logging.getLogger('ats_resume_scorer')


try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / '.env')
except ImportError:
    pass


def _secret(key: str, section: str = 'supabase') -> str:
    """Read from env first, then fall back to st.secrets[section][key]."""
    val = os.getenv(key, '')
    if val:
        return val
    try:
        return st.secrets[section][key]
    except (KeyError, FileNotFoundError, AttributeError):
        return ''


def _project_url() -> str:
    url = _secret('SUPABASE_URL') or os.getenv('SUPERBASE_URL', '')
    if url.startswith(('https://', 'http://')):
        return url.rstrip('/')

    # Older local .env files may contain the pooler DSN under the misspelled
    # SUPERBASE_URL key instead of the Supabase API URL.
    parsed = urlparse(url)
    username = parsed.username or ''
    project_ref = username.removeprefix('postgres.')
    if (
        parsed.scheme in ('postgres', 'postgresql')
        and parsed.hostname
        and parsed.hostname.endswith('.pooler.supabase.com')
        and username.startswith('postgres.')
        and project_ref.isalnum()
    ):
        return f'https://{project_ref}.supabase.co'
    return url


SUPABASE_URL = _project_url()
SUPABASE_ANON_KEY = (
    _secret('SUPABASE_ANON_KEY') or os.getenv('SUPERBASE_ANON_KEY', '')
)

OAUTH_REDIRECT_URL = (
    os.getenv('AUTH_REDIRECT_URL')
    or os.getenv('AUTH_REDIRECT_URI')
    or _secret('redirect_uri', 'google_oauth')
    or 'http://localhost:8501'
)


def _missing_config() -> str | None:
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        return 'Supabase is not configured — set SUPABASE_URL and SUPABASE_ANON_KEY in .env or .streamlit/secrets.toml'
    if not SUPABASE_URL.startswith(('https://', 'http://')):
        return (
            'SUPABASE_URL must be the Supabase Project URL '
            '(https://<project-ref>.supabase.co), not a PostgreSQL connection string.'
        )
    return None


@st.cache_resource
def get_client() -> Client | None:
    """Cached singleton — preserves PKCE state across Streamlit reruns."""
    if _missing_config():
        return None
    return create_client(SUPABASE_URL, SUPABASE_ANON_KEY)


def _session_dict(session, user) -> Dict[str, Any]:
    return {
        'access_token':  session.access_token,
        'refresh_token': session.refresh_token,
        'user_id':       user.id,
        'email':         user.email,
    }


def _normalize_email(email: str) -> str:
    return (email or '').strip().lower()


def _validate_credentials(email: str, password: str, *, is_signup: bool = False) -> str | None:
    if not email:
        return 'Please enter your email address.'
    if '@' not in email or '.' not in email.split('@')[-1]:
        return 'Please enter a valid email address.'
    if not password:
        return 'Please enter your password.'
    if is_signup and len(password) < 6:
        return 'Password too short (minimum 6 characters).'
    return None


@st.cache_data(ttl=300, show_spinner=False)
def _fetch_auth_settings(supabase_url: str, anon_key: str) -> Dict[str, Any] | None:
    """Fetch public Supabase Auth settings (cached for 5 minutes)."""
    try:
        resp = httpx.get(
            f'{supabase_url.rstrip("/")}/auth/v1/settings',
            headers={'apikey': anon_key},
            timeout=5,
        )
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict):
                return data
    except Exception as exc:
        logger.warning(f'Failed to fetch Supabase auth settings: {exc}')
    return None


def is_google_oauth_enabled() -> bool:
    """Return True only when Google OAuth is enabled in Supabase Auth settings."""
    if _missing_config():
        return False
    settings = _fetch_auth_settings(SUPABASE_URL, SUPABASE_ANON_KEY)
    if not settings:
        return False
    external = settings.get('external') or {}
    return bool(external.get('google', False))


def sign_in_with_password(email: str, password: str) -> Dict[str, Any]:
    err = _missing_config()
    if err:
        return {'error': err}
    normalized_email = _normalize_email(email)
    validation_err = _validate_credentials(normalized_email, password)
    if validation_err:
        return {'error': validation_err}
    try:
        resp = get_client().auth.sign_in_with_password(
            {'email': normalized_email, 'password': password}
        )
        if not resp.session or not resp.user:
            return {'error': 'Wrong email or password.'}
        return _session_dict(resp.session, resp.user)
    except Exception as exc:
        logger.warning(f'sign_in_with_password failed: {exc}')
        return {'error': _humanize(exc)}


def sign_up_with_password(email: str, password: str) -> Dict[str, Any]:
    err = _missing_config()
    if err:
        return {'error': err}
    normalized_email = _normalize_email(email)
    validation_err = _validate_credentials(normalized_email, password, is_signup=True)
    if validation_err:
        return {'error': validation_err}

    # Prefer the backend admin endpoint so accounts are created as confirmed
    # immediately without sending a Gmail verification link.
    from frontend.services import api_client

    backend_url = api_client._backend_url().rstrip('/')
    try:
        resp = httpx.post(
            f'{backend_url}/api/v1/auth/signup',
            json={'email': normalized_email, 'password': password},
            timeout=15,
        )
    except Exception as exc:
        logger.warning(f'Backend signup failed: {exc}')
        return {
            'error': 'Could not reach the backend server to create your account. Make sure the backend is running.'
        }

    if resp.status_code in (200, 201):
        session = sign_in_with_password(normalized_email, password)
        if 'error' in session:
            return {
                'error': f'Account was saved, but automatic sign-in failed: {session["error"]}'
            }
        return session

    if resp.status_code != 503:
        try:
            detail = resp.json().get('detail') or resp.text
        except Exception:
            detail = resp.text
        return {'error': str(detail)}

    # Fallback when backend has no SUPABASE_KEY configured (requires Supabase
    # email confirmation to be disabled in the dashboard for instant login).
    try:
        auth_resp = get_client().auth.sign_up(
            {'email': normalized_email, 'password': password}
        )
        if auth_resp.session and auth_resp.user:
            return _session_dict(auth_resp.session, auth_resp.user)
        if auth_resp.user:
            identities = getattr(auth_resp.user, 'identities', None)
            if identities is not None and len(identities) == 0:
                return {
                    'error': (
                        'An account with this email already exists — try signing in '
                        'or use Forgot password.'
                    )
                }
            return {'pending_confirmation': True, 'email': normalized_email}
        return {'error': 'Sign-up failed. Please try again.'}
    except Exception as exc:
        logger.warning(f'sign_up failed: {exc}')
        return {'error': _humanize(exc)}


def resend_confirmation_email(email: str) -> Dict[str, Any]:
    err = _missing_config()
    if err:
        return {'error': err}
    normalized_email = _normalize_email(email)
    if not normalized_email or '@' not in normalized_email:
        return {'error': 'Please enter a valid email address.'}
    try:
        get_client().auth.resend(
            {
                'type': 'signup',
                'email': normalized_email,
                'options': {'email_redirect_to': OAUTH_REDIRECT_URL},
            }
        )
        return {'sent': True, 'email': normalized_email}
    except Exception as exc:
        logger.warning(f'resend_confirmation_email failed: {exc}')
        return {'error': _humanize(exc)}


def reset_password_for_email(email: str) -> Dict[str, Any]:
    err = _missing_config()
    if err:
        return {'error': err}
    normalized_email = _normalize_email(email)
    if not normalized_email or '@' not in normalized_email:
        return {'error': 'Please enter a valid email address.'}
    try:
        get_client().auth.reset_password_for_email(
            normalized_email,
            {'redirect_to': OAUTH_REDIRECT_URL},
        )
        return {'sent': True, 'email': normalized_email}
    except Exception as exc:
        logger.warning(f'reset_password_for_email failed: {exc}')
        return {'error': _humanize(exc)}


def update_password(access_token: str, new_password: str) -> Dict[str, Any]:
    err = _missing_config()
    if err:
        return {'error': err}
    if not access_token:
        return {'error': 'You must be signed in to update your password.'}
    if not new_password or len(new_password) < 6:
        return {'error': 'Password too short (minimum 6 characters).'}
    try:
        resp = httpx.put(
            f'{SUPABASE_URL.rstrip("/")}/auth/v1/user',
            headers={
                'apikey': SUPABASE_ANON_KEY,
                'Authorization': f'Bearer {access_token}',
                'Content-Type': 'application/json',
            },
            json={'password': new_password},
            timeout=10,
        )
        if resp.status_code >= 400:
            try:
                body = resp.json()
                detail = body.get('msg') or body.get('error_description') or body.get('message') or resp.text
            except Exception:
                detail = resp.text
            raise RuntimeError(detail)
        return {'updated': True}
    except Exception as exc:
        logger.warning(f'update_password failed: {exc}')
        return {'error': _humanize(exc)}


def google_oauth_url() -> Dict[str, Any]:
    err = _missing_config()
    if err:
        return {'error': err}
    if not is_google_oauth_enabled():
        return {'error': 'Google provider is not enabled in Supabase Auth settings.'}
    try:
        resp = get_client().auth.sign_in_with_oauth({
            'provider': 'google',
            'options': {'redirect_to': OAUTH_REDIRECT_URL},
        })
        return {'url': resp.url}
    except Exception as exc:
        logger.warning(f'oauth url generation failed: {exc}')
        return {'error': _humanize(exc)}


def exchange_code_for_session(auth_code: str) -> Dict[str, Any]:
    """Called once after the OAuth or recovery link redirects back with `?code=...`."""
    err = _missing_config()
    if err:
        return {'error': err}
    client = get_client()
    try:
        storage_key = f'{client.auth._storage_key}-code-verifier'
        code_verifier = client.auth._storage.get_item(storage_key) or ''
        resp = client.auth.exchange_code_for_session({
            'auth_code': auth_code,
            'code_verifier': code_verifier,
            'redirect_to': OAUTH_REDIRECT_URL,
        })
        if not resp.session or not resp.user:
            return {'error': 'Auth link exchange returned no session.'}
        data = _session_dict(resp.session, resp.user)
        redirect_type = getattr(resp, 'redirect_type', None)
        if redirect_type:
            data['redirect_type'] = redirect_type
        return data
    except Exception as exc:
        logger.warning(f'exchange_code_for_session failed: {exc}')
        return {'error': _humanize(exc)}


def sign_out() -> None:
    if _missing_config():
        return
    try:
        get_client().auth.sign_out()
    except Exception as exc:
        logger.warning(f'sign_out failed: {exc}')


def _humanize(exc: Exception) -> str:
    msg = str(exc)
    low = msg.lower()
    if 'invalid_grant' in low or 'invalid login' in low:
        return (
            'Wrong email or password. Use "Forgot password?" below if you need to reset it.'
        )
    if 'email not confirmed' in low:
        return (
            'Email not confirmed yet — check your inbox (or spam folder) or resend the confirmation email below.'
        )
    if 'user already registered' in low or 'already been registered' in low:
        return 'An account with this email already exists — try signing in.'
    if 'password should be at least' in low:
        return 'Password too short (minimum 6 characters).'
    if 'invalid email' in low or 'unable to validate email' in low:
        return 'Please enter a valid email address.'
    if 'signups not allowed' in low or 'signup is disabled' in low:
        return 'New sign-ups are currently disabled in Supabase Auth settings.'
    if 'unsupported provider' in low or 'provider is not enabled' in low:
        return 'Google sign-in is not enabled in Supabase Auth settings.'
    if (
        'name or service not known' in low
        or 'temporary failure in name resolution' in low
        or 'getaddrinfo failed' in low
        or 'connecterror' in low
        or 'connection refused' in low
        or 'timed out' in low
        or 'network is unreachable' in low
    ):
        return (
            'Could not reach Supabase Auth. Check your internet/Docker DNS connection and try again.'
        )
    if 'rate limit' in low or 'too many requests' in low or 'over_email_send_rate_limit' in low:
        return (
            'Supabase email rate limit reached — wait and try later, or reset your '
            'password directly in Supabase Dashboard → Authentication → Users.'
        )
    return msg
