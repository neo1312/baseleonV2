"""Token-protected API endpoints for inter-instance product transfers."""
import hmac
import json
import logging

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import csrf_exempt

from im.models import TransferOrder
from im.transfer_service import (
    TransferError,
    apply_incoming_transfer,
    apply_initiated_transfer,
    catalog_product_by_barcode,
    catalog_products,
    catalog_search,
    catalog_stock,
    preflight_transfer,
    store_profile_dict,
)

logger = logging.getLogger(__name__)


def _token_ok(request):
    expected = getattr(settings, 'TRANSFER_API_TOKEN', '') or ''
    if not expected:
        return False
    provided = request.META.get('HTTP_X_TRANSFER_TOKEN', '') or ''
    return hmac.compare_digest(str(provided), str(expected))


def _parse_json_body(request):
    try:
        raw = request.body.decode('utf-8') if request.body else '{}'
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


@csrf_exempt
def transfer_info_api(request):
    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Token de transferencia inválido'}, status=401)
    profile = store_profile_dict()
    return JsonResponse({
        'success': True,
        'instance_id': profile['id'],
        'instance_name': profile['name'],
        'profile': profile,
    })


@csrf_exempt
def transfer_initiate_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Token de transferencia inválido'}, status=401)
    data = _parse_json_body(request)
    if data is None:
        return JsonResponse({'error': 'Cuerpo JSON inválido'}, status=400)
    try:
        return JsonResponse(apply_initiated_transfer(data))
    except TransferError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except Exception:
        logger.exception('Remote initiated transfer failed')
        return JsonResponse({'error': 'Error interno del servidor'}, status=500)


@csrf_exempt
def transfer_catalog_api(request):
    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Token de transferencia inválido'}, status=401)
    return JsonResponse(catalog_products(), safe=False)


@csrf_exempt
def transfer_stock_api(request):
    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Token de transferencia inválido'}, status=401)
    return JsonResponse(catalog_stock())


@csrf_exempt
def transfer_search_api(request):
    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Token de transferencia inválido'}, status=401)
    query = request.GET.get('q', '')
    if request.method == 'POST':
        data = _parse_json_body(request) or {}
        query = data.get('q', query)
    return JsonResponse(catalog_search(query), safe=False)


@csrf_exempt
def transfer_product_api(request):
    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Token de transferencia inválido'}, status=401)
    barcode = request.GET.get('barcode', '')
    if request.method == 'POST':
        data = _parse_json_body(request) or {}
        barcode = data.get('barcode', barcode)
    product = catalog_product_by_barcode(barcode)
    if product is None:
        return JsonResponse({'error': 'No encontrado'}, status=404)
    return JsonResponse(product)


@csrf_exempt
def transfer_preflight_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Token de transferencia inválido'}, status=401)
    data = _parse_json_body(request)
    if data is None:
        return JsonResponse({'error': 'Cuerpo JSON inválido'}, status=400)
    try:
        return JsonResponse(preflight_transfer(data))
    except TransferError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except Exception:
        logger.exception('Transfer preflight failed')
        return JsonResponse({'error': 'Error interno del servidor'}, status=500)


@csrf_exempt
def transfer_receive_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Token de transferencia inválido'}, status=401)
    data = _parse_json_body(request)
    if data is None:
        return JsonResponse({'error': 'Cuerpo JSON inválido'}, status=400)
    try:
        return JsonResponse(apply_incoming_transfer(data))
    except TransferError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except Exception:
        logger.exception('Transfer receive failed')
        return JsonResponse({'error': 'Error interno del servidor'}, status=500)


@login_required(login_url='/login/')
def transfer_ticket_page(request, order_id):
    """Printable transfer order ticket (header shows only store name + ID)."""
    order = get_object_or_404(TransferOrder, id=order_id)
    report = order.report or {}
    lines = report.get('lines') or []
    if not lines:
        lines = [{
            'barcode': item.barcode,
            'name': item.product_name,
            'target_product_name': item.target_product_name,
            'quantity': item.quantity,
            'cost': float(item.cost or 0),
            'status': item.status,
            'reason': item.reason,
            'line_total': float(item.line_total or 0),
        } for item in order.items.all()]
    local_profile = store_profile_dict()
    source_profile = report.get('source_profile') or {
        'id': order.source_instance,
        'name': order.source_name,
        'address': '',
        'admin_name': '',
        'phone': '',
    }
    target_profile = report.get('target_profile') or {
        'id': order.target_instance,
        'name': order.target_name,
        'address': '',
        'admin_name': '',
        'phone': '',
    }
    return render(request, 'transfer/ticket.html', {
        'order': order,
        'lines': lines,
        'local_profile': local_profile,
        'source_profile': source_profile,
        'target_profile': target_profile,
        'report': report,
        'auto_print': request.GET.get('print') == '1',
    })
