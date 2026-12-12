# backend/crm/serializers.py
from rest_framework import serializers

from core import validators

from .models import Client, Contact

BILLING_FIELDS = (
    "legal_name",
    "tax_id",
    "rccm",
    "address",
    "city",
    "country",
    "email",
    "phone",
    "full_name",
    "civility",
    "client_type",
    "postal_code",
    "vat_number",
    "legal_form",
)


class AccountManagerField(serializers.Field):
    """Commercial responsable : ``{id, name}`` ou ``null``."""

    def __init__(self, **kwargs):
        super().__init__(read_only=True, **kwargs)

    def to_representation(self, user):
        return {"id": str(user.id), "name": user.name} if user else None

    def get_attribute(self, instance):
        return instance.account_manager


MANAGER_FIELDS = ("account_manager", "account_manager_since")


class ClientSerializer(serializers.ModelSerializer):
    """``ClientDto`` du frontend : ``{id, name, sector, accountManager}``."""

    account_manager = AccountManagerField()

    class Meta:
        model = Client
        fields = ("id", "name", "sector", "account_manager")
        read_only_fields = fields


class AdminClientSerializer(serializers.ModelSerializer):
    project_count = serializers.IntegerField(read_only=True)
    account_manager = AccountManagerField()

    class Meta:
        model = Client
        fields = (
            "id",
            "name",
            "sector",
            "is_active",
            "created_at",
            "project_count",
            *BILLING_FIELDS,
            *MANAGER_FIELDS,
        )
        read_only_fields = fields


class ClientDetailSerializer(serializers.ModelSerializer):
    """Fiche entreprise complète (facturation + consentement)."""

    billing_missing = serializers.SerializerMethodField()
    account_manager = AccountManagerField()

    class Meta:
        model = Client
        fields = (
            "id",
            "name",
            "sector",
            "is_active",
            "created_at",
            "updated_at",
            *BILLING_FIELDS,
            "consent_marketing",
            "billing_missing",
            *MANAGER_FIELDS,
        )
        read_only_fields = fields

    def get_billing_missing(self, client):
        from billing.services import billing_missing

        return billing_missing(client)


def _optional(max_length: int, **kwargs):
    return serializers.CharField(
        max_length=max_length, required=False, allow_null=True, allow_blank=True, **kwargs
    )


class ClientBillingFieldsMixin(serializers.Serializer):
    legal_name = _optional(200)
    tax_id = _optional(50)
    rccm = _optional(50)
    address = _optional(255)
    city = _optional(100, validators=[validators.letters_only])
    country = _optional(100, validators=[validators.letters_only])
    email = serializers.EmailField(
        max_length=150, required=False, allow_null=True, allow_blank=True
    )
    phone = _optional(30)
    full_name = _optional(150, validators=[validators.full_name])
    civility = _optional(20)
    client_type = _optional(50)
    postal_code = _optional(20)
    vat_number = _optional(50)
    legal_form = _optional(100)

    def validate_phone(self, value):
        return validators.gabon_phone(value)


class ClientCreateSerializer(ClientBillingFieldsMixin):
    """``name`` (nom affiché) est déduit de la raison sociale, sinon du nom complet."""

    name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    sector = _optional(50)

    def validate(self, attrs):
        name = next(
            (
                v.strip()
                for v in (attrs.get("name"), attrs.get("legal_name"), attrs.get("full_name"))
                if v and v.strip()
            ),
            "",
        )
        if not name:
            raise serializers.ValidationError(
                {"name": "Indiquez un nom complet ou une raison sociale."}
            )
        attrs["name"] = name[:150]
        return attrs


class ClientUpdateSerializer(ClientBillingFieldsMixin):
    name = serializers.CharField(max_length=150, required=False)
    sector = _optional(50)


class PortalCompanyUpdateSerializer(ClientBillingFieldsMixin):
    """Ce que le client peut compléter lui-même depuis son espace (pas le nom commercial)."""

    sector = _optional(50)
    consent_marketing = serializers.BooleanField(required=False)


class ActiveFlagSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()


class ClientContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = ("id", "full_name", "function", "email", "phone", "created_at")
        read_only_fields = fields


class ClientContactCreateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150, validators=[validators.full_name])
    function = _optional(100)
    email = serializers.EmailField(max_length=150)
    phone = _optional(30)

    def validate_phone(self, value):
        return validators.gabon_phone(value)


class ClientAssignmentSerializer(serializers.Serializer):
    """Ligne d'historique du responsable d'un client."""

    id = serializers.UUIDField()
    created_at = serializers.DateTimeField()
    source = serializers.CharField()
    source_label = serializers.CharField(source="get_source_display")
    reason = serializers.CharField()

    def to_representation(self, row):
        data = super().to_representation(row)
        person = lambda u: {"id": str(u.id), "name": u.name} if u else None  # noqa: E731
        data["previous"] = person(row.previous)
        data["new"] = person(row.new)
        data["assigned_by"] = person(row.assigned_by)
        return data


class AssignClientSerializer(serializers.Serializer):
    user_id = serializers.UUIDField(allow_null=True)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class ReassignClientsSerializer(serializers.Serializer):
    from_user_id = serializers.UUIDField()
    to_user_id = serializers.UUIDField()
    client_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, allow_empty=False
    )
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
