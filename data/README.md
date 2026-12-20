# Data

- `fuel-prices-for-be-assessment.csv`: truck stop fuel prices supplied with the Spotter assessment.
- `us_cities.csv`: US city centroids, trimmed to the columns this project uses, from the
  [US Cities Database](https://github.com/kelvins/US-Cities-Database) by Kelvin S. do Prado (MIT License).
  `python manage.py load_fuel_data` uses it to place every station at its city, offline.
