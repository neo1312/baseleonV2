import base64
import hmac
import json
import re
import time
import os
import unicodedata
from datetime import timedelta
from decimal import Decimal

from django.shortcuts import render
from django.http import JsonResponse, FileResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from django.contrib.sessions.models import Session
from django.conf import settings
from im.models import Product, DespieceConfig
from django.core.cache import cache
from django.db.models import Count, Q
from crm.models import Sale, saleItem, Client, Devolution, devolutionItem, Quote, quoteItem
from django.utils import timezone
from django.db import connection, transaction
from crm.decorators import role_required, user_has_role
from pos.models import PrintJob
from pos import printing
from im.transfer_service import (
    TransferError,
    execute_outgoing_transfer,
    fetch_peer_profile,
    initiate_remote_transfer,
    instance_identity,
    list_store_options,
    peer_post,
    store_profile_dict,
)


def _store_name():
    try:
        return store_profile_dict()['name']
    except Exception:
        return getattr(settings, 'STORE_NAME', 'Ferreteria Leon')


def _store_address():
    try:
        return store_profile_dict().get('address', '')
    except Exception:
        return ''

def _get_pos_context(request):
    """Shared helper to build POS context data."""
    all_products = list(Product.objects.filter(active=True)[:100])

    # Pre-load despiece configs keyed by destination product id
    despiece_map = {}
    for dc in DespieceConfig.objects.select_related('source_product').all():
        despiece_map[dc.destination_product_id] = dc

    # Include products with stock, granel items, or despiece-eligible (even at 0 stock)
    products = [
        p for p in all_products
        if p.stock_ready_to_sale > 0 or p.Granel_Item or p.id in despiece_map
    ]
    products.sort(key=lambda p: p.stock_ready_to_sale, reverse=True)
    clients = Client.objects.all()[:100]

    products_data = []
    for p in products:
        granel_price = p.priceListaGranel if p.priceListaGranel != 'N/A' else None
        available_stock = p.stock_ready_to_sale
        dc = despiece_map.get(p.id)
        despiece_source_stock = dc.source_product.stock_ready_to_sale if dc else None
        products_data.append({
            'id': p.id,
            'barcode': p.barcode,
            'name': p.name,
            'brand': p.brand.name if p.brand else '',
            'compose_name': p.compose_name,
            'price': float(p.priceLista),
            'price_mayoreo': float(p.priceMayoreo),
            'price_cost': float(p.costo or 0),
            'price_granel': float(granel_price) if granel_price else None,
            'stock': available_stock,
            'granel': p.granel,
            'Granel_Item': p.Granel_Item,
            'minimo': p.minimo,
            'despiece_config_id': dc.id if dc else None,
            'despiece_source_name': dc.source_product.compose_name if dc else None,
            'despiece_source_id': dc.source_product.id if dc else None,
            'despiece_source_stock': despiece_source_stock,
            'despiece_units_per': float(dc.units_per_source) if dc else None,
        })
    return {
        'products': products_data,
        'clients': clients,
        'session_key': request.session.session_key,
    }

def _get_despiece_map():
    """Cached mapping of destination product id -> DespieceConfig (60s TTL).
    Cache is optional: if it's unavailable (e.g. no cache table), rebuild per call."""
    try:
        dc_map = cache.get('pos_despiece_map')
    except Exception:
        dc_map = None
    if dc_map is None:
        dc_map = {}
        for dc in DespieceConfig.objects.select_related('source_product').all():
            dc_map[dc.destination_product_id] = dc
        try:
            cache.set('pos_despiece_map', dc_map, 60)
        except Exception:
            pass
    return dc_map


def _get_despiece_source_stocks():
    """{source_product_id: ready-to-sale stock} for every despiece source (1 query)."""
    try:
        cached = cache.get('pos_despiece_src_stocks')
        if cached is not None:
            return cached
    except Exception:
        cached = None
    stocks = dict(
        Product.objects.filter(granel_conversion_as_source__isnull=False).annotate(
            s=Count('inventory_units', filter=Q(inventory_units__status='ready_to_sale'))
        ).values_list('id', 's')
    )
    try:
        cache.set('pos_despiece_src_stocks', stocks, 60)
    except Exception:
        pass
    return stocks


def _product_to_dict(p, stock=None, despiece_map=None, src_stocks=None):
    """Enrich a product with price, stock, and despiece info (search/scan shape)."""
    if despiece_map is None:
        despiece_map = _get_despiece_map()
    dc = despiece_map.get(p.id)
    granel_price = p.priceListaGranel if p.priceListaGranel != 'N/A' else None
    if dc:
        despiece_source_stock = (src_stocks.get(dc.source_product_id, 0)
                                 if src_stocks is not None
                                 else dc.source_product.stock_ready_to_sale)
    else:
        despiece_source_stock = None
    return {
        'id': p.id,
        'barcode': p.barcode,
        'clave': p.clave or '',
        'name': p.name,
        'brand': p.brand.name if p.brand else '',
        'compose_name': p.compose_name,
        'price': float(p.priceLista),
        'price_mayoreo': float(p.priceMayoreo),
        'price_cost': float(p.costo or 0),
        'price_granel': float(granel_price) if granel_price else None,
        'stock': stock if stock is not None else p.stock_ready_to_sale,
        'granel': p.granel,
        'Granel_Item': p.Granel_Item,
        'minimo': p.minimo,
        'despiece_config_id': dc.id if dc else None,
        'despiece_source_name': dc.source_product.compose_name if dc else None,
        'despiece_source_id': dc.source_product.id if dc else None,
        'despiece_source_stock': dc.source_product.stock_ready_to_sale if dc else None,
        'despiece_units_per': float(dc.units_per_source) if dc else None,
    }

@login_required(login_url='/login/')
def pos_index(request):
    """Main POS interface"""
    context = {
        'title': 'Punto de venta',
        **_get_pos_context(request),
    }
    return render(request, 'pos/index.html', context)

@login_required(login_url='/login/')
def pos_landing(request):
    """Landing/rest page with Ferre León branding"""
    return render(request, 'pos/landing.html', {'title': 'Inicio'})

@login_required(login_url='/login/')
def pos_index_touch(request):
    """Touch-optimized POS interface for 10-inch tablets"""
    context = {
        'title': 'Punto de venta táctil',
        **_get_pos_context(request),
    }
    return render(request, 'pos/index_touch.html', context)


