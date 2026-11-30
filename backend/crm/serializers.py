# backend/crm/serializers.py
from rest_framework import serializers

from .models import Client


class ClientSerializer(serializers.ModelSerializer):
    """``ClientDto`` du frontend : ``{id, name, sector}``."""

    class Meta:
        model = Client
        fields = ("id", "name", "sector")
        read_only_fields = fields


class AdminClientSerializer(serializers.ModelSerializer):
    project_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Client
        fields = ("id", "name", "sector", "is_active", "created_at", "project_count")
        read_only_fields = fields


class ClientCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    sector = serializers.CharField(max_length=50, required=False, allow_null=True, allow_blank=True)


class ClientUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False)
    sector = serializers.CharField(max_length=50, required=False, allow_null=True, allow_blank=True)


class ActiveFlagSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()
