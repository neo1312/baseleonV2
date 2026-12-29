from django.shortcuts import render, redirect
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.utils import timezone
from django.db.models import F
from django.http import HttpResponseBadRequest
from crm.utils import (
    get_dashboard_for_user,
    get_menu_for_user,
    get_most_used_cards,
    get_remaining_dashboard_sections,
    get_allowed_card_urls,
)
from crm.models import UserCardAccess

def home(request):
    """Home page - main dashboard"""
    if not request.user.is_authenticated:
        return redirect('/login/')
    
    dashboard = get_dashboard_for_user(request.user)
    menu = get_menu_for_user(request.user)
    most_used_cards = get_most_used_cards(request.user, limit=8)
    remaining_sections = get_remaining_dashboard_sections(request.user, most_used_cards)
    remaining_cards_count = sum(len(section['items']) for section in remaining_sections)

    context = {
        'dashboard': dashboard,
        'menu': menu,
        'most_used_cards': most_used_cards,
        'remaining_sections': remaining_sections,
        'remaining_cards_count': remaining_cards_count,
    }
    return render(request, 'index.html', context)


@login_required(login_url='/login/')
def dashboard_card_open(request):
    """Record a dashboard card click and redirect to its destination."""
    target = (request.GET.get('url') or '').strip()
    if not target or target not in get_allowed_card_urls(request.user):
        return HttpResponseBadRequest('Tarjeta no válida')

    access, _ = UserCardAccess.objects.get_or_create(
        user=request.user, card_url=target
    )
    UserCardAccess.objects.filter(pk=access.pk).update(
        access_count=F('access_count') + 1,
        last_accessed=timezone.now(),
    )
    return redirect(target)

@csrf_exempt
def user_login(request):
    """User login page"""
    if request.user.is_authenticated:
        return redirect('/')
    
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            # Single-session enforcement: expire all other sessions for this user
            for session in Session.objects.filter(expire_date__gte=timezone.now()):
                try:
                    data = session.get_decoded()
                    if data.get('_auth_user_id') == str(user.id):
                        session.expire_date = timezone.now()
                        session.save()
                except Exception:
                    pass
            login(request, user)
            next_url = request.GET.get('next', '/')
            return redirect(next_url)
        else:
            error = 'Usuario o contraseña incorrectos'
            return render(request, 'login.html', {'error': error})
    
    return render(request, 'login.html', {})

@csrf_exempt
def user_logout(request):
    """User logout"""
    logout(request)
    return redirect('/login/')
