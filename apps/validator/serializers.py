from rest_framework.fields import CharField
from rest_framework.serializers import Serializer


class ValidatorAPIKeySerializer(Serializer):
    api_key = CharField()