@login_required(login_url='/login/')
def transfer_info(request):
    """Admin-only: store list (local + peers) for source/target selectors."""
    if not user_has_role(request.user, 'Admin'):
        return JsonResponse({'error': 'La transferencia solo está disponible para administradores'}, status=403)
    local = store_profile_dict()
    stores = list_store_options()
    local_store = next((s for s in stores if s.get('is_local')), None) or {
        'id': local['id'], 'name': local['name'], 'address': local.get('address', ''),
        'admin_name': local.get('admin_name', ''), 'phone': local.get('phone', ''),
        'is_local': True, 'reachable': True, 'error': '',
    }
    peers = [s for s in stores if not s.get('is_local')]
    target = peers[0] if peers else None
    return JsonResponse({
        'success': True,
        'local_id': local_store['id'],
        'source': local_store,
        'target': target,
        'target_error': (target or {}).get('error', '') if not target else '',
        'stores': stores,
    })


def _transfer_proxy_admin(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Se requiere iniciar sesión'}, status=401)
    if not user_has_role(request.user, 'Admin'):
        return JsonResponse({'error': 'La transferencia solo está disponible para administradores'}, status=403)
    return None


@login_required(login_url='/login/')
def transfer_catalog_proxy(request):
    denied = _transfer_proxy_admin(request)
    if denied:
        return denied
    source_id = request.GET.get('source_id', '').strip()
    if not source_id:
        return JsonResponse({'error': 'source_id es obligatorio'}, status=400)
    try:
        return JsonResponse(peer_post(source_id, '/im/api/transfer/catalog/', {}), safe=False)
    except TransferError as exc:
        return JsonResponse({'error': str(exc)}, status=502)


@login_required(login_url='/login/')
def transfer_stock_proxy(request):
    denied = _transfer_proxy_admin(request)
    if denied:
        return denied
    source_id = request.GET.get('source_id', '').strip()
    if not source_id:
        return JsonResponse({'error': 'source_id es obligatorio'}, status=400)
    try:
        return JsonResponse(peer_post(source_id, '/im/api/transfer/stock/', {}))
    except TransferError as exc:
        return JsonResponse({'error': str(exc)}, status=502)


@login_required(login_url='/login/')
def transfer_search_proxy(request):
    denied = _transfer_proxy_admin(request)
    if denied:
        return denied
    source_id = request.GET.get('source_id', '').strip()
    query = request.GET.get('q', '').strip()
    if not source_id:
        return JsonResponse({'error': 'source_id es obligatorio'}, status=400)
    try:
        return JsonResponse(
            peer_post(source_id, '/im/api/transfer/search/', {'q': query}),
            safe=False,
        )
    except TransferError as exc:
        return JsonResponse({'error': str(exc)}, status=502)


@login_required(login_url='/login/')
def transfer_scan_proxy(request):
    denied = _transfer_proxy_admin(request)
    if denied:
        return denied
    source_id = request.GET.get('source_id', '').strip()
    barcode = request.GET.get('q', '').strip()
    if not source_id or not barcode:
        return JsonResponse({'error': 'source_id y q son obligatorios'}, status=400)
    try:
        return JsonResponse(
            peer_post(source_id, '/im/api/transfer/product/', {'barcode': barcode})
        )
    except TransferError as exc:
        return JsonResponse({'error': str(exc)}, status=502)

def _norm_text(s):
    """Normalize text for search: lowercase + strip accents."""
    return unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode('ascii').lower()


def _query_words(q):
    """Split a search query into normalized words (separated by non-alphanumeric chars)."""
    return [w for w in re.split(r'[^a-z0-9]+', _norm_text(q)) if w]


def _product_tokens(p):
    """Normalized tokens (words) of compose_name (name + brand)."""
    return [w for w in re.split(r'[^a-z0-9]+', _norm_text(p.compose_name)) if w]


def _match_score(tokens, words):
    """Total score if every word matches a token (exact=3, prefix=2, contains=1).
    Returns None if any word is missing."""
    total = 0
    for word in words:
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
            return None
        total += best
    return total


@csrf_exempt
def search_products(request):
    """Search products.
    - Single word  -> exact barcode/clave only (no fuzzy, no description fallback).
    - 2+ words     -> description over compose_name (name + brand): all words
      required (AND), ranked exact(3) > prefix(2) > contains(1); in-stock
      first, out-of-stock at the end.
    """
    if request.method != 'GET':
        return JsonResponse({'error': 'Solicitud inválida'}, status=400)
    query = request.GET.get('q', '').strip()
    if not query:
        return JsonResponse([], safe=False)

    words = _query_words(query)

    if len(words) <= 1:
        qs = Product.objects.filter(active=True).filter(
            Q(barcode__iexact=query) | Q(clave__iexact=query)
        ).select_related('brand').annotate(
            stock_annot=Count('inventory_units', filter=Q(inventory_units__status='ready_to_sale'))
        )[:20]
        despiece_map = _get_despiece_map()
        src_stocks = _get_despiece_source_stocks()
        results = [_product_to_dict(p, stock=p.stock_annot, despiece_map=despiece_map, src_stocks=src_stocks) for p in qs]
        return JsonResponse(results, safe=False)

    qs = Product.objects.filter(active=True).select_related('brand').annotate(
        stock_annot=Count('inventory_units', filter=Q(inventory_units__status='ready_to_sale'))
    )
    scored = []
    for p in qs:
        score = _match_score(_product_tokens(p), words)
        if score is not None:
            scored.append((score, p.stock_annot, p.id, p))
    scored.sort(key=lambda x: (0 if x[1] > 0 else 1, -x[0], -x[1], x[2]))
    despiece_map = _get_despiece_map()
    src_stocks = _get_despiece_source_stocks()
    results = [_product_to_dict(p, stock=p.stock_annot, despiece_map=despiece_map, src_stocks=src_stocks) for _, _, _, p in scored[:50]]
    return JsonResponse(results, safe=False)


@csrf_exempt
def search_index(request):
    """Compact catalog of active products for client-side instant search."""
    if request.method != 'GET':
        return JsonResponse({'error': 'Solicitud inválida'}, status=400)
    qs = Product.objects.filter(active=True).select_related('brand').annotate(
        stock_annot=Count('inventory_units', filter=Q(inventory_units__status='ready_to_sale'))
    )
    despiece_map = _get_despiece_map()
    src_stocks = _get_despiece_source_stocks()
    results = [_product_to_dict(p, stock=p.stock_annot, despiece_map=despiece_map, src_stocks=src_stocks) for p in qs]
    return JsonResponse(results, safe=False)


@csrf_exempt
def search_stock(request):
    """Lightweight {id: stock} map for refreshing the client index."""
    if request.method != 'GET':
        return JsonResponse({'error': 'Solicitud inválida'}, status=400)
    qs = Product.objects.filter(active=True).annotate(
        s=Count('inventory_units', filter=Q(inventory_units__status='ready_to_sale'))
    ).values_list('id', 's')
    return JsonResponse(dict(qs))

@csrf_exempt
def scan_product(request):
    """Lookup product by exact barcode match. Returns JSON or 404."""
    if request.method == 'GET':
        q = request.GET.get('q', '').strip()
        if not q:
            return JsonResponse({'error': 'Sin búsqueda'}, status=400)
        
        product = Product.objects.filter(barcode=q).first()
        if not product:
            return JsonResponse({'error': 'No encontrado'}, status=404)
        
        return JsonResponse(_product_to_dict(product))
    
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)

