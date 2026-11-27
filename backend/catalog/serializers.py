from rest_framework import serializers

from .models import Format


class FormatSerializer(serializers.ModelSerializer):
    class Meta:
        model = Format
        fields = ("id", "code", "label", "category", "duration_sec")
        read_only_fields = fields
