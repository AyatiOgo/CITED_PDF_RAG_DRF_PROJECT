from django.contrib.auth.models import update_last_login
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.serializers import (
    AuthResponseSerializer,
    DetailSerializer,
    LoginSerializer,
    LogoutSerializer,
    RegisterSerializer,
    TokenPairSerializer,
    UserSerializer,
    tokens_for,
)

TAGS = ["auth"]


class RegisterView(APIView):
    """POST {username, email, password, first_name?, last_name?}:
    create an account. Returns the user and a token pair."""

    permission_classes = [AllowAny]
    throttle_scope = "auth"

    @extend_schema(
        tags=TAGS,
        summary="Create an account",
        request=RegisterSerializer,
        responses={201: AuthResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        return Response(
            {"user": UserSerializer(user).data, "tokens": tokens_for(user)},
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    """POST {username, password}: `username` may also be the email.
    Returns the user and a token pair."""

    permission_classes = [AllowAny]
    throttle_scope = "auth"

    @extend_schema(
        tags=TAGS,
        summary="Log in with username or email",
        request=LoginSerializer,
        responses={200: AuthResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        update_last_login(None, user)

        return Response({"user": UserSerializer(user).data, "tokens": tokens_for(user)})


class RefreshTokenView(APIView):
    """POST {refresh}: returns a new access token (and a new refresh
    token, since refresh tokens are rotated)."""

    permission_classes = [AllowAny]

    @extend_schema(
        tags=TAGS,
        summary="Get a new access token",
        request=TokenRefreshSerializer,
        responses={200: TokenPairSerializer, 401: DetailSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = TokenRefreshSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_401_UNAUTHORIZED)

        return Response(serializer.validated_data)


class LogoutView(APIView):
    """POST {refresh}: revoke the refresh token. The access token stays
    valid until it expires, so the client should discard it."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=TAGS,
        summary="Log out (revoke a refresh token)",
        request=LogoutSerializer,
        responses={204: None, 400: DetailSerializer},
    )
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            token = RefreshToken(serializer.validated_data["refresh"])
        except TokenError:
            return Response(
                {"detail": "Invalid or expired refresh token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if str(token.get("user_id")) != str(request.user.id):
            return Response(
                {"detail": "This token belongs to another user."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        token.blacklist()
        return Response(status=status.HTTP_204_NO_CONTENT )


class MeView(APIView):
    """GET: the logged-in user's details."""

    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="The logged-in user", responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)