@csrf_exempt
def debug_stock(request):
    """Debug endpoint - show all product stock from database (using stock_ready_to_sale)"""
    if request.method == 'GET':
        products = Product.objects.filter(active=True)
        
        stock_data = []
        for p in products:
            # Use stock_ready_to_sale - the ONLY source of truth
            available_stock = p.stock_ready_to_sale
            if available_stock > 0:  # Only show products with inventory
                stock_data.append({
                    'id': p.id,
                    'name': p.name,
                    'barcode': p.barcode,
                    'compose_name': p.compose_name,
                    'stock_ready_to_sale': available_stock,
                    'priceLista': float(p.priceLista),
                    'priceMayoreo': float(p.priceMayoreo),
                })
        
        return JsonResponse({
            'timestamp': timezone.now().isoformat(),
            'products': stock_data,
            'total': len(stock_data),
        })
    
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)

@csrf_exempt
def get_product_stock(request):
    """Get current product stock from database (single source of truth - InventoryUnit ready_to_sale)"""
    if request.method == 'GET':
        product_id = request.GET.get('id')
        
        try:
            product = Product.objects.get(id=product_id)
            available_stock = product.stock_ready_to_sale
            
            return JsonResponse({
                'id': product.id,
                'name': product.name,
                'compose_name': product.compose_name,
                'stock': available_stock,
                'success': True,
            })
        except Product.DoesNotExist:
            return JsonResponse({'error': 'Producto no encontrado', 'success': False}, status=404)
    
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)

def health(request):
    """Lightweight reachability/health probe used by the POS connection monitor."""
    if request.method != 'GET':
        return JsonResponse({'ok': False, 'error': 'Solicitud inválida'}, status=405)

    db_ok = True
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception:
        db_ok = False

    response = JsonResponse({'ok': db_ok, 'db': db_ok, 'ts': time.time()})
    response['Cache-Control'] = 'no-store'
    return response


@csrf_exempt
def validate_stock(request):
    """Validate if cart items are still available (batch check)"""
    if request.method != 'POST':
        return JsonResponse({'error': 'Solicitud inválida', 'success': False, 'items': []}, status=400)

    try:
        data = json.loads(request.body)
    except (ValueError, TypeError):
        return JsonResponse({'error': 'JSON inválido', 'success': False, 'items': []}, status=400)

    items = data.get('items', [])  # List of {product_id, quantity}
    validation_results = []

    for item in items:
        product_id = item.get('product_id')
        try:
            requested_qty = int(float(item.get('quantity', 0) or 0))
        except (TypeError, ValueError):
            requested_qty = 0

        try:
            product = Product.objects.get(id=product_id)
            available = product.stock_ready_to_sale
            is_valid = available >= requested_qty

            validation_results.append({
                'product_id': product_id,
                'product_name': product.name,
                'compose_name': product.compose_name,
                'requested': requested_qty,
                'available': available,  # NOW CORRECT - from InventoryUnit
                'valid': is_valid,
                'message': f'OK' if is_valid else f'Solo hay {available} disponibles'
            })
        except Product.DoesNotExist:
            validation_results.append({
                'product_id': product_id,
                'product_name': None,
                'requested': requested_qty,
                'available': 0,
                'valid': False,
                'message': 'Producto no encontrado'
            })
        except Exception as e:
            # One bad item must not break the whole batch.
            validation_results.append({
                'product_id': product_id,
                'product_name': None,
                'requested': requested_qty,
                'available': 0,
                'valid': False,
                'message': f'Error: {e}'
            })

    # Check if all items are valid
    all_valid = all(item['valid'] for item in validation_results)

    return JsonResponse({
        'success': all_valid,
        'items': validation_results,
    })

@csrf_exempt
def get_product(request):
    """Get single product details (enriched: price, stock, despiece info)"""
    if request.method == 'GET':
        product_id = request.GET.get('id')
        
        try:
            product = Product.objects.get(id=product_id)
            return JsonResponse(_product_to_dict(product))
        except Product.DoesNotExist:
            return JsonResponse({'error': 'Producto no encontrado'}, status=404)
    
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)

@csrf_exempt
def get_sale_for_return(request, sale_id):
    """Return original sale data for processing a return."""
    try:
        sale = Sale.objects.get(id=sale_id, status='completed')
        items = []
        for si in sale.saleitem_set.all():
            items.append({
                'product_id': si.product.id if si.product else None,
                'name': si.product.compose_name if si.product else 'Producto eliminado',
                'barcode': si.product.barcode if si.product else '',
                'quantity': int(float(si.quantity)),
                'price': float(si.price),
                'item_total': float(si.price * Decimal(str(si.quantity))),
                'sat': si.sat,
                'sale_item_id': si.id,
            })
        return JsonResponse({
            'sale_id': sale.id,
            'client': sale.client.name if sale.client else 'Público en general',
            'client_id': sale.client.id if sale.client else None,
            'tipo': sale.tipo,
            'payment_method': sale.payment_method,
            'date': sale.date_created,
            'items': items,
            'total': float(sale.total_amount),
        })
    except Sale.DoesNotExist:
        return JsonResponse({'error': 'Venta no encontrada'}, status=404)


