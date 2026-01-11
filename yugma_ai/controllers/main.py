from odoo import http
from odoo.http import request
import json


class YugmaAIWebhook(http.Controller):
    """Webhook controller for FastAPI integration"""
    
    @http.route('/api/webhooks/fastapi/usage', type='json', auth='public', methods=['POST'], csrf=False)
    def webhook_usage_update(self, **kw):
        """Receive usage update from FastAPI"""
        data = request.jsonrequest
        
        # Validate webhook secret
        secret = request.httprequest.headers.get('X-Webhook-Secret')
        ICP = request.env['ir.config_parameter'].sudo()
        expected_secret = ICP.get_param('yugma_ai.webhook_secret', 'adf0ec7a5750a02cebb5fbf67781d8471aaae31bf72bfea240e5e4233075c5df')
        
        if secret != expected_secret:
            return {'error': 'Invalid secret'}
        
        # Find license by key
        license_key = data.get('license_key')
        if not license_key:
            return {'error': 'Missing license_key'}
        
        License = request.env['yugma.api.license'].sudo()
        license = License.search([('license_key', '=', license_key)], limit=1)
        
        if not license:
            return {'error': 'License not found'}
        
        # Update usage stats
        license.write({
            'total_requests': license.total_requests + data.get('requests', 0),
            'total_input_tokens': license.total_input_tokens + data.get('input_tokens', 0),
            'total_output_tokens': license.total_output_tokens + data.get('output_tokens', 0),
            'last_used': data.get('timestamp'),
        })
        
        # Deduct credits if token-based
        tokens_used = data.get('input_tokens', 0) + data.get('output_tokens', 0)
        if license.credit_balance > 0:
            license.credit_balance = max(0, license.credit_balance - tokens_used)
        
        return {'status': 'ok'}
