#!/usr/bin/env python3
"""
Web Campus - Vercel Serverless Function API Entrypoint
Routes all /api/* requests to gems_client logic.
"""

import sys
import os
import json
import urllib.parse
from http.server import BaseHTTPRequestHandler
from datetime import datetime, timezone

# Ensure parent directory is on sys.path for gems_client import
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)
if PARENT_DIR not in sys.path:
    sys.path.insert(0, PARENT_DIR)

import gems_client
import analytics_db


class handler(BaseHTTPRequestHandler):
    """Vercel Python serverless handler."""

    def _set_headers(self, status=200, content_type='application/json', extra_headers=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization, X-Admin-Key')
        self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()

    def _get_cookie(self, name):
        cookie_header = self.headers.get('Cookie', '')
        for part in cookie_header.split(';'):
            part = part.strip()
            if '=' not in part:
                continue
            k, v = part.split('=', 1)
            if k.strip() == name:
                return v.strip().strip('"')
        return ''

    def _is_admin_request(self, query):
        provided_key = query.get('key', [''])[0] or self.headers.get('X-Admin-Key', '')
        if analytics_db.is_authorized(provided_key):
            return True, provided_key
        session_token = self._get_cookie('mits_admin_session')
        if session_token and analytics_db.verify_session_token(session_token):
            return True, ''
        return False, ''

    def do_OPTIONS(self):
        self._set_headers(200, 'text/plain')
        self.wfile.write(b'OK')

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path.endswith('/api/status') or path == '/api/status':
            self._set_headers(200)
            res = {
                'status': 'online',
                'app': 'MITS CAMPUS WEB',
                'description': 'Smart College Attendance & Timetable Portal',
                'environment': 'Vercel Serverless Cloud',
                'version': '1.0.0',
                'timestamp': datetime.now(timezone.utc).isoformat()
            }
            self.wfile.write(json.dumps(res).encode('utf-8'))
            return

        elif path.endswith('/api/network-info') or path == '/api/network-info':
            self._set_headers(200)
            res = {
                'success': True,
                'cloud': True,
                'message': 'Running on permanent 24/7 cloud HTTPS'
            }
            self.wfile.write(json.dumps(res).encode('utf-8'))
            return

        elif path.endswith('/api/demo') or path == '/api/demo':
            target_str = query.get('target', ['75'])[0]
            try:
                target_pct = float(target_str)
            except ValueError:
                target_pct = 75.0
            analytics_db.log_event('demo', user_agent=self.headers.get('User-Agent', ''))
            data = gems_client.get_demo_student_data(target_pct=target_pct)
            self._set_headers(200)
            self.wfile.write(json.dumps(data).encode('utf-8'))
            return

        elif path == '/api/stats':
            ok, _ = self._is_admin_request(query)
            if not ok:
                self._set_headers(401)
                self.wfile.write(json.dumps({'success': False, 'error': 'Invalid or missing admin credentials'}).encode('utf-8'))
                return
            stats = analytics_db.get_stats()
            self._set_headers(200)
            self.wfile.write(json.dumps(stats).encode('utf-8'))
            return

        elif path in ('/admin', '/admin/'):
            if query.get('logout', [''])[0] == '1':
                self.send_response(303)
                self.send_header('Location', '/admin')
                self.send_header('Set-Cookie', 'mits_admin_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0')
                self.end_headers()
                return
            ok, key_used = self._is_admin_request(query)
            if not ok:
                page = analytics_db.render_admin_login_html()
                self._set_headers(200, 'text/html; charset=utf-8')
                self.wfile.write(page.encode('utf-8'))
                return
            stats = analytics_db.get_stats()
            page = analytics_db.render_admin_html(stats, key_used)
            self._set_headers(200, 'text/html; charset=utf-8')
            self.wfile.write(page.encode('utf-8'))
            return

        self._set_headers(404)
        self.wfile.write(json.dumps({'error': 'Endpoint not found'}).encode('utf-8'))

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length) if content_length > 0 else b'{}'

        if path in ('/admin', '/admin/'):
            form = urllib.parse.parse_qs(post_data.decode('utf-8', errors='ignore'))
            admin_user = form.get('username', [''])[0]
            admin_pass = form.get('password', [''])[0]
            if analytics_db.verify_admin_credentials(admin_user, admin_pass):
                token = analytics_db.create_session_token()
                self.send_response(303)
                self.send_header('Location', '/admin')
                self.send_header('Set-Cookie', f'mits_admin_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400')
                self.end_headers()
            else:
                page = analytics_db.render_admin_login_html("Invalid admin username or password.")
                self._set_headers(401, 'text/html; charset=utf-8')
                self.wfile.write(page.encode('utf-8'))
            return

        try:
            body = json.loads(post_data.decode('utf-8')) if post_data else {}
        except Exception:
            body = {}

        if path == '/api/admin-login':
            admin_user = str(body.get('username', '')).strip()
            admin_pass = str(body.get('password', ''))
            if analytics_db.verify_admin_credentials(admin_user, admin_pass):
                token = analytics_db.create_session_token()
                self._set_headers(
                    200,
                    extra_headers=[
                        ('Set-Cookie', f'mits_admin_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400')
                    ],
                )
                self.wfile.write(json.dumps({'success': True, 'redirect': '/admin'}).encode('utf-8'))
            else:
                self._set_headers(401)
                self.wfile.write(json.dumps({'success': False, 'error': 'Invalid admin username or password.'}).encode('utf-8'))
            return

        if path.endswith('/api/login') or path == '/api/login':
            username = body.get('username', '').strip()
            password = str(body.get('password', ''))
            target_pct = float(body.get('target', body.get('targetPercentage', 75)))

            if not username or not password:
                self._set_headers(400)
                self.wfile.write(json.dumps({
                    'success': False,
                    'error': 'Username and password required'
                }).encode('utf-8'))
                return

            try:
                client = gems_client.WebCampusGemsClient()
                data = client.scrape_full_data(username, password, target_pct=target_pct)
                if data and data.get('success'):
                    analytics_db.log_event(
                        'login_success',
                        username=username.upper(),
                        student_name=data.get('student', {}).get('name', ''),
                        overall_pct=data.get('overallAttendance', {}).get('percentage'),
                        user_agent=self.headers.get('User-Agent', ''),
                    )
                    self._set_headers(200)
                    self.wfile.write(json.dumps({
                        'success': True,
                        'sessionId': username.upper(),
                        'data': data
                    }).encode('utf-8'))
                else:
                    analytics_db.log_event(
                        'login_failed',
                        username=username,
                        user_agent=self.headers.get('User-Agent', ''),
                    )
                    self._set_headers(401)
                    self.wfile.write(json.dumps({
                        'success': False,
                        'error': client.last_error or 'Invalid credentials or GEMS server unavailable.'
                    }).encode('utf-8'))
            except Exception as e:
                self._set_headers(500)
                self.wfile.write(json.dumps({
                    'success': False,
                    'error': str(e)
                }).encode('utf-8'))
            return

        elif path.endswith('/api/simulate') or path == '/api/simulate':
            target_pct = float(body.get('target', body.get('targetPercentage', 75)))
            attendance_list = body.get('attendance', [])
            modifications = body.get('modifications', {})

            simulated = []
            tot_att_off = 0
            tot_cond_off = 0

            for s in attendance_list:
                code = s.get('code', '')
                base_att = int(s.get('attended', 0))
                base_cond = int(s.get('conducted', 0))

                mod = modifications.get(code, {})
                add_attend = int(mod.get('attend', 0))
                add_bunk = int(mod.get('bunk', 0))

                new_att = base_att + add_attend
                new_cond = base_cond + add_attend + add_bunk

                insights = gems_client.calculate_attendance_insights(new_att, new_cond, target_pct)

                item = dict(s)
                item['attended'] = new_att
                item['conducted'] = new_cond
                item['percentage'] = insights['percentage']
                item['safeBunks'] = insights['safeBunks']
                item['classesNeeded'] = insights['classesNeeded']
                item['badgeColor'] = insights['badgeColor']
                item['message'] = insights['message']
                item['deltaPct'] = round(insights['percentage'] - s.get('percentage', 0), 2)
                simulated.append(item)

                is_tt = code.upper() in ['TECHNICALTRAINING', 'APTITUDE', 'SOFTSKILLS', 'TT']
                if not is_tt:
                    tot_att_off += new_att
                    tot_cond_off += new_cond

            off_subs = [s for s in simulated if s.get('code', '').upper() not in ['TECHNICALTRAINING', 'APTITUDE', 'SOFTSKILLS', 'TT']]
            off_pct = round(sum(s['percentage'] for s in off_subs) / len(off_subs), 2) if off_subs else 0.0

            res = {
                'success': True,
                'simulatedAttendance': simulated,
                'overallOfficialPct': off_pct,
                'totalAttended': tot_att_off,
                'totalConducted': tot_cond_off
            }
            self._set_headers(200)
            self.wfile.write(json.dumps(res).encode('utf-8'))
            return

        self._set_headers(404)
        self.wfile.write(json.dumps({'error': 'Endpoint not found'}).encode('utf-8'))