@csrf_exempt
@transaction.atomic
def complete_sale(request):
    """Complete a sale, devolution, or quote based on mode."""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            
            mode = data.get('mode', 'sale')
            items = data.get('items', [])
            if not items:
                return JsonResponse({'error': 'No hay productos en el carrito'}, status=400)
            
            client_id = data.get('client_id')
            
            # Get or create client
            if client_id:
                client = Client.objects.get(id=client_id)
            else:
                client, _ = Client.objects.get_or_create(
                    name='mostrador',
                    defaults={'phoneNumber': '0000', 'tipo': 'menudeo'}
                )
            
            tipo = data.get('tipo', 'menudeo')
            if tipo == 'transfer' and not user_has_role(request.user, 'Admin'):
                return JsonResponse(
                    {'error': 'El modo transferencia solo está disponible para administradores'},
                    status=403,
                )
            total_quantity = 0
            total_amount = Decimal('0')
            
            if mode == 'devolucion':
                # Process return: create Devolution + devolutionItems
                original_sale_id = data.get('original_sale_id')
                devolution = Devolution.objects.create(
                    client=client,
                    tipo=tipo,
                    date_created=timezone.now(),
                )
                
                for item_data in items:
                    product = Product.objects.get(id=item_data['product_id'])
                    quantity = int(item_data['quantity'])
                    sale_item_id = item_data.get('sale_item_id')
                    
                    price = Decimal(str(item_data.get('price', 0)))

                    d_item = devolutionItem.objects.create(
                        product=product,
                        devolution=devolution,
                        quantity=quantity,
                        cost=str(price),
                        margen='0',
                        sale_item_id=sale_item_id,
                        purchase_with_iva=item_data.get('sat', False),
                    )
                    
                    item_total = price * Decimal(str(quantity))
                    total_amount += item_total
                    total_quantity += quantity
                
                devolution.save()
                
                return JsonResponse({
                    'success': True,
                    'sale_id': devolution.id,
                    'message': f'Devolución #{devolution.id} completada',
                    'total': float(total_amount),
                })
            
            elif mode == 'cotizacion':
                # Process quote: create Quote + quoteItems (no inventory change)
                quote = Quote.objects.create(
                    client=client,
                    tipo=tipo,
                    date_created=timezone.now(),
                )
                
                for item_data in items:
                    product = Product.objects.get(id=item_data['product_id'])
                    quantity = int(item_data['quantity'])
                    
                    if tipo == 'transfer':
                        price = Decimal(str(product.costo or 0))
                    elif tipo == 'mayoreo':
                        price = Decimal(str(product.priceMayoreo))
                    else:
                        if product.granel and quantity < int(product.minimo):
                            granel_price = product.priceListaGranel
                            price = Decimal(str(granel_price)) if granel_price != 'N/A' else Decimal(str(product.priceLista))
                        else:
                            price = Decimal(str(product.priceLista))
                    
                    q_item = quoteItem.objects.create(
                        product=product,
                        quote=quote,
                        quantity=quantity,
                        cost=str(price),
                        margen='0',
                    )
                    
                    item_total = price * Decimal(str(quantity))
                    total_amount += item_total
                    total_quantity += quantity
                
                quote.save()
                
                return JsonResponse({
                    'success': True,
                    'sale_id': quote.id,
                    'message': f'Cotización #{quote.id} completada',
                    'total': float(total_amount),
                })
            
            else:  # mode == 'sale' (default)
                payment_method = data.get('payment_method', 'cash')
                wallet_discount = Decimal(str(data.get('wallet_discount', 0)))

                if tipo == 'transfer':
                    # Admin-only inter-instance transfer. Direction is dynamic:
                    # source and target can be any configured instance.
                    local_id, _ = instance_identity()
                    source_id = str(data.get('transfer_source_id') or local_id).strip()
                    target_id = str(data.get('transfer_target_id') or '').strip() or None
                    if target_id and source_id == target_id:
                        return JsonResponse(
                            {'error': 'Las instancias de origen y destino deben ser diferentes'},
                            status=400,
                        )
                    if source_id != local_id:
                        result = initiate_remote_transfer(
                            source_id, target_id, items, actor=request.user,
                        )
                        report = dict(result.get('transfer_report') or {})
                        if target_id == local_id:
                            local_incoming_id = report.get('target_order_id') or report.get('local_order_id')
                            report['local_order_id'] = local_incoming_id
                            result['transfer_order_id'] = local_incoming_id
                        else:
                            report.pop('local_order_id', None)
                            result['transfer_order_id'] = None
                        report['sale_id'] = None
                        result['sale_id'] = None
                        result['transfer_report'] = report
                        return JsonResponse(result)
                    result = execute_outgoing_transfer(
                        request.user,
                        client,
                        items,
                        payment_method=payment_method,
                        wallet_discount=wallet_discount,
                        has_client_id=bool(client_id),
                        target_instance_id=target_id,
                    )
                    return JsonResponse(result)

                sale = Sale.objects.create(
                    client=client,
                    payment_method=payment_method,
                    tipo=tipo,
                    date_created=timezone.now(),
                    status='completed',
                )
                
                for item_data in items:
                    product = Product.objects.get(id=item_data['product_id'])
                    quantity = int(item_data['quantity'])
                    
                    if tipo == 'transfer':
                        price = Decimal(str(product.costo or 0))
                    elif tipo == 'mayoreo':
                        price = Decimal(str(product.priceMayoreo))
                    else:
                        if product.granel and quantity < int(product.minimo):
                            granel_price = product.priceListaGranel
                            price = Decimal(str(granel_price)) if granel_price != 'N/A' else Decimal(str(product.priceLista))
                        else:
                            price = Decimal(str(product.priceLista))
                    
                    if product.stock_ready_to_sale < quantity:
                        raise ValueError(f"Existencias insuficientes para {product.compose_name}")
                    
                    sale_item = saleItem.objects.create(
                        sale=sale,
                        product=product,
                        quantity=quantity,
                        price=price,
                        sat=product.sat,
                    )
                    
                    item_total = price * Decimal(str(quantity))
                    total_amount += item_total
                    total_quantity += quantity
                
                if wallet_discount > 0 and client_id:
                    if hasattr(client, 'monedero'):
                        client.monedero = Decimal(str(client.monedero or 0)) - wallet_discount
                        client.save()
                    total_amount -= wallet_discount
                
                sale.total_items = total_quantity
                sale.total_amount = total_amount
                sale.save()
                
                return JsonResponse({
                    'success': True,
                    'sale_id': sale.id,
                    'message': f'Venta #{sale.id} completada',
                    'total': float(total_amount),
                })
            
        except Product.DoesNotExist:
            return JsonResponse({'error': 'Producto no encontrado'}, status=404)
        except TransferError as e:
            return JsonResponse({'error': str(e)}, status=502)
        except ValueError as e:
            return JsonResponse({'error': str(e)}, status=400)
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=500)
    
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)


