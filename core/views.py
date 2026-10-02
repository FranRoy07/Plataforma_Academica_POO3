from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, ListView, TemplateView

from .forms import ApunteForm, RegistroForm
from .models import Apunte

PUNTOS_POR_PAGINA = 12


class ApunteListView(ListView):
    """Listado de apuntes con busqueda por titulo o materia y paginacion."""

    model = Apunte
    template_name = "home.html"
    context_object_name = "apuntes"
    paginate_by = PUNTOS_POR_PAGINA

    def get_queryset(self):
        queryset = Apunte.objects.select_related("materia", "usuario")
        busqueda = self.request.GET.get("q", "").strip()
        if busqueda:
            queryset = queryset.filter(
                Q(titulo__icontains=busqueda)
                | Q(materia__nombre__icontains=busqueda)
            )
        return queryset.distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["busqueda"] = self.request.GET.get("q", "").strip()
        return context


class RegistroView(CreateView):
    """Alta de usuario: crea la cuenta y abre sesion en el mismo paso."""

    form_class = RegistroForm
    template_name = "registro.html"
    success_url = reverse_lazy("home")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        messages.success(self.request, f"¡Bienvenido, {self.object.username}!")
        return response


class ApunteCreateView(LoginRequiredMixin, CreateView):
    """Publicacion de un apunte. El autor siempre es el usuario en sesion."""

    model = Apunte
    form_class = ApunteForm
    template_name = "apunte_form.html"

    def form_valid(self, form):
        form.instance.usuario = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, "Tu apunte se publico correctamente.")
        return response


class ApunteDetailView(DetailView):
    model = Apunte
    template_name = "apunte_detail.html"
    context_object_name = "apunte"

    def get_queryset(self):
        return Apunte.objects.select_related("materia", "profesor", "usuario")


class PerfilView(LoginRequiredMixin, TemplateView):
    template_name = "perfil.html"