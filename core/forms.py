from django import forms
from django.contrib.auth import forms as auth_forms

from .models import Apunte, UsuarioCustom


class BootstrapFormMixin:
    """Agrega las clases de Bootstrap 5 a los widgets y marca los errores."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre, field in self.fields.items():
            if isinstance(field.widget, (forms.CheckboxInput, forms.RadioSelect)):
                clase = "form-check-input"
            elif isinstance(field.widget, (forms.Select, forms.SelectMultiple)):
                clase = "form-select"
            else:
                clase = "form-control"

            if self.is_bound and self.errors.get(nombre):
                clase += " is-invalid"

            # Se conserva cualquier clase previa del widget (ej. form-control-file).
            existentes = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = f"{existentes} {clase}".strip()


class LoginForm(BootstrapFormMixin, auth_forms.AuthenticationForm):
    username = forms.CharField(
        label="Usuario",
        widget=forms.TextInput(
            attrs={"autofocus": True, "autocomplete": "username"}
        ),
    )
    password = forms.CharField(
        label="Contraseña",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


class RegistroForm(BootstrapFormMixin, auth_forms.UserCreationForm):
    first_name = forms.CharField(
        label="Nombre", max_length=150, required=False,
        widget=forms.TextInput(attrs={"autocomplete": "given-name"}),
    )
    last_name = forms.CharField(
        label="Apellido", max_length=150, required=False,
        widget=forms.TextInput(attrs={"autocomplete": "family-name"}),
    )
    email = forms.EmailField(
        label="Email", required=False,
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )

    class Meta(auth_forms.UserCreationForm.Meta):
        model = UsuarioCustom
        fields = ("username", "first_name", "last_name", "email", "carrera")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # UserCreationForm define password1/password2; los renombramos para el usuario.
        self.fields["username"].widget.attrs["autocomplete"] = "username"
        self.fields["password1"].widget.attrs["autocomplete"] = "new-password"
        self.fields["password2"].widget.attrs["autocomplete"] = "new-password"
        self.fields["password1"].label = "Contraseña"
        self.fields["password2"].label = "Repetir contraseña"


class ApunteForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Apunte
        fields = ("titulo", "descripcion", "archivo", "materia", "url_youtube", "profesor")
        widgets = {
            "titulo": forms.TextInput(attrs={"placeholder": "Ej. Guia de parcial de POO III"}),
            "descripcion": forms.Textarea(
                attrs={"rows": 4, "placeholder": "Contenido del apunte, temario, etc."}
            ),
            "url_youtube": forms.URLInput(
                attrs={"placeholder": "https://www.youtube.com/watch?v=..."}
            ),
            "archivo": forms.FileInput(attrs={"accept": "application/pdf"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["materia"].queryset = self.fields["materia"].queryset.order_by(
            "nombre"
        )
        self.fields["profesor"].queryset = self.fields["profesor"].queryset.order_by(
            "apellido", "nombre"
        )