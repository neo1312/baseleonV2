"""Per-instance store settings (store profile + IVA toggle)."""
from django.contrib import messages
from django.shortcuts import redirect, render

from crm.decorators import role_required
from im.forms import StoreProfileForm
from im.models import StoreProfile


@role_required('Admin')
def store_settings(request):
    profile = StoreProfile.load()
    if request.method == 'POST':
        form = StoreProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Configuración de la tienda guardada correctamente.')
            return redirect('im:store_settings')
    else:
        form = StoreProfileForm(instance=profile)
    return render(request, 'store/settings.html', {
        'title': 'Configuración de la tienda',
        'form': form,
        'profile': profile,
    })
