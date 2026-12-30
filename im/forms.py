from django.forms import ModelForm
from im.models import Category, Product, StoreProfile
from django import forms

class categoryForm(ModelForm):
    class Meta:
        model = Category 
        fields = '__all__'

class productForm(ModelForm):
    class Meta:
        model =Product 
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not StoreProfile.load().iva_enabled:
            self.fields.pop('tiene_iva', None)

    def save(self, commit=True):
        instance = super().save(commit=False)
        if not StoreProfile.load().iva_enabled:
            instance.tiene_iva = False
        if commit:
            instance.save()
            self.save_m2m()
        return instance

class ProductCSVUploadForm(forms.Form):
    csv_file = forms.FileField(
        label='Selecciona el archivo CSV',
        help_text='Sube un archivo CSV con los datos de los productos',
        widget=forms.FileInput(attrs={'accept': '.csv'})
    )
    skip_errors = forms.BooleanField(
        label='Omitir filas con errores',
        required=False,
        initial=False,
        help_text='Si lo marcas, la importación seguirá aunque algunas filas fallen'
    )


class StoreProfileForm(forms.ModelForm):
    class Meta:
        model = StoreProfile
        fields = ('name', 'address', 'admin_name', 'phone', 'iva_enabled')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre de la tienda'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Dirección de la tienda'}),
            'admin_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre del administrador general'}),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Teléfono'}),
            'iva_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
