"""Dashboard utilities for role-based feature access"""
from crm.decorators import _canonical_roles


ROLE_FEATURES = {
    'Admin': {
        'label': 'Panel de administración',
        'icon': 'fas fa-user-shield',
        'color': '#DC143C',
        'cards': [
            {
                'category': 'Punto de venta',
                'items': [
                    {'title': 'Punto de venta', 'description': 'Cobro y ventas rápidas', 'icon': '💳', 'url': '/pos/', 'color': '#DC143C'},
                    {'title': 'Punto de venta táctil', 'description': 'Optimizado para tabletas de 10"', 'icon': '📱', 'url': '/pos/touch/', 'color': '#FF4500'},
                    {'title': 'Pantalla del cliente', 'description': 'Ticket para el cliente', 'icon': '🖥️', 'url': '/pos/customer-display/', 'color': '#FF8C00'},
                    {'title': 'Cierre de Caja', 'description': 'Arqueo y sesiones de caja', 'icon': '💰', 'url': '/cash-register/', 'color': '#FF8C00'},
                ]
            },
            {
                'category': 'Ventas',
                'items': [
                    {'title': 'Ventas', 'description': 'Crear nueva venta', 'icon': '🛒', 'url': '/sale/new', 'color': '#DC143C'},
                    {'title': 'Cotizaciones', 'description': 'Crear cotización', 'icon': '📋', 'url': '/quote/new', 'color': '#B8221C'},
                    {'title': 'Devoluciones', 'description': 'Procesar devoluciones', 'icon': '↩️', 'url': '/devolution/new', 'color': '#8B1414'},
                ]
            },
            {
                'category': 'Inventario',
                'items': [
                    {'title': 'Productos', 'description': 'Gestionar productos', 'icon': '📦', 'url': '/im/product/list', 'color': '#D84E4E'},
                    {'title': 'Importar Productos', 'description': 'Importar productos desde CSV', 'icon': '📤', 'url': '/im/product/import-csv/', 'color': '#28A745'},
                    {'title': 'Categorías', 'description': 'Gestionar categorías', 'icon': '🏷️', 'url': '/category/list', 'color': '#CA1B31'},
                    {'title': 'Clientes', 'description': 'Gestionar clientes', 'icon': '👥', 'url': '/client/list', 'color': '#C41C38'},
                    {'title': 'Proveedores', 'description': 'Gestionar proveedores', 'icon': '🚚', 'url': '/provider/list', 'color': '#8B0000'},
                    {'title': 'Despiece', 'description': 'Convertir producto unitario a partes', 'icon': '🔄', 'url': '/im/product/despiece/', 'color': '#28A745'},
                    {'title': 'Grupos', 'description': 'Gestionar grupos de productos equivalentes', 'icon': '📁', 'url': '/im/group/list', 'color': '#6F42C1'},
                    {'title': 'Consultar Productos', 'description': 'Buscar por nombre, clave o código', 'icon': '🔍', 'url': '/wholesale/', 'color': '#228B22'},
                ],
            },
            {
                'category': 'Compras',
                'items': [
                    {'title': 'Compra instantánea', 'description': 'Pedido completo en 1 clic', 'icon': '⚡', 'url': '/po/instant-full/', 'color': '#28A745'},
                    {'title': 'Compras / Manual', 'description': 'Agregar productos manualmente', 'icon': '🛍️', 'url': '/purchase/new', 'color': '#A61E2C'},
                    {'title': 'Hacer pedido', 'description': 'Crear órdenes', 'icon': '📄', 'url': '/po/create/', 'color': '#8B3A3A'},
                    {'title': 'Subir CSV', 'description': 'Subir CSV para la orden', 'icon': '📄', 'url': '/po/upload-csv/', 'color': '#9B4D4D'},
                    {'title': 'Pedidos hechos', 'description': 'Ver órdenes', 'icon': '📋', 'url': '/po/placed/', 'color': '#704040'},
                ]
            },
            {
                'category': 'Auditorías y reportes',
                'items': [
                    {'title': 'Auditoría de Inventario', 'description': 'Realizar auditoría', 'icon': '🔍', 'url': '/im/audit/', 'color': '#4169E1'},
                    {'title': 'Reportes de Auditoría', 'description': 'Ver análisis', 'icon': '📊', 'url': '/im/audit/reports/', 'color': '#1E90FF'},
                    {'title': 'Mis reportes', 'description': 'Panel con gráficas', 'icon': '📊', 'url': '/report/my-reports/', 'color': '#6F42C1'},
                    {'title': 'Venta del Día', 'description': 'Ganancia diaria', 'icon': '💰', 'url': '/report/daily/', 'color': '#0047AB'},
                    {'title': 'Alarmas', 'description': 'Monitorear márgenes y alertas', 'icon': '🔔', 'url': '/im/alarms/', 'color': '#FF8C00'},
                ]
            },
            {
                'category': 'Administración',
                'items': [
                    {'title': 'Configuración de la tienda', 'description': 'Nombre, dirección y manejo de IVA', 'icon': '🏪', 'url': '/im/store/settings/', 'color': '#2E7D32'},
                    {'title': 'Parámetros de Pronóstico', 'description': 'Configurar sistema', 'icon': '⚙️', 'url': '/admin/im/forecastconfiguration/', 'color': '#4A4A4A'},
                    {'title': 'Gestión de Usuarios', 'description': 'Panel de administración', 'icon': '👑', 'url': '/admin/', 'color': '#333333'},
                ]
            },
        ]
    },
    'Manager': {
        'label': 'Panel de gerencia',
        'icon': 'fas fa-chart-line',
        'color': '#1E90FF',
        'cards': [
            {
                'category': 'Reportes',
                'items': [
                    {'title': 'Reportes de Auditoría', 'description': 'Ver análisis de inventario', 'icon': '📊', 'url': '/im/audit/reports/', 'color': '#1E90FF'},
                    {'title': 'Mis reportes', 'description': 'Panel con gráficas', 'icon': '📊', 'url': '/report/my-reports/', 'color': '#6F42C1'},
                    {'title': 'Venta del Día', 'description': 'Ganancia del día', 'icon': '💰', 'url': '/report/daily/', 'color': '#0047AB'},
                    {'title': 'Reportes de Ventas', 'description': 'Análisis de ventas', 'icon': '📈', 'url': '/report/sale', 'color': '#4169E1'},
                    {'title': 'Alarmas', 'description': 'Monitorear márgenes y alertas', 'icon': '🔔', 'url': '/im/alarms/', 'color': '#FF8C00'},
                ]
            },
            {
                'category': 'Consulta de datos',
                'items': [
                    {'title': 'Productos', 'description': 'Ver todos los productos', 'icon': '📦', 'url': '/im/product/list', 'color': '#D84E4E'},
                    {'title': 'Importar Productos', 'description': 'Importar productos desde CSV', 'icon': '📤', 'url': '/im/product/import-csv/', 'color': '#28A745'},
                    {'title': 'Clientes', 'description': 'Ver clientes', 'icon': '👥', 'url': '/client/list', 'color': '#C41C38'},
                    {'title': 'Proveedores', 'description': 'Ver proveedores', 'icon': '🚚', 'url': '/provider/list', 'color': '#8B0000'},
                    {'title': 'Despiece', 'description': 'Convertir producto unitario a partes', 'icon': '🔄', 'url': '/im/product/despiece/', 'color': '#28A745'},
                    {'title': 'Consultar Productos', 'description': 'Buscar por nombre, clave o código', 'icon': '🔍', 'url': '/wholesale/', 'color': '#228B22'},
                ]
            },
            {
                'category': 'Auditorías',
                'items': [
                    {'title': 'Auditoría de Inventario', 'description': 'Ver auditorías', 'icon': '🔍', 'url': '/im/audit/', 'color': '#4169E1'},
                ]
            },
        ]
    },
    'Cashier': {
        'label': 'Panel de cajero',
        'icon': 'fas fa-cash-register',
        'color': '#FF8C00',
        'cards': [
            {
                'category': 'Punto de venta',
                'items': [
                    {'title': 'Punto de venta', 'description': 'Cobro rápido y fácil', 'icon': '💳', 'url': '/pos/', 'color': '#DC143C'},
                    {'title': 'Punto de venta táctil', 'description': 'Optimizado para tabletas de 10"', 'icon': '📱', 'url': '/pos/touch/', 'color': '#FF4500'},
                    {'title': 'Pantalla del cliente', 'description': 'Ticket para el cliente', 'icon': '🖥️', 'url': '/pos/customer-display/', 'color': '#FF8C00'},
                    {'title': 'Cierre de Caja', 'description': 'Abrir y realizar arqueo', 'icon': '💰', 'url': '/cash-register/', 'color': '#FF8C00'},
                ]
            },
        ]
    },
    'Cajero': {
        'label': 'Panel de cajero',
        'icon': 'fas fa-cash-register',
        'color': '#FF8C00',
        'cards': [
            {
                'category': 'Punto de venta',
                'items': [
                    {'title': 'Punto de venta', 'description': 'Cobro rápido y fácil', 'icon': '💳', 'url': '/pos/', 'color': '#DC143C'},
                    {'title': 'Punto de venta táctil', 'description': 'Optimizado para tabletas de 10"', 'icon': '📱', 'url': '/pos/touch/', 'color': '#FF4500'},
                    {'title': 'Pantalla del cliente', 'description': 'Ticket para el cliente', 'icon': '🖥️', 'url': '/pos/customer-display/', 'color': '#FF8C00'},
                    {'title': 'Cierre de Caja', 'description': 'Abrir y realizar arqueo', 'icon': '💰', 'url': '/cash-register/', 'color': '#FF8C00'},
                ]
            },
        ]
    },
    'Auditor': {
        'label': 'Panel de auditor',
        'icon': 'fas fa-search',
        'color': '#4169E1',
        'cards': [
            {
                'category': 'Auditorías',
                'items': [
                    {'title': 'Nueva Auditoría', 'description': 'Iniciar auditoría', 'icon': '🔍', 'url': '/im/audit/', 'color': '#4169E1'},
                    {'title': 'Reportes', 'description': 'Ver resultados', 'icon': '📊', 'url': '/im/audit/reports/', 'color': '#1E90FF'},
                ]
            },
            {
                'category': 'Referencia',
                'items': [
                    {'title': 'Productos', 'description': 'Ver inventario', 'icon': '📦', 'url': '/im/product/list', 'color': '#D84E4E'},
                    {'title': 'Consultar Productos', 'description': 'Buscar por nombre, clave o código', 'icon': '🔍', 'url': '/wholesale/', 'color': '#228B22'},
                ]
            },
        ]
    },
    'Buyer': {
        'label': 'Panel de comprador',
        'icon': 'fas fa-shopping-bag',
        'color': '#228B22',
        'cards': [
            {
                'category': 'Compras',
                'items': [
                    {'title': 'Compra instantánea', 'description': 'Pedido completo en 1 clic', 'icon': '⚡', 'url': '/po/instant-full/', 'color': '#28A745'},
                    {'title': 'Nueva Compra / Manual', 'description': 'Registrar compra manual', 'icon': '🛍️', 'url': '/purchase/new', 'color': '#A61E2C'},
                    {'title': 'Nueva Orden', 'description': 'Crear orden de compra', 'icon': '📄', 'url': '/po/create/', 'color': '#8B3A3A'},
                    {'title': 'Subir CSV', 'description': 'Subir CSV para la orden', 'icon': '📄', 'url': '/po/upload-csv/', 'color': '#9B4D4D'},
                    {'title': 'Mis Órdenes', 'description': 'Ver órdenes', 'icon': '📋', 'url': '/po/placed/', 'color': '#704040'},
                ]
            },
            {
                'category': 'Referencia',
                'items': [
                    {'title': 'Productos', 'description': 'Ver catálogo', 'icon': '📦', 'url': '/im/product/list', 'color': '#D84E4E'},
                    {'title': 'Importar Productos', 'description': 'Importar productos desde CSV', 'icon': '📤', 'url': '/im/product/import-csv/', 'color': '#28A745'},
                    {'title': 'Proveedores', 'description': 'Ver proveedores', 'icon': '🚚', 'url': '/provider/list', 'color': '#8B0000'},
                    {'title': 'Consultar Productos', 'description': 'Buscar por nombre, clave o código', 'icon': '🔍', 'url': '/wholesale/', 'color': '#228B22'},
                ]
            },
        ]
    },
    'WholesaleBuyer': {
        'label': 'Comprador de mayoreo',
        'icon': 'fas fa-store-alt',
        'color': '#228B22',
        'cards': [
            {
                'category': 'Productos',
                'items': [
                    {'title': 'Consultar Productos', 'description': 'Buscar productos por nombre, clave o código', 'icon': '🔍', 'url': '/wholesale/', 'color': '#228B22'},
                ]
            },
        ]
    },
}


