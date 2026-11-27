# backend/accounts/serializers.py
from rest_framework import serializers

from .models import User


class AuthUserSerializer(serializers.ModelSerializer):
    """Utilisateur exposé au frontend : jamais de mot de passe ni de champs internes."""

    class Meta:
        model = User
        fields = ("id", "email", "name", "role")
        read_only_fields = fields
