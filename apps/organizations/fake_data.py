import factory
from faker import Faker

from organizations.models import Organization, OrganizationAltName

fake = Faker()


class OrganizationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Organization
        django_get_or_create = ("short_name",)

    ext_id = factory.Sequence(lambda n: n)
    ico = factory.Sequence(lambda n: n)
    name = factory.Sequence(lambda n: f"Organization #{n}")
    internal_id = factory.LazyAttribute(lambda x: x.name.lower().replace(" ", "_"))
    short_name = factory.Sequence(lambda n: f"Org{n}")
    url = factory.Faker("url")
    fte = factory.Faker("pyint")
    address = factory.LazyAttribute(lambda x: {"street": fake.street_address()})
    parent = None


class OrganizationAltNameFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = OrganizationAltName
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Organization Alt Name #{n}")
    organization = factory.SubFactory(OrganizationFactory)
