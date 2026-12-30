"""Context processors for global template variables"""
from django.conf import settings

from crm.utils import get_dashboard_for_user, get_menu_for_user
from crm.decorators import get_user_role, get_all_user_roles


def user_dashboard_context(request):
    """Add user dashboard, menu and store settings to all templates"""
    context = {
        'csrf_cookie_name': getattr(settings, 'CSRF_COOKIE_NAME', 'csrftoken'),
    }

    fallback_name = getattr(settings, 'STORE_NAME', '') or 'Ferretería León'
    try:
        from im.models import StoreProfile
        profile = StoreProfile.load()
        store_name = (profile.name or fallback_name).strip()
        context.update({
            'store_profile': profile,
            'store_iva_enabled': bool(profile.iva_enabled),
            'store_name': store_name,
            'store_address': (profile.address or '').strip(),
        })
    except Exception:
        context.update({
            'store_profile': None,
            'store_iva_enabled': True,
            'store_name': fallback_name,
            'store_address': '',
        })
    
    if request.user.is_authenticated:
        context['user_dashboard'] = get_dashboard_for_user(request.user)
        context['user_menu'] = get_menu_for_user(request.user)
        context['user_role'] = get_user_role(request.user)
        context['user_roles'] = get_all_user_roles(request.user)
    
    return context
