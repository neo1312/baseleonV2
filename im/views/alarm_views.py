from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from django.db.models import Count, Exists, OuterRef, Value, IntegerField

from datetime import date, timedelta
from decimal import Decimal, DecimalException

from im.models import AlarmConfig, Alarm, Product, InventoryAudit, InventoryUnit
from crm.decorators import role_required


@require_http_methods(["GET"])
@role_required('Admin', 'Manager')
def alarm_list(request):
    """List alarms — scans on every page load for fresh results"""
    check_alarms()

    alarm_type = request.GET.get('type', '')

    active_qs = Alarm.objects.filter(status='active').select_related('product', 'config')
    dismissed_qs = Alarm.objects.filter(status='skipped').select_related('product', 'config')

    if alarm_type:
        active_qs = active_qs.filter(config__alarm_type=alarm_type)
        dismissed_qs = dismissed_qs.filter(config__alarm_type=alarm_type)

    active_alarms = active_qs
    dismissed_alarms = dismissed_qs[:20]

    all_types = AlarmConfig.objects.filter(enabled=True).values_list('alarm_type', 'name')

    context = {
        'title': 'Alarmas',
        'active_alarms': active_alarms,
        'dismissed_alarms': dismissed_alarms,
        'configs': AlarmConfig.objects.filter(enabled=True),
        'all_types': all_types,
        'current_type': alarm_type,
    }
    return render(request, 'alarm/list.html', context)


@require_http_methods(["POST"])
@role_required('Admin', 'Manager')
def alarm_skip(request, alarm_id):
    """Skip this alarm permanently — user provides reason"""
    alarm = get_object_or_404(Alarm, id=alarm_id, status='active')
    reason = request.POST.get('reason', '').strip()
    if not reason:
        messages.error(request, 'Escribe un motivo para omitirla')
        return redirect('im:alarm_list')
    alarm.status = 'skipped'
    alarm.notes = reason
    alarm.resolved_at = timezone.now()
    alarm.resolved_by = str(request.user)
    alarm.save()
    product_name = alarm.product.compose_name if alarm.product else 'Sistema'
    messages.success(request, f'Alarma omitida para {product_name}')
    return redirect('im:alarm_list')


@require_http_methods(["POST"])
@role_required('Admin', 'Manager')
def alarm_skip_all(request):
    """Skip all active alarms with a reason"""
    reason = request.POST.get('reason', '').strip()
    if not reason:
        messages.error(request, 'Escribe un motivo para omitir todas las alarmas')
        return redirect('im:alarm_list')
    Alarm.objects.filter(status='active').update(
        status='skipped',
        notes=reason,
        resolved_at=timezone.now(),
        resolved_by=str(request.user),
    )
    messages.success(request, 'Todas las alarmas fueron omitidas')
    return redirect('im:alarm_list')


@require_http_methods(["POST"])
@role_required('Admin', 'Manager')
def alarm_delete(request, alarm_id):
    """Permanently delete a skipped alarm"""
    alarm = get_object_or_404(Alarm, id=alarm_id, status='skipped')
    alarm.delete()
    messages.success(request, 'Alarma eliminada permanentemente')
    return redirect('im:alarm_list')


@require_http_methods(["POST"])
@role_required('Admin', 'Manager')
def alarm_adjust(request, alarm_id):
    """Adjust margin or set manual price to resolve a low_margin alarm"""
    alarm = get_object_or_404(Alarm, id=alarm_id, status='active')
    if not alarm.product:
        messages.error(request, 'No se puede ajustar — esta alarma no tiene producto vinculado')
        return redirect('im:alarm_list')

    action = request.POST.get('action')
    product = alarm.product

    if action == 'set_margin':
        try:
            new_margin = float(request.POST.get('new_margin', 0))
            if new_margin < 0:
                raise ValueError
            product.margen = str(new_margin / 100)
            product.pricing_mode = 'margin'
            product.precio_manual = None
            product.save()
            alarm.status = 'resolved'
            alarm.resolved_at = timezone.now()
            alarm.resolved_by = str(request.user)
            alarm.save()
            messages.success(request, f'Margen de {product.compose_name} actualizado a {new_margin}%')
        except (ValueError, TypeError):
            messages.error(request, 'Margen inválido')

    elif action == 'set_price':
        try:
            new_price = Decimal(str(request.POST.get('new_price', 0)))
            if new_price <= 0:
                raise ValueError
            product.precio_manual = new_price
            product.pricing_mode = 'price'
            product.save()
            alarm.status = 'resolved'
            alarm.resolved_at = timezone.now()
            alarm.resolved_by = str(request.user)
            alarm.save()
            messages.success(request, f'Precio de {product.compose_name} definido en ${new_price:.2f}')
        except (ValueError, TypeError, DecimalException):
            messages.error(request, 'Precio inválido')

    elif action == 'set_promotion':
        product.on_promotion = True
        product.save()
        alarm.status = 'resolved'
        alarm.resolved_at = timezone.now()
        alarm.resolved_by = str(request.user)
        alarm.notes = 'Marcada como promoción'
        alarm.save()
        messages.success(request, f'{product.compose_name} marcado en promoción — alarma suprimida')

    else:
        messages.error(request, 'Acción inválida')

    return redirect('im:alarm_list')


