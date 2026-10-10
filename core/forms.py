from django import forms
from django.contrib.auth import forms as auth_forms
from django.core.exceptions import ValidationError

from .models import Apunte, CalificacionComentario, Materia, UsuarioCustom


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
    # Se redeclaran los dos campos de contraseña para ponerlos en español.
    # No alcanza con asignar self.fields["password2"].label en __init__: el
    # BoundField captura el label al crearse (boundfield.py) y el include
    # renderiza field.label, no fields[...].label. Declarandolos aqui gana
    # nuestra version porque las declared_fields del subclas sobrescriben
    # las de BaseUserCreationForm (create_password_fields).
    password1, password2 = auth_forms.SetPasswordMixin.create_password_fields(
        label1="Contraseña", label2="Repetir contraseña"
    )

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
        self.fields["username"].widget.attrs["autocomplete"] = "username"
        # La carrera sale de las 3 opciones de la UNO y es obligatoria.
        self.fields["carrera"].required = True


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
                attrs={
                    "placeholder": "https://www.youtube.com/watch?v=... o https://youtu.be/..."
                }
            ),
            "archivo": forms.FileInput(attrs={"accept": "application/pdf"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["materia"].queryset = self.fields["materia"].queryset.order_by(
            "anio", "nombre"
        )
        # Optgroups por año. El choices del modelo viene en (valor, etiqueta)
        # plano, así que se agrupa acá para que el select muestre "1.º año",
        # "2.º año", etc. La etiqueta de cada opción es solo el nombre: el año
        # ya está en el encabezado del grupo.
        grupos = {}
        for materia in self.fields["materia"].queryset:
            grupos.setdefault(materia.anio, []).append(
                (materia.pk, materia.nombre_para_filtro)
            )
        etiqueta_anio = dict(Materia.ANIOS)
        self.fields["materia"].choices = [
            (etiqueta_anio.get(anio, str(anio)), opciones)
            for anio, opciones in sorted(grupos.items())
        ]
        self.fields["profesor"].queryset = self.fields["profesor"].queryset.order_by(
            "apellido", "nombre"
        )


class ApunteEditForm(ApunteForm):
    """Al editar, el PDF es opcional: si no se sube uno nuevo se conserva el que hay.

    Si el campo siguiera siendo obligatorio no se podria corregir el titulo sin
    volver a adjuntar el archivo, y Django vaciaria ``archivo`` al guardar si
    el campo viniera vacio.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["archivo"].required = False
        self.fields["archivo"].help_text = (
            "Dejalo vacio para conservar el PDF que ya tenes subido."
        )


class CalificacionComentarioForm(BootstrapFormMixin, forms.ModelForm):
    """Puntuacion de 1 a 5 y comentario opcional sobre un apunte."""

    class Meta:
        model = CalificacionComentario
        fields = ("puntuacion", "comentario")
        widgets = {
            "puntuacion": forms.RadioSelect(
                choices=[(n, f"{n}") for n, _ in CalificacionComentario.PUNTUACION_CHOICES]
            ),
            "comentario": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Opcional: contá qué te sirvió de este apunte.",
                }
            ),
        }

    def __init__(self, *args, apunte=None, usuario=None, **kwargs):
        # apunte y usuario llegan desde la vista: si se esperara que los pongas
        # en instance, el clean()correria antes de que form_valid los asigne y
        # el chequeo de "ya calificaste" nunca encontraria nada.
        # Se asignan ANTES de super().__init__ porque BootstrapFormMixin consulta
        # self.errors (y eso dispara full_clean -> clean) durante el super().
        self.apunte = apunte
        self.usuario = usuario
        super().__init__(*args, **kwargs)
        self.fields["puntuacion"].label = "¿Qué te pareció?"
        self.fields["puntuacion"].widget.attrs["class"] = "form-check-input"
        self.fields["comentario"].label = "Comentario"

    def clean(self):
        super().clean()
        apunte = self.apunte or self.instance.apunte
        usuario = self.usuario or self.instance.usuario
        if apunte and usuario:
            ya_califico = CalificacionComentario.objects.filter(
                apunte=apunte, usuario=usuario
            ).exists()
            if ya_califico:
                raise ValidationError("Ya calificaste este apunte.")
        return self.cleaned_data


class PerfilForm(BootstrapFormMixin, forms.ModelForm):
    """Edicion del perfil del usuario en sesion."""

    class Meta:
        model = UsuarioCustom
        fields = ("first_name", "last_name", "email", "carrera", "biografia", "foto_perfil")
        widgets = {
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "last_name": forms.TextInput(attrs={"autocomplete": "family-name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "biografia": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Contá algo breve sobre vos."}
            ),
            "foto_perfil": forms.FileInput(attrs={"accept": "image/*"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # La carrera es obligatoria tambien al editar el perfil.
        self.fields["carrera"].required = True