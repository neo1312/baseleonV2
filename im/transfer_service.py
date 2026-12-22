"""Inter-instance product transfer helpers.

Source instance -> HTTP API on target instance.
Matching is done by exact barcode; product names must share at least one word.
"""
import json
import logging
import re
import unicodedata
import urllib.error
import urllib.request
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from im.models import (
    InventoryUnit,
    Product,
    StoreProfile,
    TransferOrder,
    TransferOrderItem,
)

logger = logging.getLogger(__name__)

STOPWORDS = {
    'de', 'la', 'el', 'los', 'las', 'y', 'con', 'para', 'por', 'un', 'una',
    'del', 'al', 'en', 'e', 'o', 'the', 'and', 'for', 'with',
}


class TransferError(Exception):
    """Raised when a transfer cannot be completed."""


def normalize_name_tokens(name):
    text = unicodedata.normalize('NFKD', str(name or ''))
    text = text.encode('ascii', 'ignore').decode('ascii').lower()
    tokens = re.findall(r'[a-z0-9]+', text)
    return {t for t in tokens if len(t) >= 2 and t not in STOPWORDS}


def names_match(source_name, target_name):
    """Name matches when they share at least one meaningful word."""
    src_tokens = normalize_name_tokens(source_name)
    tgt_tokens = normalize_name_tokens(target_name)
    if not src_tokens or not tgt_tokens:
        return (str(source_name or '').strip().lower()
                == str(target_name or '').strip().lower() and bool(source_name or target_name))
    return bool(src_tokens & tgt_tokens)


def store_profile_dict():
    """Return this instance's store profile (DB config with env fallbacks)."""
    profile = StoreProfile.load()
    fallback_id = getattr(settings, 'INSTANCE_ID', '') or ''
    fallback_name = getattr(settings, 'STORE_NAME', '') or ''
    store_id = (profile.store_id or fallback_id or profile.name or 'instance').strip()
    name = (profile.name or fallback_name or store_id).strip()
    return {
        'id': store_id[:100],
        'name': name[:200],
        'address': (profile.address or '').strip()[:300],
        'admin_name': (profile.admin_name or '').strip()[:200],
        'phone': (profile.phone or '').strip()[:100],
    }


def sanitize_profile(raw, fallback_id='', fallback_name=''):
    raw = raw if isinstance(raw, dict) else {}
    store_id = str(raw.get('id') or raw.get('store_id') or fallback_id or 'unknown')[:100]
    name = str(raw.get('name') or fallback_name or store_id)[:200]
    return {
        'id': store_id,
        'name': name,
        'address': str(raw.get('address') or '')[:300],
        'admin_name': str(raw.get('admin_name') or '')[:200],
        'phone': str(raw.get('phone') or '')[:100],
    }


def instance_identity():
    profile = store_profile_dict()
    return profile['id'], profile['name']


def _clean_line(raw):
    raw = raw if isinstance(raw, dict) else {}
    barcode = str(raw.get('barcode') or '').strip()
    name = str(raw.get('name') or '').strip()
    try:
        quantity = int(raw.get('quantity'))
    except (TypeError, ValueError):
        quantity = 0
    try:
        cost = Decimal(str(raw.get('cost') if raw.get('cost') is not None else '0'))
    except (InvalidOperation, ValueError, TypeError):
        cost = Decimal('0')
    return {
        'barcode': barcode,
        'name': name,
        'quantity': quantity,
        'cost': cost,
        'has_iva': bool(raw.get('has_iva')),
    }


def _evaluate_line(item):
    """Validate one line against the local (target) database. Returns result dict."""
    barcode = item['barcode']
    name = item['name']
    quantity = item['quantity']
    cost = item['cost']
    result = {
        'barcode': barcode,
        'name': name,
        'target_product_name': '',
        'quantity': quantity,
        'cost': cost,
        'status': 'skipped',
        'reason': '',
        'product': None,
    }
    if quantity <= 0:
        result['reason'] = 'Invalid quantity'
        return result
    if not barcode:
        result['reason'] = 'Missing barcode'
        return result
    product = Product.objects.filter(barcode=barcode).first()
    if product is None:
        result['reason'] = 'Product not found on target'
        return result
    result['product'] = product
    result['target_product_name'] = product.name or ''
    if not names_match(name, product.name):
        result['reason'] = f'Name conflict: target has "{product.name}"'
        return result
    result['status'] = 'accepted'
    return result


