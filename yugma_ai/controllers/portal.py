from odoo import http
from odoo.http import request
from odoo.addons.portal.controllers.portal import CustomerPortal
import json


class YugmaAIPortal(CustomerPortal):
    """Customer Portal for Yugma AI API Management"""
    
    def _prepare_home_portal_values(self, counters):
        """Add API license count to portal home"""
        values = super()._prepare_home_portal_values(counters)
        
        if 'api_license_count' in counters:
            partner = request.env.user.partner_id
            values['api_license_count'] = request.env['yugma.api.license'].sudo().search_count([
                ('partner_id', '=', partner.id)
            ])
        
        return values
    
    @http.route(['/my/api', '/my/api/page/<int:page>'], type='http', auth='user', website=True)
    def portal_my_api_licenses(self, page=1, **kw):
        """Customer API Dashboard"""
        partner = request.env.user.partner_id
        License = request.env['yugma.api.license'].sudo()
        
        # Get customer's licenses
        licenses = License.search([('partner_id', '=', partner.id)])
        
        # Calculate totals
        total_credits = sum(l.credit_balance for l in licenses)
        total_requests = sum(l.total_requests for l in licenses)
        
        values = {
            'page_name': 'api_dashboard',
            'licenses': licenses,
            'total_credits': total_credits,
            'total_requests': total_requests,
        }
        
        return request.render('yugma_ai.portal_my_api_dashboard', values)
    
    @http.route('/my/api/license/<int:license_id>', type='http', auth='user', website=True)
    def portal_api_license_detail(self, license_id, **kw):
        """License detail page with per-request usage logs"""
        import requests as http_requests
        
        partner = request.env.user.partner_id
        license = request.env['yugma.api.license'].sudo().search([
            ('id', '=', license_id),
            ('partner_id', '=', partner.id)
        ], limit=1)
        
        if not license:
            return request.redirect('/my/api')
        
        # Fetch real-time stats and usage logs from FastAPI
        usage_logs = []
        fastapi_stats = {
            'credit_balance': license.credit_balance or 0,  # Fallback to Odoo
            'total_requests': license.total_requests or 0,
            'total_input_tokens': license.total_input_tokens or 0,
            'total_output_tokens': license.total_output_tokens or 0,
        }
        
        if license.fastapi_license_id:
            try:
                ICP = request.env['ir.config_parameter'].sudo()
                fastapi_url = ICP.get_param('yugma_ai.fastapi_url', 'http://127.0.0.1:8100')
                admin_key = ICP.get_param('yugma_ai.fastapi_admin_key', '')
                headers = {'X-Admin-Key': admin_key}
                
                # Fetch usage logs
                logs_response = http_requests.get(
                    f"{fastapi_url}/api/admin/licenses/{license.fastapi_license_id}/logs",
                    headers=headers,
                    params={'limit': 50},
                    timeout=10
                )
                
                if logs_response.status_code == 200:
                    data = logs_response.json()
                    usage_logs = data.get('logs', [])
                
                # Fetch real-time license stats (credit_balance, request count)
                stats_response = http_requests.get(
                    f"{fastapi_url}/api/admin/licenses/{license.fastapi_license_id}",
                    headers=headers,
                    timeout=10
                )
                
                if stats_response.status_code == 200:
                    license_data = stats_response.json()
                    fastapi_stats['credit_balance'] = license_data.get('credit_balance') or 0
                    
                    # Calculate total requests and tokens from logs
                    if usage_logs:
                        fastapi_stats['total_requests'] = len(usage_logs)
                        fastapi_stats['total_input_tokens'] = sum(log.get('input_tokens', 0) for log in usage_logs)
                        fastapi_stats['total_output_tokens'] = sum(log.get('output_tokens', 0) for log in usage_logs)
                        
            except Exception as e:
                pass  # Use Odoo fallback values on error
        
        values = {
            'page_name': 'api_license_detail',
            'license': license,
            'usage_logs': usage_logs,
            'fastapi_stats': fastapi_stats,  # Real-time stats from FastAPI
        }
        
        return request.render('yugma_ai.portal_api_license_detail', values)
    
    @http.route('/my/api/license/<int:license_id>/copy-key', type='json', auth='user')
    def portal_copy_api_key(self, license_id, **kw):
        """Return full API key for copying"""
        partner = request.env.user.partner_id
        license = request.env['yugma.api.license'].sudo().search([
            ('id', '=', license_id),
            ('partner_id', '=', partner.id)
        ], limit=1)
        
        if not license:
            return {'error': 'License not found'}
        
        return {'key': license.license_key}
