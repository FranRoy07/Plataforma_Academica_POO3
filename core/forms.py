from django import forms
from django.contrib.auth import forms as auth_forms
from django.core.exceptions import ValidationError

from .models import (
    Apunte,
    ArchivoApunte,
    CalificacionComentario,
    Carrera,
    Coleccion,
    Materia,
    Reporte,
    UsuarioCustom,
)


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


class RecuperarPasswordForm(BootstrapFormMixin, auth_forms.PasswordResetForm):
    """Pide el email para enviar el enlace de recuperacion, con estilos."""

    email = forms.EmailField(
        label="Email",
        max_length=254,
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "autofocus": True}
        ),
    )


class NuevaPasswordForm(BootstrapFormMixin, auth_forms.SetPasswordForm):
    """Define la contrasena nueva desde el enlace del correo, con estilos."""

    new_password1, new_password2 = auth_forms.SetPasswordMixin.create_password_fields(
        label1="Nueva contraseña", label2="Repetir nueva contraseña"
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
        label="Email", required=True,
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

    def clean_email(self):
        # Se valida en el form y no con unique=True en el modelo: hay usuarios
        # viejos con email vacio que romperian la migracion.
        email = self.cleaned_data["email"].strip()
        if UsuarioCustom.objects.filter(email__iexact=email).exists():
            raise ValidationError("Ya existe una cuenta registrada con este email.")
        return email


class ApunteForm(BootstrapFormMixin, forms.ModelForm):
    # Campo que no vive en el modelo: el apunte se guarda primero y recien
    # despues se agrega a las colecciones elegidas (el M2M necesita el pk).
    # El queryset se recorta a las colecciones del usuario en __init__.
    colecciones = forms.ModelMultipleChoiceField(
        queryset=Coleccion.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Guardar en mis colecciones",
        help_text="Opcional. Elegí en qué colecciones tuyas aparece el apunte.",
    )

    class Meta:
        model = Apunte
        fields = (
            "titulo",
            "descripcion",
            "archivo",
            "materia",
            "carrera",
            "url_youtube",
            "es_publico",
        )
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
            "archivo": forms.FileInput(
                attrs={
                    "accept": (
                        ".pdf,.txt,.csv,.pptx,.docx,.xlsx,.png,.jpg,.jpeg,"
                        ".mp3,.mp4,.webm"
                    )
                }
            ),
        }

    def __init__(self, *args, usuario=None, **kwargs):
        # BootstrapFormMixin consulta self.errors al final de super().__init__ y
        # eso dispara full_clean() de una: el queryset de colecciones todavia
        # seria el vacio declarado y rechazaria cualquier pk elegida. Guardamos
        # el usuario antes para que full_clean() recorte el queryset a tiempo.
        self._usuario = usuario
        super().__init__(*args, **kwargs)
        self.fields["materia"].queryset = self.fields["materia"].queryset.order_by(
            "nombre"
        )
        self.fields["carrera"].queryset = Carrera.objects.all()
        self.fields["carrera"].empty_label = "Sin carrera especifica"
        self.fields["es_publico"].label = "Apunte publico"
        self.fields["es_publico"].help_text = (
            "Desmarcalo para que solo vos puedas verlo."
        )
        self.fields["archivo"].help_text = (
            "PDF, TXT, CSV, Office o imagenes hasta 10 MB. "
            "Grabaciones MP3/MP4/WebM hasta 50 MB."
        )
        # El picker de colecciones solo ofrece las del propio usuario. En el GET
        # el queryset no se toca en full_clean, asi que se ajusta aca.
        self._ajustar_colecciones()
        # BootstrapFormMixin no conoce CheckboxSelectMultiple y le pone
        # form-control; los checkboxes necesitan form-check-input.
        if self.fields.get("colecciones"):
            self.fields["colecciones"].widget.attrs["class"] = "form-check-input"
        # Optgroups por año. La materia ya no guarda un año propio: el año de
        # referencia sale de sus carreras. El anio del encabezado es el de la
        # Licenciatura, o el menor si la materia no pertenece a esa carrera.
        grupos = {}
        for materia in self.fields["materia"].queryset.prefetch_related(
            "carreras_en__carrera"
        ):
            anio = materia.anio_referencia
            grupos.setdefault(anio, []).append((materia.pk, materia.nombre))
        etiqueta_anio = dict(Materia.ANIOS)
        self.fields["materia"].choices = [
            (etiqueta_anio.get(anio, "Sin año asignado"), opciones)
            for anio, opciones in sorted(
                grupos.items(), key=lambda par: (par[0] is None, par[0])
            )
        ]

    def _ajustar_colecciones(self):
        campo = self.fields.get("colecciones")
        if campo is None:
            return
        campo.queryset = (
            Coleccion.objects.filter(usuario=self._usuario)
            if self._usuario is not None
            else Coleccion.objects.none()
        )

    def full_clean(self):
        # Se reajusta antes de validar: BootstrapFormMixin dispara full_clean()
        # dentro de su __init__, antes de que corra el resto del __init__.
        self._ajustar_colecciones()
        super().full_clean()


