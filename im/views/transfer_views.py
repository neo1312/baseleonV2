"""Token-protected API endpoints for inter-instance product transfers."""
import hmac
import json
import logging

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from im.transfer_service import (
    TransferError,
    apply_incoming_transfer,
    preflight_transfer,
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
def transfer_preflight_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Invalid transfer token'}, status=401)
    data = _parse_json_body(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON body'}, status=400)
    try:
        return JsonResponse(preflight_transfer(data))
    except TransferError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except Exception:
        logger.exception('Transfer preflight failed')
        return JsonResponse({'error': 'Internal server error'}, status=500)


@csrf_exempt
def transfer_receive_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    if not _token_ok(request):
        return JsonResponse({'error': 'Invalid transfer token'}, status=401)
    data = _parse_json_body(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON body'}, status=400)
    try:
        return JsonResponse(apply_incoming_transfer(data))
    except TransferError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except Exception:
        logger.exception('Transfer receive failed')
        return JsonResponse({'error': 'Internal server error'}, status=500)
