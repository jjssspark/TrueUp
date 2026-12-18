import hmac

from fastapi import Request
from pydantic import SecretStr

from trueup.api.responses import ApiError


def require_bearer(request: Request, secret: SecretStr | None) -> None:
    """secret이 없으면 누구도 통과하지 못한다."""
    given = request.headers.get("Authorization", "").encode()
    if secret is None or not hmac.compare_digest(
        given, f"Bearer {secret.get_secret_value()}".encode()
    ):
        raise ApiError(401, "AUTH_TOKEN_INVALID", "토큰이 올바르지 않습니다")
