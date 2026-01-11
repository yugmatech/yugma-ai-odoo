{
    'name': 'Yugma AI Platform',
    'version': '19.0.1.0.0',
    'category': 'Website',
    'summary': 'AI API Platform with Customer Portal, Credits & Usage Tracking',
    'description': """
        Yugma AI Platform
        =================
        - Customer portal for API management
        - API credit packages and top-up
        - Usage tracking and dashboard
        - Integration with FastAPI gateway
    """,
    'author': 'Yugma Tech',
    'website': 'https://ai.yugmatech.com',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'website',
        'website_sale',
        'portal',
        'sale',
        'account',
    ],
    'data': [
        'security/ir.model.access.csv',
        'data/product_data.xml',
        'views/menu_views.xml',
        'views/api_license_views.xml',
        'views/gateway_views.xml',
        'views/sale_views.xml',
        'views/portal_templates.xml',
        'views/checkout_templates.xml',
        'views/website_templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'yugma_ai/static/src/css/portal.css',
        ],
    },
    'installable': True,
    'application': True,
    'auto_install': False,
}
