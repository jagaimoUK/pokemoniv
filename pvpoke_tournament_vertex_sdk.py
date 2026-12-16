"""Staged SDK factory only. Not reachable from the tournament gateway."""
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
