from datetime import time

import factory
from django.contrib.auth import get_user_model

from organization.models import Branch, Employee, Shift, ShiftDay


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = get_user_model()

    username = factory.Sequence(lambda n: f"99890{n:07d}")
    first_name = factory.Faker("first_name")
    last_name = factory.Faker("last_name")
    role = "employee"
    password = factory.django.Password("test-pass-12345")


class BranchFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Branch

    name = factory.Sequence(lambda n: f"Filial {n}")
    lat = 41.311081
    lng = 69.240562
    radius_m = 100


class ShiftFactory(factory.django.DjangoModelFactory):
    """Du-Ju 09:00-18:00, Shanba 09:00-15:00."""

    class Meta:
        model = Shift
        skip_postgeneration_save = True

    name = factory.Sequence(lambda n: f"Smena {n}")
    grace_minutes = 10

    @factory.post_generation
    def days(self, create, extracted, **kwargs):
        if not create:
            return
        schedule = extracted or {**{d: (time(9), time(18)) for d in range(5)}, 5: (time(9), time(15))}
        ShiftDay.objects.bulk_create(
            ShiftDay(shift=self, weekday=d, start_time=start, end_time=end) for d, (start, end) in schedule.items()
        )


class EmployeeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Employee

    user = factory.SubFactory(UserFactory)
    branch = factory.SubFactory(BranchFactory)
    shift = factory.SubFactory(ShiftFactory)
    position = "Mutaxassis"
