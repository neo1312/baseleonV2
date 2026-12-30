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
from urllib.parse import urlparse

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from im.models import (
    InventoryUnit,
    PeerInstance,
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
        'iva_enabled': bool(profile.iva_enabled),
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


def get_peer_entries():
    """Configured peer instances, falling back to the env PEER_TRANSFER_URL."""
    rows = list(PeerInstance.objects.filter(enabled=True).order_by('store_id'))
    if rows:
        return [{
            'store_id': row.store_id,
            'name': row.name or '',
            'base_url': (row.base_url or '').rstrip('/'),
        } for row in rows if row.base_url]
    env_url = (getattr(settings, 'PEER_TRANSFER_URL', '') or '').rstrip('/')
    if not env_url:
        return []
    host = urlparse(env_url).hostname or 'peer'
    return [{'store_id': host, 'name': '', 'base_url': env_url}]


def get_peer_entry(store_id=None):
    peers = get_peer_entries()
    if not peers:
        return None
    if store_id:
        for peer in peers:
            if peer['store_id'] == store_id:
                return peer
        return None
    return peers[0]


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
        result['reason'] = 'Cantidad inválida'
        return result
    if not barcode:
        result['reason'] = 'Falta el código de barras'
        return result
    product = Product.objects.filter(barcode=barcode).first()
    if product is None:
        result['reason'] = 'Producto no encontrado en el destino'
        return result
    result['product'] = product
    result['target_product_name'] = product.name or ''
    if not names_match(name, product.name):
        result['reason'] = f'Conflicto de nombre: el destino tiene "{product.name}"'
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
        raise TransferError('No se recibieron productos')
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
    # tracking_id is globally unique, and legacy PO-created units can use the
    # same "<id>-<n>" prefix for a different product. Scan by prefix across
    # all units instead of just this product's units.
    tracking_ids = InventoryUnit.objects.filter(
        tracking_id__startswith=f'{product.id}-'
    ).values_list('tracking_id', flat=True)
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
        raise TransferError('Datos inválidos')

    try:
        transfer_uuid = uuid.UUID(str(payload.get('transfer_id') or ''))
    except (ValueError, AttributeError, TypeError):
        raise TransferError('transfer_id inválido o faltante')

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
        raise TransferError('No se recibieron productos')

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
            reason = 'Cantidad inválida'
        elif not barcode:
            reason = 'Falta el código de barras'
        else:
            product = Product.objects.select_for_update(of=('self',)).filter(barcode=barcode).first()
            if product is None:
                reason = 'Producto no encontrado en el destino'
            elif not names_match(item['name'], product.name):
                reason = f'Conflicto de nombre: el destino tiene "{product.name}"'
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


def _post_peer(path, payload, base_url=None, timeout_override=None):
    base = (base_url or getattr(settings, 'PEER_TRANSFER_URL', '') or '').rstrip('/')
    if not base:
        raise TransferError('PEER_TRANSFER_URL no está configurado para esta instancia')
    token = getattr(settings, 'TRANSFER_API_TOKEN', '') or ''
    if not token:
        raise TransferError('TRANSFER_API_TOKEN no está configurado para esta instancia')
    timeout = timeout_override or int(getattr(settings, 'TRANSFER_HTTP_TIMEOUT', 30) or 30)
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
        raise TransferError(f'La instancia remota respondió HTTP {exc.code}: {detail}')
    except urllib.error.URLError as exc:
        raise TransferError(f'No se pudo conectar con la instancia remota: {exc.reason}')
    except Exception as exc:
        raise TransferError(f'No se pudo conectar con la instancia remota: {exc}')


def fetch_peer_profile(base_url=None, store_id=None):
    """Ask a peer instance for its store profile."""
    if base_url is None:
        entry = get_peer_entry(store_id)
        if entry is None:
            raise TransferError('La instancia remota no está configurada')
        base_url = entry['base_url']
    response = _post_peer('/im/api/transfer/info/', {}, base_url=base_url, timeout_override=4)
    if not response.get('success'):
        raise TransferError(response.get('error') or 'No se pudo obtener la información de la instancia remota')
    return sanitize_profile(
        response.get('profile'),
        response.get('instance_id') or '',
        response.get('instance_name') or '',
    )


def list_store_options():
    """Local store plus all reachable peers, for dynamic source/target selectors."""
    local = store_profile_dict()
    options = [{
        'id': local['id'],
        'name': local['name'],
        'address': local['address'],
        'admin_name': local['admin_name'],
        'phone': local['phone'],
        'is_local': True,
        'reachable': True,
        'error': '',
    }]
    for peer in get_peer_entries():
        if peer['store_id'] == local['id']:
            continue
        entry = {
            'id': peer['store_id'],
            'name': peer['name'] or peer['store_id'],
            'address': '',
            'admin_name': '',
            'phone': '',
            'is_local': False,
            'reachable': False,
            'error': '',
        }
        try:
            remote = fetch_peer_profile(base_url=peer['base_url'])
            entry['name'] = remote['name'] or entry['name']
            entry['address'] = remote['address']
            entry['admin_name'] = remote['admin_name']
            entry['phone'] = remote['phone']
            entry['reachable'] = True
            entry['peer_profile_id'] = remote['id']
        except TransferError as exc:
            entry['error'] = str(exc)
        options.append(entry)
    return options


def _resolve_target_entry(target_instance_id=None, target_base_url=None):
    local_id, _ = instance_identity()
    if target_instance_id and target_instance_id == local_id:
        raise TransferError('Las instancias de origen y destino deben ser diferentes')
    if target_instance_id:
        entry = get_peer_entry(target_instance_id)
        if entry is None:
            raise TransferError(f'La instancia destino "{target_instance_id}" no está configurada')
        base_url = (target_base_url or entry['base_url'] or '').rstrip('/')
        if not base_url:
            raise TransferError(f'La instancia destino "{target_instance_id}" no tiene URL base')
        return target_instance_id, base_url
    if target_base_url:
        return '', target_base_url.rstrip('/')
    entry = get_peer_entry(None)
    if entry is None:
        raise TransferError('PEER_TRANSFER_URL no está configurado para esta instancia')
    return entry['store_id'], entry['base_url']


@transaction.atomic
def execute_outgoing_transfer(user, client, item_data_list, payment_method='cash',
                              wallet_discount=Decimal('0'), has_client_id=False,
                              target_instance_id=None, target_base_url=None):
    """Run a transfer from this instance to the peer and record local sale + order."""
    from crm.models import Sale, saleItem

    if not item_data_list:
        raise TransferError('No hay productos en el carrito')

    resolved = []
    for raw in item_data_list:
        product = Product.objects.get(id=raw['product_id'])
        quantity = int(raw.get('quantity') or 0)
        if quantity <= 0:
            raise ValueError(f'Cantidad inválida para {product.compose_name}')
        available = product.stock_ready_to_sale
        if available < quantity:
            raise ValueError(f'Existencias insuficientes para {product.compose_name}')
        resolved.append((product, quantity))

    local_profile = store_profile_dict()
    source_instance, source_name = local_profile['id'], local_profile['name']
    target_id, target_base = _resolve_target_entry(target_instance_id, target_base_url)
    if target_id and target_id == source_instance:
        raise TransferError('Las instancias de origen y destino deben ser diferentes')
    transfer_uuid = uuid.uuid4()
    payload_items = [{
        'barcode': product.barcode,
        'name': product.name,
        'quantity': quantity,
        'cost': str(product.costo if product.costo is not None else '0'),
        'has_iva': bool(product.tiene_iva) and bool(local_profile.get('iva_enabled', True)),
    } for product, quantity in resolved]
    payload = {
        'transfer_id': str(transfer_uuid),
        'source_instance': source_instance,
        'source_name': source_name,
        'source_profile': local_profile,
        'created_by': str(user) if user is not None else '',
        'items': payload_items,
    }

    preflight = _post_peer('/im/api/transfer/preflight/', payload, base_url=target_base)
    if not preflight.get('success'):
        raise TransferError(preflight.get('error') or 'Falló la verificación previa en la instancia remota')
    preview_profile = sanitize_profile(
        preflight.get('profile'),
        preflight.get('instance_id') or target_id or '',
        preflight.get('instance_name') or '',
    )
    if target_id and preview_profile['id'] and preview_profile['id'] != target_id:
        raise TransferError(
            f'Destino no coincide: se eligió "{target_id}" pero la instancia remota reporta "{preview_profile["id"]}"'
        )

    received = _post_peer('/im/api/transfer/receive/', payload, base_url=target_base)
    if not received.get('success'):
        raise TransferError(received.get('error') or 'Falló la transferencia en la instancia remota')

    report = received.get('report') or {}
    report_lines = report.get('lines') or []
    if len(report_lines) != len(resolved):
        raise TransferError('La instancia remota devolvió un reporte de transferencia inesperado')
    target_profile = sanitize_profile(
        received.get('profile') or report.get('target_profile') or preview_profile,
        received.get('instance_id') or preview_profile['id'] or 'peer',
        received.get('instance_name') or preview_profile['name'] or '',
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
            'reason': line.get('reason') or ('' if status == 'transferred' else 'Rechazado por el destino'),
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
        'message': f'Transferencia completada: {len(transferred)} línea(s)',
    }


def _serialize_catalog_product(product, stock):
    try:
        price = float(product.priceLista)
    except Exception:
        price = 0.0
    try:
        price_mayoreo = float(product.priceMayoreo)
    except Exception:
        price_mayoreo = 0.0
    granel_price = product.priceListaGranel if product.priceListaGranel != 'N/A' else None
    return {
        'id': product.id,
        'barcode': product.barcode,
        'clave': product.clave or '',
        'name': product.name,
        'brand': product.brand.name if product.brand else '',
        'compose_name': product.compose_name,
        'price': price,
        'price_mayoreo': price_mayoreo,
        'price_cost': float(product.costo or 0),
        'price_granel': float(granel_price) if granel_price is not None else None,
        'stock': stock,
        'granel': product.granel,
        'Granel_Item': product.Granel_Item,
        'minimo': product.minimo,
        'despiece_config_id': None,
        'despiece_source_name': None,
        'despiece_source_id': None,
        'despiece_source_stock': None,
        'despiece_units_per': None,
    }


def _catalog_queryset():
    return Product.objects.filter(active=True).select_related('brand').annotate(
        stock_annot=Count('inventory_units', filter=Q(inventory_units__status='ready_to_sale'))
    )


def catalog_products():
    """Remote product catalog for the POS transfer search screen."""
    return [_serialize_catalog_product(p, p.stock_annot) for p in _catalog_queryset()]


def catalog_search(query):
    query = str(query or '').strip()
    if not query:
        return []
    norm_words = [w for w in re.split(r'[^a-z0-9]+',
                 unicodedata.normalize('NFKD', query).encode('ascii', 'ignore').decode('ascii').lower()) if w]
    if len(norm_words) <= 1:
        qs = _catalog_queryset().filter(
            Q(barcode__iexact=query) | Q(clave__iexact=query)
        )[:20]
        return [_serialize_catalog_product(p, p.stock_annot) for p in qs]
    scored = []
    for p in _catalog_queryset():
        tokens = re.split(r'[^a-z0-9]+',
                           unicodedata.normalize('NFKD', p.compose_name or p.name or '')
                           .encode('ascii', 'ignore').decode('ascii').lower())
        tokens = [t for t in tokens if t]
        total = 0
        ok = True
        for word in norm_words:
            best = 0
            for tok in tokens:
                if tok == word:
                    best = 3
                    break
                if tok.startswith(word):
                    if best < 2:
                        best = 2
                elif best == 0 and word in tok:
                    best = 1
            if best == 0:
                ok = False
                break
            total += best
        if ok:
            scored.append((total, p.stock_annot, p.id, p))
    scored.sort(key=lambda x: (0 if x[1] > 0 else 1, -x[0], -x[1], x[2]))
    return [_serialize_catalog_product(p, stock) for _, stock, _, p in scored[:50]]


def catalog_stock():
    return dict(_catalog_queryset().values_list('id', 'stock_annot'))


def catalog_product_by_barcode(barcode):
    barcode = str(barcode or '').strip()
    if not barcode:
        return None
    product = Product.objects.filter(barcode=barcode).select_related('brand').first()
    if product is None:
        return None
    return _serialize_catalog_product(product, product.stock_ready_to_sale)


@transaction.atomic
def apply_initiated_transfer(payload):
    """API handler: another instance asked this instance (source) to transfer to a target."""
    if not isinstance(payload, dict):
        raise TransferError('Datos inválidos')
    target_id = str(payload.get('target_instance') or '').strip()
    if not target_id:
        raise TransferError('target_instance es obligatorio')
    items = payload.get('items')
    if not isinstance(items, list) or not items:
        raise TransferError('No hay productos en el carrito')
    from crm.models import Client
    client, _ = Client.objects.get_or_create(
        name='mostrador',
        defaults={'phoneNumber': '0000', 'tipo': 'menudeo'},
    )
    actor = str(payload.get('created_by') or 'remote-transfer')
    return execute_outgoing_transfer(
        actor,
        client,
        items,
        payment_method='cash',
        target_instance_id=target_id,
    )


def peer_post(store_id, path, payload):
    """POST to a configured peer instance by store ID."""
    entry = get_peer_entry(store_id)
    if entry is None:
        raise TransferError(f'La instancia "{store_id}" no está configurada')
    return _post_peer(path, payload, base_url=entry['base_url'])


def initiate_remote_transfer(source_id, target_id, items, actor=None):
    """Call the source instance and ask it to run an outgoing transfer to target_id."""
    entry = get_peer_entry(source_id)
    if entry is None:
        raise TransferError(f'La instancia de origen "{source_id}" no está configurada')
    payload = {
        'target_instance': target_id,
        'created_by': str(actor) if actor is not None else '',
        'items': [{
            'product_id': item.get('product_id'),
            'quantity': item.get('quantity'),
        } for item in items],
    }
    response = _post_peer('/im/api/transfer/initiate/', payload, base_url=entry['base_url'])
    if not response.get('success'):
        raise TransferError(response.get('error') or 'Falló la transferencia en la instancia de origen')
    return response
