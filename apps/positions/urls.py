from django.urls import path
from .views import PositionCreateView, PositionListView, PositionToggleView, PositionUpdateView

app_name = 'positions'
urlpatterns = [
    path('', PositionListView.as_view(), name='list'),
    path('nuevo/', PositionCreateView.as_view(), name='create'),
    path('<int:pk>/editar/', PositionUpdateView.as_view(), name='edit'),
    path('<int:pk>/estado/', PositionToggleView.as_view(), name='toggle'),
]