@csrf_exempt
def cart_save(request):
    """Save current cart to session"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            request.session['pos_cart'] = data.get('cart', {})
            request.session['pos_sale_type'] = data.get('saleType')
            request.session['pos_client_id'] = data.get('clientId')
            request.session['pos_client_name'] = data.get('clientName')
            request.session['pos_client_wallet'] = data.get('clientWallet')
            request.session['pos_sale_started'] = data.get('saleStarted', False)
            request.session['pos_sale_completed'] = data.get('saleCompleted')

            # If sale completed flag is set, also clear checkout state and reset sale type
            if data.get('saleCompleted'):
                if 'pos_checkout_state' in request.session:
                    del request.session['pos_checkout_state']
                request.session['pos_sale_type'] = 'menudeo'

            return JsonResponse({'success': True})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=400)
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)


def clean_pos_session(session, data):
    """Clean up stale/inconsistent POS session data and save if modified.
    Returns the (possibly cleaned) checkoutState or None.
    """
    modified = False
    checkout_state = data.get('pos_checkout_state')
    sale_started = data.get('pos_sale_started', False)
    sale_completed = data.get('pos_sale_completed')

    # Auto-clear saleCompleted older than 6 seconds
    if sale_completed:
        elapsed = time.time() - sale_completed.get('timestamp', 0)
        if elapsed >= 6:
            data.pop('pos_sale_completed', None)
            data.pop('pos_checkout_state', None)
            sale_completed = None
            checkout_state = None
            modified = True
        else:
            # saleCompleted is fresh — always clear checkout state
            if checkout_state:
                data.pop('pos_checkout_state', None)
                checkout_state = None
                modified = True

    # If checkout is active but sale is not started (no saleCompleted), it's stale
    if checkout_state and checkout_state.get('active') and not sale_started:
        checkout_state = None
        data.pop('pos_checkout_state', None)
        modified = True

    if modified:
        Store = Session.objects.get_session_store_class()
        session.session_data = Store().encode(data)
        session.save()

    return checkout_state


def get_session_data(session_key):
    """Helper to read pos data from a session by session_key"""
    try:
        session = Session.objects.get(session_key=session_key)
        data = session.get_decoded()
        checkout_state = clean_pos_session(session, data)
        sale_completed = data.get('pos_sale_completed')
        result = {
            'cart': data.get('pos_cart', {}),
            'saleType': data.get('pos_sale_type'),
            'clientId': data.get('pos_client_id'),
            'clientName': data.get('pos_client_name'),
            'clientWallet': data.get('pos_client_wallet'),
            'saleStarted': data.get('pos_sale_started', False),
            'checkoutState': checkout_state,
        }
        if sale_completed:
            result['saleCompleted'] = sale_completed.get('message')
        return result
    except Session.DoesNotExist:
        return None


def cart_get(request):
    """Retrieve current cart from session.
    Supports ?sk=<session_key> to read another session's data (cross-browser).
    """
    if request.method == 'GET':
        sk = request.GET.get('sk')
        if sk:
            data = get_session_data(sk)
            if data is None:
                return JsonResponse({'error': 'Sesión no encontrada'}, status=404)
            return JsonResponse(data)

        sale_started = request.session.get('pos_sale_started', False)
        checkout_state = request.session.get('pos_checkout_state')
        sale_completed = request.session.get('pos_sale_completed')

        # If saleCompleted is fresh, always suppress checkout state
        if sale_completed:
            elapsed = time.time() - sale_completed.get('timestamp', 0)
            if elapsed >= 6:
                del request.session['pos_sale_completed']
                sale_completed = None
                if 'pos_checkout_state' in request.session:
                    del request.session['pos_checkout_state']
                checkout_state = None
            elif checkout_state:
                del request.session['pos_checkout_state']
                checkout_state = None

        # Clear stale checkout state (active but no sale, no saleCompleted)
        if checkout_state and checkout_state.get('active') and not sale_started:
            del request.session['pos_checkout_state']
            checkout_state = None

        response_data = {
            'cart': request.session.get('pos_cart', {}),
            'saleType': request.session.get('pos_sale_type', 'menudeo'),
            'clientId': request.session.get('pos_client_id'),
            'clientName': request.session.get('pos_client_name'),
            'clientWallet': request.session.get('pos_client_wallet'),
            'saleStarted': sale_started,
            'checkoutState': checkout_state,
        }
        if sale_completed:
            response_data['saleCompleted'] = sale_completed.get('message')
        return JsonResponse(response_data)
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)


@csrf_exempt
def checkout_save(request):
    """Save checkout state to session"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            request.session['pos_checkout_state'] = data
            return JsonResponse({'success': True})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=400)
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)


@csrf_exempt
def checkout_clear(request):
    """Clear checkout state from session"""
    if request.method == 'POST':
        try:
            if 'pos_checkout_state' in request.session:
                del request.session['pos_checkout_state']
            return JsonResponse({'success': True})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=400)
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)


@csrf_exempt
def reset_display(request):
    """Clear all POS session data to reset the customer display."""
    if request.method == 'POST':
        keys = ['pos_cart', 'pos_client_id', 'pos_client_name',
                'pos_client_wallet', 'pos_sale_started', 'pos_checkout_state',
                'pos_sale_completed']
        for key in keys:
            if key in request.session:
                del request.session[key]
        request.session['pos_sale_type'] = 'menudeo'
        return JsonResponse({'success': True, 'message': 'Pantalla reiniciada'})
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)


SCANNER_FILE = os.path.join(getattr(settings, 'BASE_DIR', '/tmp'), '.scanner_barcode')

SCANNER_LAST = {'barcode': '', 'ts': 0}

@csrf_exempt
def scanner_push(request):
    """Receive barcode from scanner server via HTTP POST (cross-network fallback)."""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            barcode = data.get('barcode')
            if barcode:
                now = time.time()
                if barcode == SCANNER_LAST['barcode'] and (now - SCANNER_LAST['ts']) < 2:
                    return JsonResponse({'ok': True, 'dup': True})
                SCANNER_LAST['barcode'] = barcode
                SCANNER_LAST['ts'] = now
                with open(SCANNER_FILE, 'w') as f:
                    json.dump({'barcode': barcode, 'ts': now}, f)
                return JsonResponse({'ok': True})
        except (json.JSONDecodeError, AttributeError, OSError):
            pass
    return JsonResponse({'ok': False}, status=400)

def scanner_poll(request):
    """Return pending scanner barcode (file-based, works across all workers)."""
    try:
        with open(SCANNER_FILE) as f:
            data = json.load(f)
        if time.time() - data.get('ts', 0) < 30:
            try:
                os.remove(SCANNER_FILE)
            except OSError:
                pass
            return JsonResponse({'barcode': data.get('barcode')})
    except (OSError, json.JSONDecodeError):
        pass
    return JsonResponse({'barcode': None})


@login_required(login_url='/login/')
def customer_display(request):
    """Customer-facing ticket display page.
    Accepts ?sk=<session_key> to display cart from another browser's session.
    """
    sk = request.GET.get('sk')
    cart = {}
    sale_type = None
    client_name = None

    if sk:
        data = get_session_data(sk)
        if data:
            cart = data['cart']
            sale_type = data['saleType']
            client_name = data['clientName']
    else:
        cart = request.session.get('pos_cart', {})
        sale_type = request.session.get('pos_sale_type')
        client_name = request.session.get('pos_client_name')

    return render(request, 'pos/customer_display.html', {
        'title': 'Pantalla del cliente',
        'cart': cart,
        'sale_type': sale_type,
        'client_name': client_name,
        'sk': sk or '',
    })