def _serialize_line(result):
    cost = result['cost'] or Decimal('0')
    quantity = result['quantity'] if result['quantity'] > 0 else 0
    return {
        'barcode': result['barcode'],
        'name': result['name'],
        'target_product_name': result.get('target_product_name', ''),
        'quantity': quantity,
        'cost': float(cost),
        'status': result['status'],
        'reason': result['reason'],
        'line_total': float((cost * quantity).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
    }


def preflight_transfer(payload):
    """Validate items against the local database without changing anything."""
    local_profile = store_profile_dict()
    local_id, local_name = local_profile['id'], local_profile['name']
    items = payload.get('items') if isinstance(payload, dict) else None
    if not isinstance(items, list) or not items:
        raise TransferError('No items received')
    lines = [_evaluate_line(_clean_line(raw)) for raw in items]
    serialized = [_serialize_line(line) for line in lines]
    accepted = sum(1 for line in serialized if line['status'] == 'accepted')
    return {
        'success': True,
        'instance_id': local_id,
        'instance_name': local_name,
        'profile': local_profile,
        'transfer_id': str(payload.get('transfer_id') or ''),
        'items': serialized,
        'accepted': accepted,
        'skipped': len(serialized) - accepted,
    }


def _next_tracking_number(product):
    max_num = 0
    tracking_ids = InventoryUnit.objects.filter(product=product).values_list('tracking_id', flat=True)
    for tid in tracking_ids:
        try:
            num = int(str(tid).split('-')[-1])
            if num > max_num:
                max_num = num
        except (ValueError, IndexError):
            pass
    return max_num + 1


def _create_ready_units(product, quantity, cost, order_item, has_iva):
    next_num = _next_tracking_number(product)
    now = timezone.localtime(timezone.now())
    created = []
    for i in range(quantity):
        unit = InventoryUnit.objects.create(
            tracking_id=f'{product.id}-{next_num + i}',
            product=product,
            status='ready_to_sale',
            ordered_date=now,
            received_date=now,
            ready_date=now,
            purchase_cost=cost,
            received_cost=cost,
            purchase_with_iva=bool(has_iva),
            transfer_item=order_item,
        )
        created.append(unit)
    return created


@transaction.atomic
def apply_incoming_transfer(payload):
    """Apply a transfer on the target instance (idempotent by transfer UUID)."""
    local_profile = store_profile_dict()
    local_id, local_name = local_profile['id'], local_profile['name']
    if not isinstance(payload, dict):
        raise TransferError('Invalid payload')

    try:
        transfer_uuid = uuid.UUID(str(payload.get('transfer_id') or ''))
    except (ValueError, AttributeError, TypeError):
        raise TransferError('Invalid or missing transfer_id')

    existing = TransferOrder.objects.filter(uuid=transfer_uuid, direction='incoming').first()
    if existing is not None:
        return {
            'success': True,
            'duplicate': True,
            'instance_id': local_id,
            'instance_name': local_name,
            'profile': local_profile,
            'transfer_id': str(transfer_uuid),
            'order_id': existing.id,
            'report': existing.report,
        }

    raw_items = payload.get('items')
    if not isinstance(raw_items, list) or not raw_items:
        raise TransferError('No items received')

    source_instance = str(payload.get('source_instance') or 'unknown')[:100]
    source_name = str(payload.get('source_name') or source_instance)[:200]
    source_profile = sanitize_profile(
        payload.get('source_profile'), source_instance, source_name
    )
    source_instance = source_profile['id']
    source_name = source_profile['name']
    created_by = str(payload.get('created_by') or '')[:150]

    order = TransferOrder.objects.create(
        uuid=transfer_uuid,
        direction='incoming',
        status='completed',
        source_instance=source_instance,
        source_name=source_name,
        target_instance=local_id,
        target_name=local_name,
        created_by=created_by,
    )

    report_lines = []
    transferred_lines = 0
    transferred_units = 0
    total_cost = Decimal('0')

    for raw in raw_items:
        item = _clean_line(raw)
        quantity = item['quantity'] if item['quantity'] > 0 else 0
        barcode = item['barcode']
        product = None
        reason = ''
        status = 'skipped'

        if item['quantity'] <= 0:
            reason = 'Invalid quantity'
        elif not barcode:
            reason = 'Missing barcode'
        else:
            product = Product.objects.select_for_update().filter(barcode=barcode).first()
            if product is None:
                reason = 'Product not found on target'
            elif not names_match(item['name'], product.name):
                reason = f'Name conflict: target has "{product.name}"'
            else:
                status = 'transferred'

        order_item = TransferOrderItem.objects.create(
            order=order,
            barcode=barcode,
            product=product,
            product_name=item['name'],
            target_product_name=(product.name if product else ''),
            quantity=quantity,
            cost=item['cost'],
            status=status,
            reason=reason,
        )

        if status == 'transferred':
            now = timezone.localtime(timezone.now())
            # Update ONLY cost, active and last_updated on the target product.
            Product.objects.filter(pk=product.pk).update(
                costo=item['cost'],
                active=True,
                last_updated=now,
            )
            _create_ready_units(product, quantity, item['cost'], order_item, item['has_iva'])
            transferred_lines += 1
            transferred_units += quantity
            line_total = (item['cost'] * quantity).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            total_cost += line_total
            report_lines.append({
                'barcode': barcode,
                'name': item['name'],
                'target_product_name': product.name or '',
                'quantity': quantity,
                'cost': float(item['cost']),
                'status': 'transferred',
                'reason': '',
                'line_total': float(line_total),
            })
        else:
            report_lines.append({
                'barcode': barcode,
                'name': item['name'],
                'target_product_name': (product.name if product else ''),
                'quantity': quantity,
                'cost': float(item['cost']),
                'status': 'skipped',
                'reason': reason,
                'line_total': 0.0,
            })

    total_cost = total_cost.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    now_iso = timezone.localtime(timezone.now()).isoformat()
    report = {
        'transfer_id': str(transfer_uuid),
        'source_instance': source_instance,
        'source_name': source_name,
        'target_instance': local_id,
        'target_name': local_name,
        'source_profile': source_profile,
        'target_profile': local_profile,
        'date': now_iso,
        'lines': report_lines,
        'transferred_lines': transferred_lines,
        'transferred_units': transferred_units,
        'skipped_lines': len(report_lines) - transferred_lines,
        'total_cost': float(total_cost),
        'local_order_id': order.id,
        'target_order_id': order.id,
    }

    order.total_items = transferred_lines
    order.total_units = transferred_units
    order.total_cost = total_cost
    order.report = report
    order.save(update_fields=['total_items', 'total_units', 'total_cost', 'report'])

    return {
        'success': True,
        'duplicate': False,
        'instance_id': local_id,
        'instance_name': local_name,
        'profile': local_profile,
        'transfer_id': str(transfer_uuid),
        'order_id': order.id,
        'report': report,
    }


def _post_peer(path, payload):
    base = (getattr(settings, 'PEER_TRANSFER_URL', '') or '').rstrip('/')
    if not base:
        raise TransferError('PEER_TRANSFER_URL is not configured for this instance')
    token = getattr(settings, 'TRANSFER_API_TOKEN', '') or ''
    if not token:
        raise TransferError('TRANSFER_API_TOKEN is not configured for this instance')
    timeout = int(getattr(settings, 'TRANSFER_HTTP_TIMEOUT', 30) or 30)
    body = json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(
        f'{base}{path}',
        data=body,
        headers={
            'Content-Type': 'application/json',
            'X-Transfer-Token': token,
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode('utf-8')
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = ''
        try:
            raw = exc.read().decode('utf-8')
            parsed = json.loads(raw)
            detail = parsed.get('error') or raw
        except Exception:
            detail = str(exc)
        raise TransferError(f'Peer returned HTTP {exc.code}: {detail}')
    except urllib.error.URLError as exc:
        raise TransferError(f'Could not reach peer instance: {exc.reason}')
    except Exception as exc:
        raise TransferError(f'Could not reach peer instance: {exc}')


def fetch_peer_profile():
    """Ask the peer instance for its store profile."""
    response = _post_peer('/im/api/transfer/info/', {})
    if not response.get('success'):
        raise TransferError(response.get('error') or 'Peer info failed')
    return sanitize_profile(
        response.get('profile'),
        response.get('instance_id') or '',
        response.get('instance_name') or '',
    )


@transaction.atomic
def execute_outgoing_transfer(user, client, item_data_list, payment_method='cash',
                              wallet_discount=Decimal('0'), has_client_id=False):
    """Run a transfer from this instance to the peer and record local sale + order."""
    from crm.models import Sale, saleItem

    if not item_data_list:
        raise TransferError('No items in cart')

    resolved = []
    for raw in item_data_list:
        product = Product.objects.get(id=raw['product_id'])
        quantity = int(raw.get('quantity') or 0)
        if quantity <= 0:
            raise ValueError(f'Invalid quantity for {product.compose_name}')
        available = product.stock_ready_to_sale
        if available < quantity:
            raise ValueError(f'Insufficient stock for {product.compose_name}')
        resolved.append((product, quantity))

    local_profile = store_profile_dict()
    source_instance, source_name = local_profile['id'], local_profile['name']
    transfer_uuid = uuid.uuid4()
    payload_items = [{
        'barcode': product.barcode,
        'name': product.name,
        'quantity': quantity,
        'cost': str(product.costo if product.costo is not None else '0'),
        'has_iva': bool(product.tiene_iva),
    } for product, quantity in resolved]
    payload = {
        'transfer_id': str(transfer_uuid),
        'source_instance': source_instance,
        'source_name': source_name,
        'source_profile': local_profile,
        'created_by': str(user) if user is not None else '',
        'items': payload_items,
    }

    preflight = _post_peer('/im/api/transfer/preflight/', payload)
    if not preflight.get('success'):
        raise TransferError(preflight.get('error') or 'Peer preflight failed')

    received = _post_peer('/im/api/transfer/receive/', payload)
    if not received.get('success'):
        raise TransferError(received.get('error') or 'Peer transfer failed')

    report = received.get('report') or {}
    report_lines = report.get('lines') or []
    if len(report_lines) != len(resolved):
        raise TransferError('Peer returned an unexpected transfer report')
    target_profile = sanitize_profile(
        received.get('profile') or report.get('target_profile'),
        received.get('instance_id') or report.get('target_instance') or 'peer',
        received.get('instance_name') or report.get('target_name') or '',
    )

    transferred = []
    line_results = []
    for (product, quantity), line in zip(resolved, report_lines):
        status = line.get('status')
        if status not in ('transferred', 'skipped'):
            status = 'skipped'
        line_result = {
            'barcode': product.barcode,
            'name': product.name,
            'target_product_name': line.get('target_product_name') or '',
            'quantity': quantity,
            'cost': float(product.costo or 0),
            'status': status,
            'reason': line.get('reason') or ('' if status == 'transferred' else 'Rejected by target'),
            'line_total': float(line.get('line_total') or 0),
        }
        line_results.append(line_result)
        if status == 'transferred':
            transferred.append((product, quantity))

    sale = None
    total_amount = Decimal('0')
    total_quantity = 0
    if transferred:
        sale = Sale.objects.create(
            client=client,
            payment_method=payment_method,
            tipo='transfer',
            date_created=timezone.now(),
            status='completed',
        )
        for product, quantity in transferred:
            price = Decimal(str(product.costo or 0))
            saleItem.objects.create(
                sale=sale,
                product=product,
                quantity=quantity,
                price=price,
                sat=product.sat,
            )
            total_amount += price * quantity
            total_quantity += quantity
        if wallet_discount and wallet_discount > 0 and has_client_id and client is not None:
            if hasattr(client, 'monedero'):
                client.monedero = Decimal(str(client.monedero or 0)) - wallet_discount
                client.save()
            total_amount -= wallet_discount
        sale.total_items = total_quantity
        sale.total_amount = total_amount
        sale.save()

    total_cost = sum(
        (Decimal(str(product.costo or 0)) * quantity for product, quantity in transferred),
        Decimal('0'),
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    order = TransferOrder.objects.create(
        uuid=transfer_uuid,
        direction='outgoing',
        status='completed',
        source_instance=source_instance,
        source_name=source_name,
        target_instance=target_profile['id'],
        target_name=target_profile['name'],
        created_by=str(user) if user is not None else '',
        sale=sale,
        total_items=len(transferred),
        total_units=total_quantity,
        total_cost=total_cost,
        report=report,
    )
    for (product, quantity), line in zip(resolved, line_results):
        TransferOrderItem.objects.create(
            order=order,
            barcode=product.barcode,
            product=product,
            product_name=product.name,
            target_product_name=line.get('target_product_name') or '',
            quantity=quantity,
            cost=product.costo or Decimal('0'),
            status=line['status'],
            reason=line['reason'],
        )

    # Keep the source report consistent with what was actually transferred locally.
    final_report = dict(report)
    final_report['lines'] = line_results
    final_report['source_instance'] = source_instance
    final_report['source_name'] = source_name
    final_report['target_instance'] = target_profile['id']
    final_report['target_name'] = target_profile['name']
    final_report['source_profile'] = local_profile
    final_report['target_profile'] = target_profile
    final_report['transferred_lines'] = len(transferred)
    final_report['transferred_units'] = total_quantity
    final_report['skipped_lines'] = len(line_results) - len(transferred)
    final_report['total_cost'] = float(total_cost)
    final_report['local_order_id'] = order.id
    final_report['sale_id'] = sale.id if sale else None
    final_report['target_order_id'] = received.get('order_id')
    order.report = final_report
    order.save(update_fields=['report'])

    return {
        'success': True,
        'sale_id': sale.id if sale else None,
        'transfer_order_id': order.id,
        'transfer_report': final_report,
        'total': float(sale.total_amount) if sale else 0.0,
        'message': f'Transferencia completada: {len(transferred)} linea(s)',
    }
