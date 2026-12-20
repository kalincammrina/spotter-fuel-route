from django.urls import path

from . import views

urlpatterns = [
    path("", views.ui_view, name="ui"),
    path("api/", views.index_view, name="index"),
    path("health/", views.health_view, name="health"),
    path("api/route/", views.route_view, name="route"),
    path("api/route/map/", views.route_map_view, name="route-map"),
]