# ─── Print queue (tablet Bluetooth bridge) ─────────────────────────

def _print_token_ok(request):
    required = getattr(settings, 'PRINT_API_TOKEN', '') or ''
    if not required:
        return True
    supplied = request.headers.get('X-Print-Token', '') or ''
    return hmac.compare_digest(supplied, required)


CONSOLIDATED_MAX_TICKETS = 50


def _parse_ids(raw):
    """Parse a comma/space separated list of sale IDs into an ordered list.

    Returns (ids, invalid) where invalid holds non-numeric tokens.
    """
    if isinstance(raw, (list, tuple)):
        parts = [str(p) for p in raw]
    else:
        parts = re.split(r'[,\s]+', str(raw or ''))
    ids = []
    invalid = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            invalid.append(part)
            continue
        value = int(part)
        if value not in ids:
            ids.append(value)
    return ids, invalid


def _split_consolidated_value(value):
    """Read (sale_ids, devolution_ids) from a stored PrintJob value.

    New jobs use ``sales|devolutions``; older jobs contain sales only.
    """
    raw = value or ''
    if '|' in raw:
        sales_raw, dev_raw = raw.split('|', 1)
    else:
        sales_raw, dev_raw = raw, ''
    sales, _ = _parse_ids(sales_raw)
    devolutions, _ = _parse_ids(dev_raw)
    return sales, devolutions


def _consolidated_ticket_json(ids, dev_ids=None):
    """Combine completed sales and subtract devolutions into one ticket payload.

    Items for the same product at the same price are merged and returned
    quantities are subtracted (net quantities). Returns (data, missing) where
    missing is a dict with 'sales' and 'devolutions' lists.
    """
    dev_ids = dev_ids or []
    sales = list(
        Sale.objects.filter(id__in=ids, status='completed')
        .select_related('client')
        .prefetch_related('saleitem_set__product')
    )
    found = {sale.id: sale for sale in sales}
    missing_sales = [i for i in ids if i not in found]
    ordered = [found[i] for i in ids if i in found]

    devolutions = list(
        Devolution.objects.filter(id__in=dev_ids)
        .select_related('client')
        .prefetch_related('devolutionitem_set__product', 'devolutionitem_set__sale_item__product')
    )
    found_dev = {dev.id: dev for dev in devolutions}
    missing_dev = [i for i in dev_ids if i not in found_dev]

    combined = {}
    order = []

    def line_for(key, product, price, fallback_name):
        if key not in combined:
            combined[key] = {
                'name': product.compose_name if product else fallback_name,
                'price': price,
                'quantity': 0.0,
                'item_total': 0.0,
            }
            order.append(key)
        return combined[key]

    for sale in ordered:
        for item in sale.saleitem_set.all():
            price = float(item.price)
            key = (item.product_id, price)
            line = line_for(key, item.product, price, 'Producto eliminado')
            line['quantity'] += float(item.quantity)

    returns_total = 0.0
    for dev in devolutions:
        for item in dev.devolutionitem_set.all():
            sale_item = item.sale_item
            if sale_item is not None:
                key = (sale_item.product_id, float(sale_item.price))
                product = sale_item.product or item.product
            else:
                key = (item.product_id, float(item.precioUnitario))
                product = item.product
            line = line_for(key, product, float(key[1]), 'Producto eliminado')
            line['quantity'] -= float(item.quantity)
            returns_total += float(item.get_total)

    items = []
    for key in order:
        line = combined[key]
        if abs(line['quantity']) < 1e-9:
            continue
        line['item_total'] = line['price'] * line['quantity']
        items.append(line)

    clients = {sale.client.name for sale in ordered if sale.client}
    if len(clients) == 1:
        client = clients.pop()
    elif clients:
        client = 'Varios'
    else:
        client = 'Público en general'

    dates = [sale.date_created for sale in ordered if sale.date_created]
    dates += [dev.date_created for dev in devolutions if dev.date_created]
    data = {
        'sale_id': ', '.join(str(i) for i in ids),
        'total': sum(float(sale.total_amount or 0) for sale in ordered) - returns_total,
        'client': client,
        'date': min(dates) if dates else None,
        'items': items,
    }
    return data, {'sales': missing_sales, 'devolutions': missing_dev}


def _ticket_json_for(ticket_type, pk):
    """Same shape as the crm *_ticket_json endpoints, for server-side formatting."""
    if ticket_type == 'sale':
        obj = Sale.objects.get(id=pk)
        items = obj.saleitem_set.all()
        return {
            'sale_id': obj.id,
            'total': float(obj.total_amount),
            'client': obj.client.name if obj.client else 'Público en general',
            'date': obj.date_created,
            'items': [
                {
                    'name': i.product.compose_name if i.product else 'Producto eliminado',
                    'price': float(i.price),
                    'quantity': float(i.quantity),
                    'item_total': float(i.price) * float(i.quantity),
                }
                for i in items
            ],
        }
    if ticket_type == 'quote':
        obj = Quote.objects.get(id=pk)
        items = obj.quoteitem_set.all()
        return {
            'sale_id': obj.id,
            'total': float(obj.get_cart_total),
            'client': obj.client.name if obj.client else 'Público en general',
            'date': obj.date_created,
            'items': [
                {
                    'name': i.product.compose_name if i.product else 'Producto eliminado',
                    'price': float(i.precioUnitario),
                    'quantity': float(i.quantity),
                    'item_total': float(i.get_total),
                }
                for i in items
            ],
        }
    if ticket_type == 'devolution':
        obj = Devolution.objects.get(id=pk)
        items = obj.devolutionitem_set.all()
        return {
            'sale_id': obj.id,
            'total': float(obj.get_cart_total),
            'client': obj.client.name if obj.client else 'Público en general',
            'date': obj.date_created,
            'items': [
                {
                    'name': i.product.compose_name if i.product else 'Producto eliminado',
                    'price': float(i.precioUnitario),
                    'quantity': float(i.quantity),
                    'item_total': float(i.get_total),
                }
                for i in items
            ],
        }
    raise ValueError('tipo de ticket inválido')


