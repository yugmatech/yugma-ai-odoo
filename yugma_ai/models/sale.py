from odoo import models, fields, api
import logging
import re

_logger = logging.getLogger(__name__)


class SaleOrder(models.Model):
    _inherit = 'sale.order'
    
    # Link to API license for credit packages
    api_license_id = fields.Many2one(
        'yugma.api.license',
        string='API License',
        domain="[('partner_id', '=', partner_id), ('is_active', '=', True)]",
        help='API key to add credits to when this order is paid',
        copy=False,
    )
    
    credits_added = fields.Boolean(
        string='Credits Added',
        default=False,
        help='Whether credits have already been added for this order',
        copy=False,
    )
    
    @api.onchange('partner_id')
    def _onchange_partner_for_api_license(self):
        """Reset API license when partner changes"""
        if self.partner_id:
            # Find first active license for the partner
            license = self.env['yugma.api.license'].sudo().search([
                ('partner_id', '=', self.partner_id.id),
                ('is_active', '=', True)
            ], limit=1)
            if license:
                self.api_license_id = license
            else:
                self.api_license_id = False
        else:
            self.api_license_id = False
    
    @api.onchange('order_line')
    def _onchange_order_line_for_api_license(self):
        """Auto-assign API license when credit products are added"""
        if not self.api_license_id and self.partner_id:
            # Check if any line has a credit product
            has_credit_product = False
            for line in self.order_line:
                if line.product_id and line.product_id.default_code:
                    if line.product_id.default_code.startswith('CREDIT-'):
                        has_credit_product = True
                        break
            
            if has_credit_product:
                # Find first active license for the partner
                license = self.env['yugma.api.license'].sudo().search([
                    ('partner_id', '=', self.partner_id.id),
                    ('is_active', '=', True)
                ], limit=1)
                if license:
                    self.api_license_id = license
    
    def action_confirm(self):
        """Override to auto-assign API license before confirmation for portal orders"""
        for order in self:
            # Auto-assign license if not set and order has credit products
            if not order.api_license_id and order._has_api_credit_products():
                license = self.env['yugma.api.license'].sudo().search([
                    ('partner_id', '=', order.partner_id.id),
                    ('is_active', '=', True)
                ], limit=1)
                
                # Auto-create if none exists
                if not license:
                    license = self.env['yugma.api.license'].sudo().create({
                        'partner_id': order.partner_id.id,
                        'name': 'Default API Key',
                        'is_active': True,
                        'credit_balance': 0,
                        'max_requests_per_minute': 10,
                        'max_requests_per_day': 1000,
                    })
                    _logger.info(f"Auto-created license for {order.partner_id.name} from portal order {order.name}")
                
                order.api_license_id = license
        
        return super().action_confirm()
    
    def _get_credit_amount_from_product(self, product):
        """Extract credit amount from product code (e.g., CREDIT-100 -> 100)"""
        if not product.default_code:
            return 0
        
        # Match CREDIT-XX pattern
        match = re.match(r'CREDIT-(\d+)', product.default_code)
        if match:
            return float(match.group(1))
        return 0
    
    def _has_api_credit_products(self):
        """Check if order contains API credit products"""
        for line in self.order_line:
            if line.product_id and line.product_id.default_code:
                if line.product_id.default_code.startswith('CREDIT-'):
                    return True
        return False
    
    def action_add_credits_to_license(self):
        """Manually add credits to the selected API license - can be called from button"""
        for order in self:
            if order.credits_added:
                _logger.info(f"Credits already added for order {order.name}")
                continue
                
            if not order._has_api_credit_products():
                continue
            
            license = order.api_license_id
            
            # Auto-assign to first active license if none selected
            if not license:
                license = self.env['yugma.api.license'].sudo().search([
                    ('partner_id', '=', order.partner_id.id),
                    ('is_active', '=', True)
                ], limit=1)
                
                # Auto-create a license if customer has none
                if not license:
                    license = self.env['yugma.api.license'].sudo().create({
                        'partner_id': order.partner_id.id,
                        'name': 'Default API Key',
                        'is_active': True,
                        'credit_balance': 0,
                        'max_requests_per_minute': 10,
                        'max_requests_per_day': 1000,
                    })
                    _logger.info(f"Auto-created license for {order.partner_id.name} from order {order.name}")
                
                # Update order with the selected/created license
                order.api_license_id = license
            
            if not license:
                continue
            
            total_credits = 0
            for line in order.order_line:
                if line.product_id and line.product_id.default_code:
                    credits = self._get_credit_amount_from_product(line.product_id)
                    # Multiply by quantity
                    total_credits += credits * line.product_uom_qty
            
            if total_credits > 0:
                balance_before = license.credit_balance
                new_balance = balance_before + total_credits
                
                # Update Odoo
                license.with_context(skip_sync=True).write({
                    'credit_balance': new_balance,
                    'total_credits_purchased': license.total_credits_purchased + total_credits,
                })
                
                # Find related invoice
                invoice = self.env['account.move'].search([
                    ('invoice_line_ids.sale_line_ids.order_id', '=', order.id),
                    ('move_type', '=', 'out_invoice'),
                ], limit=1)
                
                # Create credit history record
                self.env['yugma.credit.history'].sudo().create({
                    'license_id': license.id,
                    'credits_added': total_credits,
                    'balance_before': balance_before,
                    'balance_after': new_balance,
                    'sale_order_id': order.id,
                    'invoice_id': invoice.id if invoice else False,
                    'source': 'purchase',
                    'notes': f'Credits from order {order.name}',
                })
                
                # Mark credits as added
                order.credits_added = True
                
                # Sync to FastAPI
                license._sync_credit_balance_to_fastapi(new_balance)
                
                _logger.info(f"Added {total_credits} credits to license {license.license_key} from order {order.name}")
        
        return True


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'
    
    @api.onchange('product_id')
    def _onchange_product_for_api_credits(self):
        """When adding API credit product, suggest setting license if not set"""
        if self.product_id and self.product_id.default_code:
            if self.product_id.default_code.startswith('CREDIT-'):
                # Check if order has a license set
                if not self.order_id.api_license_id:
                    # Find first active license for the partner
                    partner = self.order_id.partner_id
                    if partner:
                        license = self.env['yugma.api.license'].sudo().search([
                            ('partner_id', '=', partner.id),
                            ('is_active', '=', True)
                        ], limit=1)
                        if license:
                            self.order_id.api_license_id = license


