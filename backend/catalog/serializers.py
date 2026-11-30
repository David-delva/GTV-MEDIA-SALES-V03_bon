import re

from rest_framework import serializers

from .models import Format

FORMAT_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_]{1,49}$")


class FormatSerializer(serializers.ModelSerializer):
    class Meta:
        model = Format
        fields = ("id", "code", "label", "category", "duration_sec")
        read_only_fields = fields


class AdminFormatSerializer(serializers.ModelSerializer):
    """Format vu par l'administration : inclut les formats inactifs et le nombre de lignes."""

    line_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Format
        fields = ("id", "code", "label", "category", "duration_sec", "is_active", "created_at", "line_count")
        read_only_fields = fields


class FormatInputSerializer(serializers.Serializer):
    """Création (POST) ou modification (PATCH, ``partial=True``) d'un format."""

    code = serializers.CharField(max_length=50)
    label = serializers.CharField(max_length=100)
    category = serializers.ChoiceField(choices=Format.Category.choices)
    duration_sec = serializers.IntegerField(min_value=1, max_value=86_400, required=False, allow_null=True)
    is_active = serializers.BooleanField(default=True)

    def validate_code(self, value: str) -> str:
        code = value.strip().upper()
        if not FORMAT_CODE_RE.match(code):
            raise serializers.ValidationError(
                "Code attendu : 2 à 50 caractères, lettres majuscules, chiffres et « _ » (ex. SPOT_30S)."
            )
        return code
