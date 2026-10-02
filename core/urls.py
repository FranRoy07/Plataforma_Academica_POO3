from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import LoginForm

urlpatterns = [
    path("", views.ApunteListView.as_view(), name="home"),
    path("registro/", views.RegistroView.as_view(), name="registro"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="login.html", authentication_form=LoginForm
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("perfil/", views.PerfilView.as_view(), name="perfil"),
    path("apuntes/nuevo/", views.ApunteCreateView.as_view(), name="apunte_nuevo"),
    path("apuntes/<int:pk>/", views.ApunteDetailView.as_view(), name="apunte_detail"),
]