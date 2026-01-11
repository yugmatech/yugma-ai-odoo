"""SSO Controller for FastAPI Admin Access

Generates signed tokens for Odoo admins to access FastAPI admin dashboard
without needing to enter the admin key manually.
"""
import hmac
import hashlib
import time
import json
import base64
from odoo import http
from odoo.http import request


class FastAPISSO(http.Controller):
    """Controller for Odoo → FastAPI SSO authentication"""
    
    @http.route('/yugma_ai/sso/fastapi_admin', type='http', auth='user', website=False)
    def fastapi_admin_sso(self, **kw):
        """Generate SSO token and redirect to FastAPI admin"""
        # Only allow admin users
        if not request.env.user.has_group('base.group_system'):
            return request.redirect('/web')
        
        # Get shared secret from system parameters (must match FastAPI's SSO_SECRET)
        ICP = request.env['ir.config_parameter'].sudo()
        sso_secret = ICP.get_param('yugma_ai.sso_secret', '0f00a5981b5701395ce7696fcd5e1ac7a6919ee837a575af8782f4879a1abb75')
        fastapi_url = ICP.get_param('yugma_ai.fastapi_url', 'https://ai.yugmatech.com')
        
        # Create token payload
        payload = {
            'user': request.env.user.login,
            'name': request.env.user.name,
            'ts': int(time.time()),
            'exp': int(time.time()) + 300,  # 5 minute expiry
        }
        
        # Encode payload
        payload_json = json.dumps(payload)
        payload_b64 = base64.urlsafe_b64encode(payload_json.encode()).decode()
        
        # Create HMAC signature using SSO secret
        signature = hmac.new(
            sso_secret.encode(),
            payload_b64.encode(),
            hashlib.sha256
        ).hexdigest()
        
        # Create token
        token = f"{payload_b64}.{signature}"
        
        # Redirect to FastAPI with token
        redirect_url = f"{fastapi_url}/admin/sso?token={token}"
        return request.redirect(redirect_url)