def _serialize_job(job):
    """Return (filename, base64 ESC/POS bytes) for a ticket job."""
    if job.job_type != PrintJob.JOB_TICKET:
        raise ValueError('tipo de trabajo no soportado: {}'.format(job.job_type))
    if job.ticket_type == printing.CONSOLIDATED_TYPE:
        ids, dev_ids = _split_consolidated_value(job.value)
        data, missing = _consolidated_ticket_json(ids, dev_ids)
        missing_ids = missing['sales'] + missing['devolutions']
        if missing_ids:
            raise ValueError('tickets no encontrados: {}'.format(', '.join(str(i) for i in missing_ids)))
        raw = printing.build_consolidated_ticket_bytes(data)
        filename = 'ticket_consolidated_{}.bin'.format('_'.join(str(i) for i in ids + dev_ids))
        return filename, base64.b64encode(raw).decode('ascii')
    data = _ticket_json_for(job.ticket_type, job.ref_id)
    raw = printing.build_ticket_bytes(data, job.ticket_type)
    filename = 'ticket_{}_{}.bin'.format(job.ticket_type, job.ref_id)
    return filename, base64.b64encode(raw).decode('ascii')


@csrf_exempt
def create_print_job(request):
    """Queue a ticket job. Called by the browser (same-origin)."""
    if request.method != 'POST':
        return JsonResponse({'error': 'Método inválido'}, status=405)
    try:
        data = json.loads(request.body or '{}')
    except (ValueError, TypeError):
        return JsonResponse({'error': 'JSON inválido'}, status=400)

    sale_id = data.get('sale_id')
    ticket_type = data.get('ticket_type', 'sale')

    if ticket_type == printing.CONSOLIDATED_TYPE:
        ids, invalid = _parse_ids(data.get('sale_ids'))
        dev_ids, invalid_dev = _parse_ids(data.get('devolution_ids'))
        if invalid or invalid_dev:
            return JsonResponse({'error': 'IDs inválidos'}, status=400)
        if len(ids) < 2:
            return JsonResponse({'error': 'Se requieren al menos dos sale_ids'}, status=400)
        value = '{}|{}'.format(
            ','.join(str(i) for i in ids),
            ','.join(str(i) for i in dev_ids),
        )
        if len(ids) + len(dev_ids) > CONSOLIDATED_MAX_TICKETS or len(value) > 255:
            return JsonResponse({'error': 'Demasiados tickets'}, status=400)
        job = PrintJob.objects.create(
            job_type=PrintJob.JOB_TICKET,
            ticket_type=printing.CONSOLIDATED_TYPE,
            value=value,
        )
        return JsonResponse({'success': True, 'job_id': job.id})

    if sale_id in (None, ''):
        return JsonResponse({'error': 'sale_id es obligatorio'}, status=400)
    if ticket_type not in printing.TICKET_LABELS:
        return JsonResponse({'error': 'ticket_type inválido'}, status=400)
    try:
        job = PrintJob.objects.create(
            job_type=PrintJob.JOB_TICKET,
            ticket_type=ticket_type,
            ref_id=int(sale_id),
        )
    except (ValueError, TypeError):
        return JsonResponse({'error': 'sale_id inválido'}, status=400)

    return JsonResponse({'success': True, 'job_id': job.id})


@csrf_exempt
def pending_print_jobs(request):
    """Atomically claim pending jobs and return them with ESC/POS bytes."""
    if not _print_token_ok(request):
        return JsonResponse({'error': 'no autorizado'}, status=401)
    if request.method != 'GET':
        return JsonResponse({'error': 'Método inválido'}, status=405)

    ttl = getattr(settings, 'PRINT_TTL_SECONDS', 300)
    cutoff = timezone.now() - timedelta(seconds=ttl)
    with transaction.atomic():
        PrintJob.objects.filter(
            status=PrintJob.STATUS_PENDING, created_at__lt=cutoff
        ).update(status=PrintJob.STATUS_FAILED, error='expired')
        jobs = list(
            PrintJob.objects.select_for_update()
            .filter(status=PrintJob.STATUS_PENDING)
            .order_by('created_at')[:10]
        )
        now = timezone.now()
        for job in jobs:
            job.status = PrintJob.STATUS_PROCESSING
            job.claimed_at = now
            job.save(update_fields=['status', 'claimed_at', 'updated_at'])

    result = []
    for job in jobs:
        try:
            filename, data_b64 = _serialize_job(job)
        except Exception as e:
            job.status = PrintJob.STATUS_FAILED
            job.error = str(e)
            job.save(update_fields=['status', 'error', 'updated_at'])
            continue
        result.append({
            'job_id': job.id,
            'job_type': job.job_type,
            'ticket_type': job.ticket_type,
            'filename': filename,
            'data_b64': data_b64,
        })
    return JsonResponse(result, safe=False)


@csrf_exempt
def print_job_bytes(request, job_id):
    """Return ESC/POS bytes for a single job (optional direct fetch)."""
    if not _print_token_ok(request):
        return JsonResponse({'error': 'no autorizado'}, status=401)
    try:
        job = PrintJob.objects.get(id=job_id)
    except PrintJob.DoesNotExist:
        return JsonResponse({'error': 'not found'}, status=404)
    try:
        filename, data_b64 = _serialize_job(job)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)
    return JsonResponse({'filename': filename, 'data_b64': data_b64})


@csrf_exempt
def print_ping(request):
    """Lightweight connectivity/auth check for the tablet bridge."""
    if not _print_token_ok(request):
        return JsonResponse({'error': 'no autorizado'}, status=401)
    return JsonResponse({
        'ok': True,
        'store': _store_name(),
    })


@csrf_exempt
def ack_print_job(request, job_id):
    if not _print_token_ok(request):
        return JsonResponse({'error': 'no autorizado'}, status=401)
    if request.method != 'POST':
        return JsonResponse({'error': 'Método inválido'}, status=405)
    PrintJob.objects.filter(id=job_id).update(status=PrintJob.STATUS_DONE)
    return JsonResponse({'success': True})


@csrf_exempt
def fail_print_job(request, job_id):
    if not _print_token_ok(request):
        return JsonResponse({'error': 'no autorizado'}, status=401)
    if request.method != 'POST':
        return JsonResponse({'error': 'Método inválido'}, status=405)
    error = ''
    retry = False
    try:
        data = json.loads(request.body or '{}')
        error = str(data.get('error', ''))[:1000]
        retry = bool(data.get('retry', False))
    except (ValueError, TypeError):
        pass
    status = PrintJob.STATUS_PENDING if retry else PrintJob.STATUS_FAILED
    PrintJob.objects.filter(id=job_id).update(status=status, error=error)
    return JsonResponse({'success': True, 'status': status})


def label_page(request):
    """Page to generate a barcode label sheet PDF."""
    return render(request, 'pos/label.html', {
        'store_name': _store_name(),
    })