class ArchivoApunteForm(BootstrapFormMixin, forms.ModelForm):
    """Formulario de la formset de archivos extra de un apunte."""

    class Meta:
        model = ArchivoApunte
        fields = ("titulo_archivo", "archivo")
        widgets = {
            "titulo_archivo": forms.TextInput(
                attrs={"placeholder": "Ej. Practica 1, Parte 2, Teoria"}
            ),
            "archivo": forms.FileInput(
                attrs={
                    "accept": (
                        ".pdf,.txt,.csv,.pptx,.docx,.xlsx,.png,.jpg,.jpeg,"
                        ".mp3,.mp4,.webm"
                    )
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["archivo"].help_text = (
            "PDF, TXT, CSV, Office o imagenes hasta 10 MB. "
            "Grabaciones MP3/MP4/WebM hasta 50 MB."
        )


class ApunteEditForm(ApunteForm):
    """Al editar, el PDF es opcional: si no se sube uno nuevo se conserva el que hay.

    Si el campo siguiera siendo obligatorio no se podria corregir el titulo sin
    volver a adjuntar el archivo, y Django vaciaria ``archivo`` al guardar si
    el campo viniera vacio.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # El picker de colecciones es solo del alta: al editar, agregar/quitar
        # apuntes de una coleccion se hace desde el detalle del apunte.
        self.fields.pop("colecciones", None)
        self.fields["archivo"].required = False
        self.fields["archivo"].help_text = (
            "Dejalo vacio para conservar el archivo que ya tenes subido."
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
            if apunte.usuario_id == usuario.pk:
                raise ValidationError("No podes calificar tu propio apunte.")
            ya_califico = CalificacionComentario.objects.filter(
                apunte=apunte, usuario=usuario
            )
            if self.instance.pk:
                ya_califico = ya_califico.exclude(pk=self.instance.pk)
            if ya_califico.exists():
                raise ValidationError("Ya calificaste este apunte.")
        return self.cleaned_data


class PerfilForm(BootstrapFormMixin, forms.ModelForm):
    """Edicion del perfil del usuario en sesion."""

    # Campo que no vive en el modelo: al marcarlo, la vista borra la foto
    # subida y el usuario vuelve al avatar generado por DiceBear.
    eliminar_foto = forms.BooleanField(
        required=False,
        label="Eliminar foto de perfil",
    )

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
        self.fields["email"].required = True
        self.fields["foto_perfil"].help_text = (
            "JPG, PNG o WebP de hasta 5 MB."
        )

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip()
        if not email:
            raise ValidationError("El email es obligatorio.")
        usuarios = UsuarioCustom.objects.filter(email__iexact=email)
        if self.instance.pk:
            usuarios = usuarios.exclude(pk=self.instance.pk)
        if usuarios.exists():
            raise ValidationError("Ya existe una cuenta registrada con este email.")
        return email


class ColeccionForm(BootstrapFormMixin, forms.ModelForm):
    """Alta y edicion de una coleccion de apuntes propia."""

    class Meta:
        model = Coleccion
        fields = ("titulo", "descripcion", "es_publico")
        widgets = {
            "titulo": forms.TextInput(attrs={"placeholder": "Ej. Finales de POO III"}),
            "descripcion": forms.Textarea(
                attrs={"rows": 3, "placeholder": "De qué trata la colección (opcional)."}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["es_publico"].label = "Colección pública"
        self.fields["es_publico"].help_text = (
            "Desmarcalo para que solo vos puedas verla."
        )


class ReporteForm(BootstrapFormMixin, forms.ModelForm):
    """Formulario de reporte de contenido inapropiado.

    El elemento y el objeto reportado (apunte/comentario) los fija la vista; el
    usuario solo elige el motivo y deja un detalle opcional.
    """

    class Meta:
        model = Reporte
        fields = ("motivo", "detalle")
        widgets = {
            "detalle": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Opcional: contá por qué lo reportás."}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["motivo"].empty_label = "Elegí un motivo"
        self.fields["motivo"].required = True
        self.fields["detalle"].label = "Detalle"