@require_http_methods(["GET", "POST"])
@role_required('Admin')
def alarm_config(request):
    """Manage alarm configurations and thresholds"""
    configs = AlarmConfig.objects.all()

    if request.method == 'POST':
        action = request.POST.get('action')
        config_id = request.POST.get('config_id')
        config = get_object_or_404(AlarmConfig, id=config_id)

        if action == 'toggle':
            config.enabled = not config.enabled
            config.save()
            messages.success(request, f'{config.name} {"activada" if config.enabled else "desactivada"}')
        elif action == 'update_threshold':
            try:
                val = float(request.POST.get('threshold', 0))
                if val < 0:
                    raise ValueError
                config.threshold = val
                config.save()
                messages.success(request, f'Umbral de {config.name} actualizado a {val}%')
            except (ValueError, TypeError):
                messages.error(request, 'Umbral inválido')
        return redirect('im:alarm_config')

    context = {'title': 'Configuración de alarmas', 'configs': configs}
    return render(request, 'alarm/config.html', context)


DEFAULT_ALARM_CONFIGS = {
    'low_margin': {
        'name': 'Margen bajo',
        'threshold': 15.0,
    },
    'missing_random_audit': {
        'name': 'Auditoría aleatoria semanal',
        'threshold': 5.0,
    },
}


def _ensure_default_configs():
    """Create default AlarmConfig entries if they don't exist."""
    for alarm_type, defaults in DEFAULT_ALARM_CONFIGS.items():
        AlarmConfig.objects.get_or_create(
            alarm_type=alarm_type,
            defaults=defaults,
        )


def check_alarms():
    """Scan all products and update alarm state"""
    _ensure_default_configs()
    configs = AlarmConfig.objects.filter(enabled=True)

    for config in configs:
        if config.alarm_type == 'low_margin':
            _check_low_margin(config)
        elif config.alarm_type == 'missing_random_audit':
            _check_weekly_random_audit(config)


def _get_week_range():
    """Return (monday, friday) of current week."""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    friday = monday + timedelta(days=4)
    return monday, friday


def _check_weekly_random_audit(config):
    """Check if 5 random audits were completed this week (Mon-Fri).
    Show progress alarm; resolve when goal is met."""
    monday, friday = _get_week_range()

    # Clean up old-format daily alarms from previous system
    Alarm.objects.filter(
        config=config, status='active',
        notes__startswith='No random audit completed today',
    ).update(status='resolved', resolved_at=timezone.now(), resolved_by='system')
    Alarm.objects.filter(
        config=config, status='active',
        notes__startswith='Missing audit for',
    ).update(status='resolved', resolved_at=timezone.now(), resolved_by='system')

    count = InventoryAudit.objects.filter(
        audit_type__in=['random', 'random_custom'],
        status='completed',
        audit_date__gte=monday,
        audit_date__lte=friday,
    ).count()

    week_label = f"{monday.strftime('%b %d')} - {friday.strftime('%b %d, %Y')}"
    notes = f"Auditoría aleatoria semanal: {count}/5 completadas ({week_label})"

    if count >= 5:
        Alarm.objects.filter(config=config, status='active').update(
            status='resolved',
            resolved_at=timezone.now(),
            resolved_by='system',
        )
        return

    # If skipped this week, don't bother
    skipped_this_week = Alarm.objects.filter(
        config=config, status='skipped',
        created_at__date__gte=monday,
    ).exists()
    if skipped_this_week:
        return

    existing = Alarm.objects.filter(config=config, status='active').first()
    if existing:
        existing.current_value = count
        existing.threshold = 5
        existing.notes = notes
        existing.save()
    else:
        Alarm.objects.create(
            config=config,
            product=None,
            current_value=count,
            threshold=5,
            status='active',
            notes=notes,
        )


def _check_low_margin(config):
    """Low margin check — only active products with available stock.
    - Violating → create or update active alarm
    - Fixed → resolve active alarm
    - Skipped → never touch again
    """
    threshold = float(config.threshold)
    has_stock = Exists(
        InventoryUnit.objects.filter(product=OuterRef('pk'), status='ready_to_sale')
    )
    products = Product.objects.filter(
        active=True, on_promotion=False
    ).annotate(
        has_ready_stock=has_stock
    ).filter(has_ready_stock=True)
    violating_ids = set()

    for product in products:
        if product.on_promotion:
            continue
        try:
            margen_val = float(product.margen) * 100
            if margen_val < threshold:
                violating_ids.add(product.id)
                _ensure_active_alarm(config, product, margen_val)
        except (ValueError, TypeError):
            pass

    # Resolve active alarms for products now above threshold
    Alarm.objects.filter(
        config=config, status='active'
    ).exclude(product_id__in=violating_ids).update(
        status='resolved',
        resolved_at=timezone.now(),
        resolved_by='system',
    )


def _ensure_active_alarm(config, product, current_value):
    """Create active alarm if none exists. Never touch skipped ones."""
    existing = Alarm.objects.filter(
        config=config, product=product, status='active'
    ).first()

    if existing:
        existing.current_value = current_value
        existing.save()
        return

    # Don't create if already skipped
    skipped = Alarm.objects.filter(
        config=config, product=product, status='skipped'
    ).exists()
    if skipped:
        return

    Alarm.objects.create(
        config=config,
        product=product,
        current_value=current_value,
        threshold=config.threshold,
        status='active',
    )
