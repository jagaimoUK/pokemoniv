"""Vertex SDK factory using a trusted project and a dedicated GCE runtime identity."""
import os
import re

from pvpoke_tournament_gemini_sdk import GeminiSession, ProviderFailure


def vertex_session(*, trusted_enable=False, project=None, credentials=None):
    """Use only explicitly supplied runtime credentials on an already-approved project."""
    if (trusted_enable is not True or type(project) is not str
            or re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project) is None
            or credentials is None):
        raise ProviderFailure("vertex_disabled")
    try:
        from google import genai
        from google.auth.credentials import Credentials
        from google.genai import types
        if not isinstance(credentials, Credentials):
            raise TypeError("invalid authorized credentials")
        # Do not infer the destination or quota/billing project from ambient config.
        if getattr(credentials, "quota_project_id", None) not in (None, project):
            raise ValueError("foreign quota project")
        client=genai.Client(
            enterprise=True, project=project, location="global", credentials=credentials,
            http_options=types.HttpOptions(
                api_version="v1beta1", base_url="https://aiplatform.googleapis.com",
                client_args={"trust_env":False}, async_client_args={"trust_env":False},
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        return GeminiSession(client,types)
    except Exception:
        raise ProviderFailure("vertex_unavailable") from None


def valid_runtime_identity(project, account):
    return (type(project) is str and type(account) is str and
            re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]@"+re.escape(project)+
                         r"\.iam\.gserviceaccount\.com",account) is not None)


def metadata_vertex_session(*, trusted_enable=False, project=None, service_account=None):
    """No key files, user OAuth, environment discovery, or Developer fallback."""
    if (trusted_enable is not True or type(project) is not str
            or re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project) is None
            or not valid_runtime_identity(project,service_account)):
        raise ProviderFailure("vertex_disabled")
    overrides=("GCE_METADATA_HOST", "GCE_METADATA_ROOT", "GCE_METADATA_IP",
               "GOOGLE_APPLICATION_CREDENTIALS", "GEMINI_API_KEY", "GOOGLE_API_KEY")
    if any(name in os.environ for name in overrides):
        raise ProviderFailure("vertex_environment_override")
    try:
        from google.auth.compute_engine import Credentials
        credentials=Credentials(service_account_email=service_account,
                                scopes=("https://www.googleapis.com/auth/cloud-platform",),
                                universe_domain="googleapis.com")
    except Exception:
        raise ProviderFailure("vertex_unavailable") from None
    return vertex_session(trusted_enable=True,project=project,credentials=credentials)
