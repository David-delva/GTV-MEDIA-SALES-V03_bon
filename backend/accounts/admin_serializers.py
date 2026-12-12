# backend/accounts/admin_serializers.py
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from core import validators

from .models import Role, User, normalize_email


class AdminUserSerializer(serializers.ModelSerializer):
    """``AdminUserDto`` : jamais de mot de passe ni de champ interne."""

    client_count = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "email", "name", "role", "is_active", "created_at", "client_count")
        read_only_fields = fields

    def get_client_count(self, user) -> int:
        annotated = getattr(user, "managed_client_count", None)
        return annotated if annotated is not None else user.managed_clients.count()


class AdminUserCreateSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=150)
    name = serializers.CharField(max_length=100, validators=[validators.full_name])
    role = serializers.ChoiceField(choices=Role.choices)
    password = serializers.CharField(
        min_length=10, max_length=128, write_only=True, trim_whitespace=False
    )

    def validate_email(self, value: str) -> str:
        return normalize_email(value)

    def validate(self, attrs):
        # Mêmes validateurs que la commande create_user et que l'admin Django (AUTH_PASSWORD_VALIDATORS)
        try:
            validate_password(
                attrs["password"], user=User(email=attrs["email"], name=attrs["name"])
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from None
        return attrs


class AdminUserUpdateSerializer(serializers.Serializer):
    """``PATCH /admin/users/:id`` : nom, rôle et/ou réinitialisation du mot de passe."""

    name = serializers.CharField(max_length=100, required=False, validators=[validators.full_name])
    role = serializers.ChoiceField(choices=Role.choices, required=False)
    password = serializers.CharField(
        min_length=10, max_length=128, write_only=True, trim_whitespace=False, required=False
    )

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Aucune modification demandée.")
        if "password" in attrs:
            user = self.context["user"]
            try:
                validate_password(attrs["password"], user=user)
            except DjangoValidationError as exc:
                raise serializers.ValidationError({"password": list(exc.messages)}) from None
        return attrs