class AccountMove(models.Model):
    """Handle credit assignment when invoice is paid"""
    _inherit = 'account.move'
    
    api_license_id = fields.Many2one(
        'yugma.api.license',
        string='API License',
        related='line_ids.sale_line_ids.order_id.api_license_id',
        readonly=True,
        store=False,
    )
    
    def _compute_payment_state(self):
        """Override to add credits when invoice becomes paid"""
        # Get old payment states before computation
        old_states = {move.id: move.payment_state for move in self}
        
        # Call parent computation
        result = super()._compute_payment_state()
        
        # Check for payment state changes to paid
        for move in self:
            old_state = old_states.get(move.id)
            new_state = move.payment_state
            
            if old_state != new_state and new_state in ('paid', 'in_payment'):
                if move.move_type == 'out_invoice':
                    _logger.info(f"Invoice {move.name} payment_state changed from {old_state} to {new_state}")
                    self._add_credits_for_paid_invoice(move)
        
        return result
    
    def _add_credits_for_paid_invoice(self, move):
        """Add credits to license when invoice is paid"""
        _logger.info(f"_add_credits_for_paid_invoice called for {move.name}")
        # Find related sale orders
        sale_orders = move.invoice_line_ids.mapped('sale_line_ids.order_id')
        _logger.info(f"Found {len(sale_orders)} related sale orders")
        for order in sale_orders:
            _logger.info(f"Order {order.name}: has_credit_products={order._has_api_credit_products()}, credits_added={order.credits_added}, license={order.api_license_id.name if order.api_license_id else None}")
            if order._has_api_credit_products() and not order.credits_added:
                order.action_add_credits_to_license()