# ─── Addons section (printer bridge + print shortcuts) ─────────────
ADDONS_SECTION = {
    'category': 'Complementos',
    'items': [
        {'title': 'Descargar APK Impresora', 'description': 'App para la tablet (Bluetooth)', 'icon': '📲', 'url': '/pos/download-apk/', 'color': '#2A7A4A'},
        {'title': 'Generar Etiquetas PDF', 'description': 'Hoja de códigos de barras', 'icon': '🏷️', 'url': '/pos/label/', 'color': '#0F766E'},
        {'title': 'Imprimir Tickets', 'description': 'Reimpresión de ticket por ID', 'icon': '🧾', 'url': '/pos/ticket/', 'color': '#1D4ED8'},
    ],
}

for _role in ('Admin', 'Manager', 'Cashier', 'Cajero'):
    if _role in ROLE_FEATURES:
        ROLE_FEATURES[_role]['cards'].append(dict(ADDONS_SECTION))


MENU_STRUCTURE = {
    'Admin': [
        {'category': 'Categorías', 'icon': 'fas fa-tag', 'url': '/category/list', 'color': 'text-primary'},
        {'category': 'Consultar Productos', 'icon': 'fas fa-search', 'url': '/wholesale/', 'color': 'text-success'},
        {'divider': True},
        {'category': 'Productos', 'icon': 'fas fa-boxes', 'url': '/im/product/list', 'color': 'text-success'},
        {'category': 'Clientes', 'icon': 'fas fa-users', 'url': '/client/list', 'color': 'text-info'},
        {'category': 'Proveedores', 'icon': 'fas fa-truck', 'url': '/provider/list', 'color': 'text-warning'},
        {'divider': True},
        {'category': 'Compras', 'icon': 'fas fa-shopping-bag', 'url': '/purchase/new', 'color': 'text-danger'},
        {'category': 'Hacer pedido', 'icon': 'fas fa-file-invoice-dollar', 'url': '/po/create/', 'color': 'text-danger'},
        {'category': 'Subir CSV', 'icon': 'fas fa-upload', 'url': '/po/upload-csv/', 'color': 'text-danger'},
        {'category': 'Pedidos hechos', 'icon': 'fas fa-list', 'url': '/po/placed/', 'color': 'text-danger'},
        {'category': 'Ventas', 'icon': 'fas fa-shopping-cart', 'url': '/sale/new', 'color': 'text-primary'},
        {'category': 'Cotizaciones', 'icon': 'fas fa-quote-left', 'url': '/quote/new', 'color': 'text-info'},
        {'category': 'Devoluciones', 'icon': 'fas fa-undo', 'url': '/devolution/new', 'color': 'text-warning'},
        {'divider': True},
        {'category': 'Auditoría', 'icon': 'fas fa-magnifying-glass-chart', 'url': '/im/audit/', 'color': 'text-info'},
        {'category': 'Reportes de Auditoría', 'icon': 'fas fa-chart-line', 'url': '/im/audit/reports/', 'color': 'text-success'},
        {'category': 'Mis reportes', 'icon': 'fas fa-chart-pie', 'url': '/report/my-reports/', 'color': 'text-success'},
        {'category': 'Venta del Día', 'icon': 'fas fa-chart-line', 'url': '/report/daily/', 'color': 'text-success'},
        {'category': 'Reportes de Ventas', 'icon': 'fas fa-chart-bar', 'url': '/report/sale', 'color': 'text-success'},
        {'category': 'Alarmas', 'icon': 'fas fa-bell', 'url': '/im/alarms/', 'color': 'text-warning'},
        {'category': 'Cierre de Caja', 'icon': 'fas fa-cash-register', 'url': '/cash-register/', 'color': 'text-warning'},
        {'divider': True},
        {'category': 'Configuración de la tienda', 'icon': 'fas fa-store', 'url': '/im/store/settings/', 'color': 'text-success'},
        {'category': 'Parámetros de Pronóstico', 'icon': 'fas fa-sliders-h', 'url': '/admin/im/forecastconfiguration/', 'color': 'text-info'},
    ],
    'Manager': [
        {'category': 'Reportes de Auditoría', 'icon': 'fas fa-chart-line', 'url': '/im/audit/reports/', 'color': 'text-success'},
        {'category': 'Mis reportes', 'icon': 'fas fa-chart-pie', 'url': '/report/my-reports/', 'color': 'text-success'},
        {'category': 'Venta del Día', 'icon': 'fas fa-chart-line', 'url': '/report/daily/', 'color': 'text-success'},
        {'category': 'Reportes de Ventas', 'icon': 'fas fa-chart-bar', 'url': '/report/sale', 'color': 'text-success'},
        {'category': 'Alarmas', 'icon': 'fas fa-bell', 'url': '/im/alarms/', 'color': 'text-warning'},
        {'category': 'Consultar Productos', 'icon': 'fas fa-search', 'url': '/wholesale/', 'color': 'text-success'},
        {'divider': True},
        {'category': 'Auditoría', 'icon': 'fas fa-magnifying-glass-chart', 'url': '/im/audit/', 'color': 'text-info'},
        {'divider': True},
        {'category': 'Productos', 'icon': 'fas fa-boxes', 'url': '/im/product/list', 'color': 'text-success'},
        {'category': 'Clientes', 'icon': 'fas fa-users', 'url': '/client/list', 'color': 'text-info'},
        {'category': 'Proveedores', 'icon': 'fas fa-truck', 'url': '/provider/list', 'color': 'text-warning'},
    ],
    'Cashier': [
        {'category': 'Punto de venta', 'icon': 'fas fa-cash-register', 'url': '/pos/', 'color': 'text-primary'},
        {'category': 'Punto de venta táctil', 'icon': 'fas fa-mobile-alt', 'url': '/pos/touch/', 'color': 'text-info'},
        {'category': 'Pantalla del cliente', 'icon': 'fas fa-desktop', 'url': '/pos/customer-display/', 'color': 'text-success'},
        {'divider': True},
        {'category': 'Cierre de Caja', 'icon': 'fas fa-cash-register', 'url': '/cash-register/', 'color': 'text-warning'},
    ],
    'Cajero': [
        {'category': 'Punto de venta', 'icon': 'fas fa-cash-register', 'url': '/pos/', 'color': 'text-primary'},
        {'category': 'Punto de venta táctil', 'icon': 'fas fa-mobile-alt', 'url': '/pos/touch/', 'color': 'text-info'},
        {'category': 'Pantalla del cliente', 'icon': 'fas fa-desktop', 'url': '/pos/customer-display/', 'color': 'text-success'},
        {'divider': True},
        {'category': 'Cierre de Caja', 'icon': 'fas fa-cash-register', 'url': '/cash-register/', 'color': 'text-warning'},
    ],
    'Auditor': [
        {'category': 'Auditoría', 'icon': 'fas fa-magnifying-glass-chart', 'url': '/im/audit/', 'color': 'text-info'},
        {'category': 'Reportes de Auditoría', 'icon': 'fas fa-chart-line', 'url': '/im/audit/reports/', 'color': 'text-success'},
        {'category': 'Consultar Productos', 'icon': 'fas fa-search', 'url': '/wholesale/', 'color': 'text-success'},
    ],
    'Buyer': [
        {'category': 'Compras', 'icon': 'fas fa-shopping-bag', 'url': '/purchase/new', 'color': 'text-danger'},
        {'category': 'Hacer pedido', 'icon': 'fas fa-file-invoice-dollar', 'url': '/po/create/', 'color': 'text-danger'},
        {'category': 'Subir CSV', 'icon': 'fas fa-upload', 'url': '/po/upload-csv/', 'color': 'text-danger'},
        {'category': 'Pedidos hechos', 'icon': 'fas fa-list', 'url': '/po/placed/', 'color': 'text-danger'},
        {'category': 'Consultar Productos', 'icon': 'fas fa-search', 'url': '/wholesale/', 'color': 'text-success'},
        {'divider': True},
        {'category': 'Productos', 'icon': 'fas fa-boxes', 'url': '/im/product/list', 'color': 'text-success'},
        {'category': 'Proveedores', 'icon': 'fas fa-truck', 'url': '/provider/list', 'color': 'text-warning'},
    ],
    'WholesaleBuyer': [
        {'category': 'Consultar Productos', 'icon': 'fas fa-search', 'url': '/wholesale/', 'color': 'text-success'},
    ],
}


