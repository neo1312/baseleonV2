from django.forms import ModelForm
from im.models import Category ,Product
from django import forms

class categoryForm(ModelForm):
    class Meta:
        model = Category 
        fields = '__all__'

class productForm(ModelForm):
    class Meta:
        model =Product 
        fields = '__all__'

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
