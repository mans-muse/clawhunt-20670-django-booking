from django.urls import path
from booking import views
urlpatterns=[
 path("api/equipment",views.equipment),
 path("api/reservations",views.reservations),
 path("api/reservations/<int:rid>/approve",lambda r,rid:views.transition(r,rid,"approve")),
 path("api/reservations/<int:rid>/reject",lambda r,rid:views.transition(r,rid,"reject")),
 path("api/reservations/<int:rid>/cancel",lambda r,rid:views.transition(r,rid,"cancel")),
 path("api/audit",views.audit),
]
