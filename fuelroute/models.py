from django.db import models


class City(models.Model):
    """US city centroids, used to geocode fuel stations and request inputs offline."""

    state_code = models.CharField(max_length=2)
    state_name = models.CharField(max_length=64)
    name = models.CharField(max_length=128)
    name_norm = models.CharField(max_length=128)
    latitude = models.FloatField()
    longitude = models.FloatField()

    class Meta:
        indexes = [models.Index(fields=["state_code", "name_norm"])]
        verbose_name_plural = "cities"

    def __str__(self):
        return f"{self.name}, {self.state_code}"


class FuelStation(models.Model):
    """One truck stop from the provided price file, with precomputed coordinates."""

    opis_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=128)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=128)
    state = models.CharField(max_length=2)
    rack_id = models.IntegerField(null=True)
    retail_price = models.DecimalField(max_digits=8, decimal_places=5)
    latitude = models.FloatField()
    longitude = models.FloatField()
    geocode_source = models.CharField(max_length=16, default="city")

    class Meta:
        indexes = [models.Index(fields=["state", "city"])]

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state}) ${self.retail_price}"
