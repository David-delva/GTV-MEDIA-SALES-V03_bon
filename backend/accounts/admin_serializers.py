# backend/accounts/admin_serializers.py
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Role, User, normalize_email


class AdminUserSerializer(serializers.ModelSerializer):
    """``AdminUserDto`` : jamais de mot de passe ni de champ interne."""

    class Meta:
        model = User
        fields = ("id", "email", "name", "role", "is_active", "created_at")
        read_only_fields = fields


class AdminUserCreateSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=150)
    name = serializers.CharField(max_length=100)
    role = serializers.ChoiceField(choices=Role.choices)
    password = serializers.CharField(
        min_length=10, max_length=128, write_only=True, trim_whitespace=False
    )

    def validate_email(self, value: str) -> str:
        return normalize_email(value)

    def validate(self, attrs):
        # Mêmes validateurs que la commande create_user et que l'admin Django (AUTH_PASSWORD_VALIDATORS)
        try:
            validate_password(attrs["password"], user=User(email=attrs["email"], name=attrs["name"]))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from None
        return attrs