def get_dashboard_for_user(user):
    """Get dashboard cards based on user role"""
    if not user.is_authenticated:
        return None
    
    user_roles = _canonical_roles(user.groups.values_list('name', flat=True))
    
    for role in user_roles:
        if role in ROLE_FEATURES:
            return ROLE_FEATURES[role]
    
    return ROLE_FEATURES.get('Admin')


def get_menu_for_user(user):
    """Get menu items based on user role"""
    if not user.is_authenticated:
        return None
    
    user_roles = _canonical_roles(user.groups.values_list('name', flat=True))
    
    for role in user_roles:
        if role in MENU_STRUCTURE:
            return MENU_STRUCTURE[role]
    
    return MENU_STRUCTURE.get('Admin')


def _get_allowed_cards(user):
    """Return the allowed dashboard cards for the user, deduplicated by URL."""
    dashboard = get_dashboard_for_user(user)
    if not dashboard:
        return []
    seen = set()
    cards = []
    for section in dashboard.get('cards', []):
        for item in section.get('items', []):
            url = item.get('url')
            if not url or url in seen:
                continue
            seen.add(url)
            cards.append(dict(item))
    return cards


def get_allowed_card_urls(user):
    """URL set allowed for the user's current dashboard role."""
    return {card['url'] for card in _get_allowed_cards(user)}