@csrf_exempt
def label_pdf(request):
    """Generate and download the barcode label sheet (PDF file)."""
    if request.method == 'POST':
        try:
            data = json.loads(request.body or '{}')
        except (ValueError, TypeError):
            return JsonResponse({'error': 'JSON inválido'}, status=400)
    else:
        data = request.GET

    blank = str(data.get('blank', '')).lower() in ('1', 'true', 'on', 'yes')
    number = str(data.get('number', '')).strip()
    if not blank:
        if not number:
            return JsonResponse({'error': 'Número requerido'}, status=400)
        if not number.isdigit():
            return JsonResponse({'error': 'El número debe contener solo dígitos'}, status=400)

    try:
        sheets = int(data.get('sheets', 1) or 1)
        if sheets < 1:
            raise ValueError
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Hojas debe ser un entero >= 1'}, status=400)

    try:
        buf = printing.generate_barcode_pdf(number, sheets, blank=blank)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

    filename = 'test_blanco_s16986.pdf' if blank else 'codigo_{}_s16986.pdf'.format(number)
    return FileResponse(buf, as_attachment=True, filename=filename,
                        content_type='application/pdf')


def ticket_page(request):
    """Page to reprint a ticket by ID (sale / quote / devolution)."""
    return render(request, 'pos/ticket.html', {
        'store_name': _store_name(),
    })


def ticket_preview(request):
    """Return the formatted ticket text so the page can render a preview."""
    sale_id = request.GET.get('sale_id', '').strip()
    ticket_type = request.GET.get('ticket_type', 'sale')
    if not sale_id.isdigit():
        return JsonResponse({'error': 'sale_id es obligatorio'}, status=400)
    if ticket_type not in printing.TICKET_LABELS:
        return JsonResponse({'error': 'ticket_type inválido'}, status=400)

    store_name = _store_name()
    try:
        data = _ticket_json_for(ticket_type, int(sale_id))
    except (Sale.DoesNotExist, Quote.DoesNotExist, Devolution.DoesNotExist):
        return JsonResponse({'error': 'not found'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

    return JsonResponse({
        'success': True,
        'preview': printing.format_ticket(data, store_name, ticket_type, _store_address()),
    })


def ticket_pdf(request):
    """Generate a PDF of a single ticket."""
    sale_id = request.GET.get('sale_id', '').strip()
    ticket_type = request.GET.get('ticket_type', 'sale')
    if not sale_id.isdigit():
        return JsonResponse({'error': 'sale_id es obligatorio'}, status=400)
    if ticket_type not in printing.TICKET_LABELS:
        return JsonResponse({'error': 'ticket_type inválido'}, status=400)

    store_name = _store_name()
    try:
        data = _ticket_json_for(ticket_type, int(sale_id))
    except (Sale.DoesNotExist, Quote.DoesNotExist, Devolution.DoesNotExist):
        return JsonResponse({'error': 'not found'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

    try:
        buf = printing.generate_ticket_pdf(data, store_name, ticket_type, _store_address())
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

    filename = 'ticket_{}_{}.pdf'.format(ticket_type, sale_id)
    return FileResponse(buf, as_attachment=True, filename=filename,
                        content_type='application/pdf')


def ticket_consolidated_preview(request):
    """Preview several sales combined into a single ticket."""
    ids, invalid = _parse_ids(request.GET.get('ids', ''))
    dev_ids, invalid_dev = _parse_ids(request.GET.get('dev_ids', ''))
    if invalid or invalid_dev:
        bad = invalid + invalid_dev
        return JsonResponse(
            {'error': 'IDs inválidos: {}'.format(', '.join(bad))}, status=400
        )
    if len(ids) < 2:
        return JsonResponse({'error': 'Ingresa al menos dos tickets'}, status=400)
    if len(ids) + len(dev_ids) > CONSOLIDATED_MAX_TICKETS:
        return JsonResponse(
            {'error': 'Máximo {} tickets'.format(CONSOLIDATED_MAX_TICKETS)}, status=400
        )

    data, missing = _consolidated_ticket_json(ids, dev_ids)
    if missing['sales'] or missing['devolutions']:
        parts = []
        if missing['sales']:
            parts.append('Ventas no encontradas o no completadas: {}'.format(
                ', '.join(str(i) for i in missing['sales'])))
        if missing['devolutions']:
            parts.append('Devoluciones no encontradas: {}'.format(
                ', '.join(str(i) for i in missing['devolutions'])))
        return JsonResponse(
            {'error': 'missing', 'missing': missing, 'message': '; '.join(parts)},
            status=404,
        )

    store_name = _store_name()
    return JsonResponse({
        'success': True,
        'preview': printing.format_consolidated_ticket(data, store_name, _store_address()),
    })


def ticket_consolidated_pdf(request):
    """Generate a PDF of several sales combined into a single ticket."""
    ids, invalid = _parse_ids(request.GET.get('ids', ''))
    dev_ids, invalid_dev = _parse_ids(request.GET.get('dev_ids', ''))
    if invalid or invalid_dev:
        bad = invalid + invalid_dev
        return JsonResponse(
            {'error': 'IDs inválidos: {}'.format(', '.join(bad))}, status=400
        )
    if len(ids) < 2:
        return JsonResponse({'error': 'Ingresa al menos dos tickets'}, status=400)
    if len(ids) + len(dev_ids) > CONSOLIDATED_MAX_TICKETS:
        return JsonResponse(
            {'error': 'Máximo {} tickets'.format(CONSOLIDATED_MAX_TICKETS)}, status=400
        )

    data, missing = _consolidated_ticket_json(ids, dev_ids)
    if missing['sales'] or missing['devolutions']:
        parts = []
        if missing['sales']:
            parts.append('Ventas no encontradas o no completadas: {}'.format(
                ', '.join(str(i) for i in missing['sales'])))
        if missing['devolutions']:
            parts.append('Devoluciones no encontradas: {}'.format(
                ', '.join(str(i) for i in missing['devolutions'])))
        return JsonResponse(
            {'error': 'missing', 'missing': missing, 'message': '; '.join(parts)},
            status=404,
        )

    store_name = _store_name()
    try:
        buf = printing.generate_consolidated_ticket_pdf(data, store_name, _store_address())
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

    filename = 'ticket_consolidado_{}.pdf'.format(
        '_'.join(str(i) for i in ids + dev_ids)
    )
    return FileResponse(buf, as_attachment=True, filename=filename,
                        content_type='application/pdf')


def download_apk(request):
    """Serve the tablet print-bridge APK bundled with the project."""
    path = os.path.join(settings.BASE_DIR, 'static', 'apk', 'ferre-impresora.apk')
    if not os.path.exists(path):
        return JsonResponse({'error': 'APK no disponible'}, status=404)
    return FileResponse(
        open(path, 'rb'),
        as_attachment=True,
        filename='ferre-impresora.apk',
        content_type='application/vnd.android.package-archive',
    )



