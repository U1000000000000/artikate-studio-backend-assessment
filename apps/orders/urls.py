from django.urls import path

from apps.orders.views import orders_summary_view

urlpatterns = [
    path("summary/", orders_summary_view, name="orders-summary"),
]