def get_most_used_cards(user, limit=8):
    """Top used cards for this user (fallback: original dashboard order)."""
    if not user.is_authenticated:
        return []
    cards = _get_allowed_cards(user)
    if not cards:
        return []

    from crm.models import UserCardAccess
    usage = {
        record.card_url: record
        for record in UserCardAccess.objects.filter(
            user=user, card_url__in=[card['url'] for card in cards]
        )
    }

    def sort_key(pair):
        index, card = pair
        record = usage.get(card['url'])
        count = record.access_count if record else 0
        last = record.last_accessed.timestamp() if record and record.last_accessed else 0
        return (-count, -last, index)

    ranked = [card for _, card in sorted(enumerate(cards), key=sort_key)]
    return ranked[:limit]


def get_remaining_dashboard_sections(user, top_cards):
    """Dashboard sections filtered to cards not already shown in the top list."""
    dashboard = get_dashboard_for_user(user)
    if not dashboard:
        return []
    top_urls = {card['url'] for card in top_cards}
    seen = set()
    sections = []
    for section in dashboard.get('cards', []):
        items = []
        for item in section.get('items', []):
            url = item.get('url')
            if not url or url in top_urls or url in seen:
                continue
            seen.add(url)
            items.append(dict(item))
        if items:
            sections.append({'category': section.get('category', ''), 'items': items})
    return sections


def get_store_display_context():
    """Return store name/address/phone for views that render without request context."""
    from django.conf import settings
    from im.models import StoreProfile
    fallback_name = getattr(settings, 'STORE_NAME', '') or 'Ferretería León'
    try:
        profile = StoreProfile.load()
        return {
            'store_name': (profile.name or fallback_name).strip(),
            'store_address': (profile.address or '').strip(),
            'store_phone': (profile.phone or '').strip(),
        }
    except Exception:
        return {'store_name': fallback_name, 'store_address': '', 'store_phone': ''}
