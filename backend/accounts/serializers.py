# backend/accounts/serializers.py
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import User


class AuthUserSerializer(serializers.ModelSerializer):
    """Utilisateur exposé au frontend : jamais de mot de passe ni de champs internes."""

    class Meta:
        model = User
        fields = ("id", "email", "name", "role")
        read_only_fields = fields


class PasswordChangeSerializer(serializers.Serializer):
    """``POST /auth/password`` : l'utilisateur connecté change son propre mot de passe."""

    current_password = serializers.CharField(max_length=128, trim_whitespace=False)
    new_password = serializers.CharField(min_length=10, max_length=128, trim_whitespace=False)

    def validate(self, attrs):
        user = self.context["user"]
        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError(
                {"current_password": "Mot de passe actuel incorrect."}
            )
        if attrs["current_password"] == attrs["new_password"]:
            raise serializers.ValidationError(
                {"new_password": "Le nouveau mot de passe doit être différent de l'actuel."}
            )
        try:
            validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": list(exc.messages)}) from None
        return attrs
