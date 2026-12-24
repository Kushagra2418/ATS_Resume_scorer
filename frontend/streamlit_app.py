import streamlit as st
import sys
from pathlib import Path

# Put the repo root on sys.path so `from frontend.views import ...` resolves
# regardless of the directory streamlit was launched from.
sys.path.insert(0, str(Path(__file__).parent.parent))

# Configure page
st.set_page_config(
    page_title="ATS Resume Scorer",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Auth state. Populated by Supabase sign-in / sign-up / OAuth.
# All four are None when signed out, all four are set when signed in.
for key, default in [
    ("access_token", None),
    ("refresh_token", None),
    ("user_id", None),       # Supabase auth user id (uuid); also used by api_client
    ("user_email", None),
    ("auth_error", None),
    ("auth_info", None),
    ("password_recovery", False),
]:
    if key not in st.session_state:
        st.session_state[key] = default


def _clear_query_params() -> None:
    """Clear URL query params across Streamlit versions."""
    if not hasattr(st, "query_params"):
        return
    params = st.query_params
    try:
        params.clear()
    except AttributeError:
        try:
            params.from_dict({})
        except Exception:
            pass


# If we just came back from Google OAuth or an email confirmation / recovery link,
# Supabase appends `?code=<authcode>` to the redirect URL.
query_params = st.query_params if hasattr(st, "query_params") else {}
auth_code = query_params.get("code") if hasattr(query_params, "get") else None
link_type = query_params.get("type") if hasattr(query_params, "get") else None
auth_err_desc = query_params.get("error_description") if hasattr(query_params, "get") else None
if auth_err_desc:
    _clear_query_params()
    st.session_state.auth_error = str(auth_err_desc)
elif not st.session_state.access_token and auth_code:
    from frontend.services import supabase_client
    result = supabase_client.exchange_code_for_session(auth_code)

    # Always clear the ?code= param so a refresh doesn't try to re-exchange.
    _clear_query_params()
    if "error" in result:
        st.session_state.auth_error = f"Sign-in link failed: {result['error']}"
    else:
        st.session_state.access_token  = result["access_token"]
        st.session_state.refresh_token = result["refresh_token"]
        st.session_state.user_id       = result["user_id"]
        st.session_state.user_email    = result["email"]
        if link_type == "recovery" or result.get("redirect_type") == "recovery":
            st.session_state.password_recovery = True
            st.session_state.auth_info = "Recovery link verified — set a new password below."
        st.rerun()


# Load custom CSS
def load_css():
    try:
        css_path = Path(__file__).parent / 'assets' / 'styles.css'
        with open(css_path, 'r') as f:
            return f'<style>{f.read()}</style>'
    except FileNotFoundError:
        return ''


st.markdown(load_css(), unsafe_allow_html=True)

# Initialize session state for view management
if 'current_view' not in st.session_state:
    st.session_state.current_view = 'landing'

# Sidebar navigation
with st.sidebar:
    st.markdown("## Navigation")

    if st.button("🏠 Home", use_container_width=True):
        st.session_state.current_view = 'landing'
        st.rerun()

    if st.button("🎯 ATS Scorer", use_container_width=True):
        st.session_state.current_view = 'scorer'
        st.rerun()

    if st.button("📊 History", use_container_width=True):
        st.session_state.current_view = 'history'
        st.rerun()

    if st.button("📚 Resources", use_container_width=True):
        st.session_state.current_view = 'resources'
        st.rerun()

    st.markdown("---")
    st.markdown("### 👤 Account")

    from frontend.services import supabase_client

    if st.session_state.auth_error:
        st.error(st.session_state.auth_error)
        st.session_state.auth_error = None
    if st.session_state.auth_info:
        st.info(st.session_state.auth_info)
        st.session_state.auth_info = None

    if st.session_state.access_token:
        # Signed-in state: show email, password update, and sign-out button.
        st.caption(f"Signed in as **{st.session_state.user_email}**")
        with st.expander("Change password", expanded=st.session_state.password_recovery):
            with st.form("change_pw_form", clear_on_submit=True):
                new_pw = st.text_input("New password (min 6 chars)", type="password", key="new_pw")
                confirm_pw = st.text_input("Confirm password", type="password", key="confirm_pw")
                submitted_pw = st.form_submit_button("Update password", use_container_width=True)
            if submitted_pw:
                if new_pw != confirm_pw:
                    st.session_state.auth_error = "Passwords do not match."
                else:
                    res = supabase_client.update_password(st.session_state.access_token, new_pw)
                    if "error" in res:
                        st.session_state.auth_error = res["error"]
                    else:
                        st.session_state.password_recovery = False
                        st.session_state.auth_info = "Password updated successfully."
                st.rerun()
        if st.button("Sign out", use_container_width=True):
            supabase_client.sign_out()
            for k in ("access_token", "refresh_token", "user_id", "user_email"):
                st.session_state[k] = None
            st.session_state.password_recovery = False
            st.rerun()
    else:
        # Signed-out state: tabs for sign-in vs sign-up + optional Google OAuth button.
        tab_in, tab_up = st.tabs(["Sign in", "Sign up"])

        with tab_in:
            with st.form("signin_form", clear_on_submit=False):
                email = st.text_input("Email", key="signin_email")
                password = st.text_input("Password", type="password", key="signin_pw")
                submitted = st.form_submit_button("Sign in", use_container_width=True)
            if submitted:
                result = supabase_client.sign_in_with_password(email, password)
                if "error" in result:
                    st.session_state.auth_error = result["error"]
                else:
                    st.session_state.access_token  = result["access_token"]
                    st.session_state.refresh_token = result["refresh_token"]
                    st.session_state.user_id       = result["user_id"]
                    st.session_state.user_email    = result["email"]
                st.rerun()

            with st.expander("Forgot password?"):
                with st.form("reset_pw_form", clear_on_submit=False):
                    reset_email = st.text_input(
                        "Account email",
                        value=st.session_state.get("signin_email", ""),
                        key="reset_email",
                    )
                    submitted_reset = st.form_submit_button("Send reset link", use_container_width=True)
                if submitted_reset:
                    res = supabase_client.reset_password_for_email(reset_email)
                    if "error" in res:
                        st.session_state.auth_error = res["error"]
                    else:
                        st.session_state.auth_info = (
                            f"Password reset link sent to {res['email']} — check your inbox (and spam folder)."
                        )
                    st.rerun()

            with st.expander("Resend confirmation email"):
                with st.form("resend_form", clear_on_submit=False):
                    resend_email = st.text_input(
                        "Email address",
                        value=st.session_state.get("signin_email", ""),
                        key="resend_email",
                    )
                    submitted_resend = st.form_submit_button("Resend email", use_container_width=True)
                if submitted_resend:
                    res = supabase_client.resend_confirmation_email(resend_email)
                    if "error" in res:
                        st.session_state.auth_error = res["error"]
                    else:
                        st.session_state.auth_info = (
                            f"Confirmation email resent to {res['email']} — check your inbox (and spam folder)."
                        )
                    st.rerun()

        with tab_up:
            with st.form("signup_form", clear_on_submit=False):
                email_up = st.text_input("Email", key="signup_email")
                password_up = st.text_input("Password (min 6 chars)", type="password", key="signup_pw")
                submitted_up = st.form_submit_button("Create account", use_container_width=True)
            if submitted_up:
                result = supabase_client.sign_up_with_password(email_up, password_up)
                if "error" in result:
                    st.session_state.auth_error = result["error"]
                elif result.get("pending_confirmation"):
                    st.session_state.auth_info = (
                        f"Check your inbox — confirmation email sent to {result['email']}."
                    )
                else:
                    st.session_state.access_token  = result["access_token"]
                    st.session_state.refresh_token = result["refresh_token"]
                    st.session_state.user_id       = result["user_id"]
                    st.session_state.user_email    = result["email"]
                st.rerun()

        oauth = supabase_client.google_oauth_url()
        if "error" in oauth:
            st.caption(f"Google sign-in unavailable: {oauth['error']}")
        else:
            st.markdown(
                "<div style='text-align:center; margin: 8px 0; color:#94a3b8;'>or</div>",
                unsafe_allow_html=True,
            )
            st.link_button(
                "Continue with Google",
                url=oauth["url"],
                use_container_width=True,
            )

# Main content area - render based on current view
if st.session_state.current_view == 'landing':
    from frontend.views import landing
    landing.render()

elif st.session_state.current_view == 'scorer':
    from frontend.views import scorer
    scorer.render()

elif st.session_state.current_view == 'history':
    from frontend.views import history
    history.render()

elif st.session_state.current_view == 'resources':
    from frontend.views import resources
    resources.render()
