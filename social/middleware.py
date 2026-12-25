from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings


ACCESS_COOKIE_NAME = "vitrigo_access"
REFRESH_COOKIE_NAME = "vitrigo_refresh"


def set_jwt_cookies(response, access_token, refresh_token):
    response._jwt_cookies_managed = True
    cookie_options = {
        "httponly": True,
        "secure": not settings.DEBUG,
        "samesite": "Lax",
        "path": "/",
    }
    response.set_cookie(
        ACCESS_COOKIE_NAME,
        access_token,
        max_age=int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()),
        **cookie_options,
    )
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        refresh_token,
        max_age=int(api_settings.REFRESH_TOKEN_LIFETIME.total_seconds()),
        **cookie_options,
    )


def clear_jwt_cookies(response):
    response._jwt_cookies_managed = True
    response.delete_cookie(ACCESS_COOKIE_NAME, path="/", samesite="Lax")
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/", samesite="Lax")


class JwtCookieAuthenticationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path_info.startswith("/admin/"):
            request.user = AnonymousUser()
            self._authenticate_cookie(request)

        response = self.get_response(request)
        if getattr(response, "_jwt_cookies_managed", False):
            return response
        token_data = getattr(request, "_jwt_cookie_tokens", None)
        if token_data:
            set_jwt_cookies(
                response,
                token_data["access"],
                token_data.get("refresh", request.COOKIES[REFRESH_COOKIE_NAME]),
            )
        elif getattr(request, "_jwt_clear_cookies", False):
            clear_jwt_cookies(response)
        return response

    @staticmethod
    def _authenticate_cookie(request):
        authentication = JWTAuthentication()
        access_token = request.COOKIES.get(ACCESS_COOKIE_NAME)
        if access_token:
            try:
                validated_token = authentication.get_validated_token(access_token)
                request.user = authentication.get_user(validated_token)
                return
            except (AuthenticationFailed, InvalidToken):
                pass

        refresh_token = request.COOKIES.get(REFRESH_COOKIE_NAME)
        if not refresh_token:
            request._jwt_clear_cookies = bool(access_token)
            return

        serializer = TokenRefreshSerializer(data={"refresh": refresh_token})
        try:
            token_is_valid = serializer.is_valid()
        except TokenError:
            token_is_valid = False
        if not token_is_valid:
            request._jwt_clear_cookies = True
            return

        token_data = serializer.validated_data
        try:
            validated_token = authentication.get_validated_token(token_data["access"])
            request.user = authentication.get_user(validated_token)
        except (AuthenticationFailed, InvalidToken):
            request._jwt_clear_cookies = True
            return
        request._jwt_cookie_tokens = token_data
