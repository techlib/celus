import factory
from core.fake_data import UserFactory

from validator.models import ValidatorAPIKey


class ValidatorAPIKeyFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ValidatorAPIKey

    api_key = factory.Faker("uuid4")
    user = factory.SubFactory(UserFactory)
