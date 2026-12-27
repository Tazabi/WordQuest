# api.py
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request, session
from extensions import db
from data_models import Event


api = Blueprint('admin_api', __name__, url_prefix='/api/admin')

@api.route('/admin_events')
def list_events():
    if not session.get('is_admin'):
        return jsonify({'error': 'unauthorized'}), 401

    q = Event.query
    if (from_date := request.args.get('from')):
        q = q.filter(Event.ts >= datetime.fromisoformat(from_date))
    if (to_date := request.args.get('to')):
        # включительно до конца дня
        q = q.filter(Event.ts < datetime.fromisoformat(to_date) + timedelta(days=1))
    if (email := request.args.get('email')):
        q = q.filter(Event.email.ilike(f'%{email.strip()}%'))
    if (types := request.args.getlist('type')):
        q = q.filter(Event.type.in_(types))

    q = q.order_by(Event.ts.desc()).limit(5000)   # разумный потолок
    events = q.all()

    emails = sorted({e.email for e in events})
    return jsonify({
        'events': [e.to_dict() for e in events],
        'emails': emails,
    })


@api.route('/admin_login', methods=['POST'])
def admin_login():
    import os
    data = request.get_json(silent=True) or {}
    if data.get('password') == os.environ['ADMIN_PASSWORD']:
        session['is_admin'] = True
        session.permanent = True
        return jsonify({'ok': True})
    return jsonify({'error': 'bad password'}), 401


@api.route('/admin_logout', methods=['POST'])
def admin_logout():
    session.pop('is_admin', None)
    return jsonify({'ok': True})