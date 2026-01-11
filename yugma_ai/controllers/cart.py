from odoo import http
from odoo.http import request
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.controllers.cart import Cart
import logging

_logger = logging.getLogger(__name__)


class YugmaWebsiteSale(WebsiteSale):
    """Extend website sale to handle API license selection"""
    
    @http.route(['/shop/credits/<int:license_id>'], type='http', auth="user", website=True)
    def shop_with_license(self, license_id, **kw):
        """Redirect to shop with license ID saved in session"""
        _logger.info(f"shop_with_license called with license_id={license_id}")
        
        # Verify license belongs to the user
        license = request.env['yugma.api.license'].sudo().search([
            ('id', '=', license_id),
            ('partner_id', '=', request.env.user.partner_id.id),
            ('is_active', '=', True)
        ], limit=1)
        
        if license:
            # Store in session for later use
            request.session['api_credit_license_id'] = license.id
            _logger.info(f"License {license.id} stored in session")
        else:
            _logger.warning(f"License {license_id} not found for user")
        
        return request.redirect('/shop')

    @http.route(['/shop/cart/set_license'], type='http', auth="user", website=True, methods=['POST'])
    def cart_set_license(self, license_id=None, **kw):
        """Set API license for the current cart"""
        sale_order = request.cart
        
        if sale_order and license_id:
            try:
                license_id = int(license_id)
                # Verify license belongs to the user
                license = request.env['yugma.api.license'].sudo().search([
                    ('id', '=', license_id),
                    ('partner_id', '=', request.env.user.partner_id.id),
                    ('is_active', '=', True)
                ], limit=1)
                
                if license:
                    sale_order.sudo().write({'api_license_id': license.id})
            except (ValueError, TypeError):
                pass
        
        return request.redirect('/shop/cart')
    
    @http.route(['/shop/cart/create_license'], type='http', auth="user", website=True, methods=['POST'])
    def cart_create_license(self, key_name=None, **kw):
        """Create a new API license and set it for the current cart"""
        partner = request.env.user.partner_id
        sale_order = request.cart
        
        if not key_name:
            key_name = 'API Key'
        
        # Create new license
        license = request.env['yugma.api.license'].sudo().create({
            'partner_id': partner.id,
            'name': key_name,
            'is_active': True,
            'credit_balance': 0,
            'max_requests_per_minute': 10,
            'max_requests_per_day': 1000,
        })
        
        # Set it on the order
        if sale_order:
            sale_order.sudo().write({'api_license_id': license.id})
        
        return request.redirect('/shop/cart')

    def _is_credit_product(self, product):
        """Check if a product is a credit product"""
        if product and product.default_code:
            return product.default_code.startswith('CREDIT-')
        return False

    def _cart_has_credit_products(self, order):
        """Check if cart has credit products"""
        if not order:
            return False
        for line in order.order_line:
            if self._is_credit_product(line.product_id):
                return True
        return False

    @http.route()
    def cart_update_json(self, product_id, line_id=None, add_qty=None, set_qty=None, **kw):
        """Override cart update to limit credit products to qty 1"""
        product = request.env['product.product'].browse(product_id)
        
        # For credit products, limit quantity to 1
        if self._is_credit_product(product):
            if add_qty is not None and add_qty > 1:
                add_qty = 1
            if set_qty is not None and set_qty > 1:
                set_qty = 1
            
            # Check if already in cart - prevent adding more
            order = request.cart
            if order:
                for line in order.order_line:
                    if line.product_id.id == product_id:
                        # Already in cart, don't add more
                        if add_qty:
                            set_qty = 1
                            add_qty = None
        
        return super().cart_update_json(product_id, line_id=line_id, add_qty=add_qty, set_qty=set_qty, **kw)

    @http.route()
    def shop_checkout(self, try_skip_step=None, **query_params):
        """Override checkout to require API key selection for credit orders"""
        order = request.cart
        
        if order and self._cart_has_credit_products(order):
            if not order.api_license_id:
                # Redirect back to cart with error message
                return request.redirect('/shop/cart?error=api_key_required')
        
        return super().shop_checkout(try_skip_step=try_skip_step, **query_params)


class YugmaCart(Cart):
    """Extend Cart controller to auto-set API license from session"""
    
    def _cart_values(self, **post):
        """Hook to set API license from session when viewing cart"""
        values = super()._cart_values(**post)
        
        # Check if user is logged in
        if request.env.user and not request.env.user._is_public():
            partner = request.env.user.partner_id
            order_sudo = request.cart
            
            session_license_id = request.session.get('api_credit_license_id')
            _logger.info(f"_cart_values: session_license_id={session_license_id}, order={order_sudo.name if order_sudo else None}")
            
            if order_sudo:
                # Check if order has credit products
                has_credit_products = False
                for line in order_sudo.order_line:
                    if line.product_id and line.product_id.default_code:
                        if line.product_id.default_code.startswith('CREDIT-'):
                            has_credit_products = True
                            break
                
                _logger.info(f"_cart_values: has_credit_products={has_credit_products}, current_license={order_sudo.api_license_id.id if order_sudo.api_license_id else None}")
                
                # Auto-set license from session if not already set
                if has_credit_products and not order_sudo.api_license_id and session_license_id:
                    license = request.env['yugma.api.license'].sudo().search([
                        ('id', '=', session_license_id),
                        ('partner_id', '=', partner.id),
                        ('is_active', '=', True)
                    ], limit=1)
                    if license:
                        order_sudo.sudo().write({'api_license_id': license.id})
                        _logger.info(f"_cart_values: Set license {license.id} on order {order_sudo.name}")
                        # Clear session after use
                        request.session.pop('api_credit_license_id', None)
                
                # Add license data to context
                licenses = request.env['yugma.api.license'].sudo().search([
                    ('partner_id', '=', partner.id),
                    ('is_active', '=', True)
                ])
                values['api_licenses'] = licenses
                values['has_credit_products'] = has_credit_products
                values['selected_license_id'] = order_sudo.api_license_id.id if order_sudo.api_license_id else False
                
                # Check for error message
                if request.httprequest.args.get('error') == 'api_key_required':
                    values['api_key_error'] = True
        
        return values
