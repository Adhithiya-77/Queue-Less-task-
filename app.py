from flask import Flask, jsonify, render_template, request, session, redirect, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db, init_db
from datetime import date
import os

app = Flask(__name__)
app.secret_key = os.environ.get('QUEUELESS_SECRET', 'change-this-local-secret')
init_db()


def current_user():
    if 'user_id' not in session:
        return None
    db = get_db()
    user = db.execute('SELECT id, name, email, role FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    db.close()
    return user


def login_required(role=None):
    user = current_user()
    if not user:
        return jsonify({'error': 'Authentication required'}), 401
    if role and user['role'] != role:
        return jsonify({'error': 'Not authorized'}), 403
    return None


def json_row(row):
    return dict(row) if row else None


def today():
    return date.today().isoformat()


@app.route('/')
def index():
    db = get_db()
    services = db.execute("SELECT id, service_name, description FROM services WHERE status='Active'").fetchall()
    db.close()
    return render_template('index.html', services=services, user=current_user())


@app.route('/login')
def login_page():
    return render_template('login.html')


@app.route('/register')
def register_page():
    return render_template('register.html')


@app.route('/dashboard')
def customer_dashboard():
    user = current_user()
    if not user:
        return redirect(url_for('login_page'))
    if user['role'] != 'customer':
        return redirect(url_for('provider_dashboard'))
    return render_template('customer_dashboard.html', user=user)


@app.route('/ticket')
def ticket_page():
    user = current_user()
    if not user:
        return redirect(url_for('login_page'))
    return render_template('ticket.html', user=user)


@app.route('/provider')
def provider_dashboard():
    user = current_user()
    if not user:
        return redirect(url_for('login_page'))
    if user['role'] != 'provider':
        return redirect(url_for('customer_dashboard'))
    return render_template('provider_dashboard.html', user=user)


@app.route('/api/register', methods=['POST'])
def register():
    data = request.get_json(silent=True) or request.form
    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    role = data.get('role', 'customer')
    if role not in ('customer', 'provider'):
        return jsonify({'error': 'Invalid account role'}), 400
    if not name or len(password) < 6 or '@' not in email:
        return jsonify({'error': 'Enter a name, valid email, and password of at least 6 characters'}), 400
    db = get_db()
    try:
        cursor = db.execute('INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)',
                            (name, email, generate_password_hash(password), role))
        db.commit()
        session.clear()
        session['user_id'] = cursor.lastrowid
        return jsonify({'message': 'Account created', 'role': role})
    except Exception:
        return jsonify({'error': 'An account with this email already exists'}), 409
    finally:
        db.close()


@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json(silent=True) or request.form
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    db = get_db()
    user = db.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()
    db.close()
    if not user or not check_password_hash(user['password_hash'], password):
        return jsonify({'error': 'Invalid email or password'}), 401
    session.clear()
    session['user_id'] = user['id']
    return jsonify({'message': 'Logged in', 'role': user['role']})


@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'message': 'Logged out'})


@app.route('/api/me')
def me():
    user = current_user()
    if not user:
        return jsonify({'error': 'Not authenticated'}), 401
    return jsonify(json_row(user))


@app.route('/api/services')
def available_services():
    db = get_db()
    rows = db.execute("""
        SELECT s.id, s.service_name, s.description, s.average_service_time,
               s.status, u.name AS provider_name,
               (SELECT COUNT(*) FROM counters c WHERE c.service_id=s.id AND c.status='Active') AS counter_count
        FROM services s JOIN users u ON u.id=s.provider_id
        WHERE s.status='Active'
        ORDER BY s.service_name
    """).fetchall()
    db.close()
    return jsonify([dict(row) for row in rows])


@app.route('/api/services/manage', methods=['GET', 'POST'])
def manage_services():
    denied = login_required('provider')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        name = (data.get('service_name') or '').strip()
        description = (data.get('description') or '').strip()
        try:
            average = max(1, int(data.get('average_service_time', 10)))
        except (TypeError, ValueError):
            db.close()
            return jsonify({'error': 'Average service time must be a number'}), 400
        if not name:
            db.close()
            return jsonify({'error': 'Service name is required'}), 400
        cursor = db.execute('INSERT INTO services (provider_id, service_name, description, average_service_time) VALUES (?, ?, ?, ?)',
                            (user['id'], name, description, average))
        db.commit()
        service_id = cursor.lastrowid
        db.close()
        return jsonify({'message': 'Service created', 'id': service_id})
    rows = db.execute('SELECT * FROM services WHERE provider_id=? ORDER BY id DESC', (user['id'],)).fetchall()
    db.close()
    return jsonify([dict(row) for row in rows])


@app.route('/api/services/<int:service_id>', methods=['PUT', 'DELETE'])
def edit_service(service_id):
    denied = login_required('provider')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    service = db.execute('SELECT * FROM services WHERE id=? AND provider_id=?', (service_id, user['id'])).fetchone()
    if not service:
        db.close()
        return jsonify({'error': 'Service not found'}), 404
    if request.method == 'DELETE':
        active = db.execute("SELECT COUNT(*) FROM queue_entries WHERE service_id=? AND status IN ('Waiting','Called','Serving')", (service_id,)).fetchone()[0]
        if active:
            db.close()
            return jsonify({'error': 'Cannot delete a service with active queue entries'}), 400
        db.execute('DELETE FROM counters WHERE service_id=?', (service_id,))
        db.execute('DELETE FROM services WHERE id=?', (service_id,))
        db.commit()
        db.close()
        return jsonify({'message': 'Service deleted'})
    data = request.get_json(silent=True) or {}
    name = (data.get('service_name') or service['service_name']).strip()
    description = data.get('description', service['description'])
    try:
        average = max(1, int(data.get('average_service_time', service['average_service_time'])))
    except (TypeError, ValueError):
        db.close()
        return jsonify({'error': 'Average service time must be a number'}), 400
    status = data.get('status', service['status'])
    if status not in ('Active', 'Inactive'):
        db.close()
        return jsonify({'error': 'Invalid status'}), 400
    db.execute('UPDATE services SET service_name=?, description=?, average_service_time=?, status=? WHERE id=?',
               (name, description, average, status, service_id))
    db.commit()
    db.close()
    return jsonify({'message': 'Service updated'})


@app.route('/api/counters', methods=['GET', 'POST'])
def manage_counters():
    denied = login_required('provider')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        name = (data.get('counter_name') or '').strip()
        service_id = data.get('service_id')
        service = db.execute('SELECT id FROM services WHERE id=? AND provider_id=?', (service_id, user['id'])).fetchone()
        if not name or not service:
            db.close()
            return jsonify({'error': 'Valid counter name and service are required'}), 400
        cursor = db.execute('INSERT INTO counters (provider_id, service_id, counter_name) VALUES (?, ?, ?)',
                            (user['id'], service_id, name))
        db.commit()
        counter_id = cursor.lastrowid
        db.close()
        return jsonify({'message': 'Counter created', 'id': counter_id})
    rows = db.execute("""
        SELECT c.*, s.service_name FROM counters c
        JOIN services s ON s.id=c.service_id
        WHERE c.provider_id=? ORDER BY c.id DESC
    """, (user['id'],)).fetchall()
    db.close()
    return jsonify([dict(row) for row in rows])


@app.route('/api/counters/<int:counter_id>', methods=['PUT', 'DELETE'])
def edit_counter(counter_id):
    denied = login_required('provider')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    counter = db.execute('SELECT * FROM counters WHERE id=? AND provider_id=?', (counter_id, user['id'])).fetchone()
    if not counter:
        db.close()
        return jsonify({'error': 'Counter not found'}), 404
    if request.method == 'DELETE':
        active = db.execute("SELECT COUNT(*) FROM queue_entries WHERE counter_id=? AND status IN ('Waiting','Called','Serving')", (counter_id,)).fetchone()[0]
        if active:
            db.close()
            return jsonify({'error': 'Cannot delete a counter with active queue entries'}), 400
        db.execute('DELETE FROM counters WHERE id=?', (counter_id,))
        db.commit()
        db.close()
        return jsonify({'message': 'Counter deleted'})
    data = request.get_json(silent=True) or {}
    name = (data.get('counter_name') or counter['counter_name']).strip()
    status = data.get('status', counter['status'])
    service_id = data.get('service_id', counter['service_id'])
    service = db.execute('SELECT id FROM services WHERE id=? AND provider_id=?', (service_id, user['id'])).fetchone()
    if status not in ('Active', 'Inactive', 'Paused') or not service:
        db.close()
        return jsonify({'error': 'Invalid counter data'}), 400
    db.execute('UPDATE counters SET counter_name=?, status=?, service_id=? WHERE id=?',
               (name, status, service_id, counter_id))
    db.commit()
    db.close()
    return jsonify({'message': 'Counter updated'})


@app.route('/api/counters/available')
def available_counters():
    service_id = request.args.get('service_id')
    db = get_db()
    query = "SELECT c.id, c.counter_name, c.status, c.service_id, s.service_name FROM counters c JOIN services s ON s.id=c.service_id WHERE c.status='Active' AND s.status='Active'"
    params = []
    if service_id:
        query += ' AND c.service_id=?'
        params.append(service_id)
    query += ' ORDER BY c.counter_name'
    rows = db.execute(query, params).fetchall()
    db.close()
    return jsonify([dict(row) for row in rows])


@app.route('/api/queue/join', methods=['POST'])
def join_queue():
    denied = login_required('customer')
    if denied:
        return denied
    user = current_user()
    data = request.get_json(silent=True) or {}
    counter_id = data.get('counter_id')
    db = get_db()
    try:
        db.execute('BEGIN IMMEDIATE')
        counter = db.execute("""
            SELECT c.*, s.status AS service_status
            FROM counters c JOIN services s ON s.id=c.service_id
            WHERE c.id=?
        """, (counter_id,)).fetchone()
        if not counter or counter['status'] != 'Active' or counter['service_status'] != 'Active':
            db.rollback()
            db.close()
            return jsonify({'error': 'This counter is not available'}), 400
        duplicate = db.execute("""
            SELECT id FROM queue_entries WHERE customer_id=? AND service_id=? AND queue_date=?
            AND status IN ('Waiting','Called','Serving')
        """, (user['id'], counter['service_id'], today())).fetchone()
        if duplicate:
            db.rollback()
            db.close()
            return jsonify({'error': 'You already have an active ticket for this service'}), 409
        last = db.execute("""
            SELECT COALESCE(MAX(ticket_number), 0) AS last_number
            FROM queue_entries WHERE queue_date=? AND service_id=? AND counter_id=?
        """, (today(), counter['service_id'], counter_id)).fetchone()
        ticket_number = last['last_number'] + 1
        cursor = db.execute("""
            INSERT INTO queue_entries (customer_id, service_id, counter_id, ticket_number, queue_date, status)
            VALUES (?, ?, ?, ?, ?, 'Waiting')
        """, (user['id'], counter['service_id'], counter_id, ticket_number, today()))
        db.commit()
        entry_id = cursor.lastrowid
        db.close()
        return jsonify({'message': 'Queue joined', 'entry_id': entry_id, 'ticket_number': ticket_number})
    except Exception:
        db.rollback()
        db.close()
        return jsonify({'error': 'Unable to join the queue'}), 500


def ticket_details(db, entry):
    service = db.execute('SELECT * FROM services WHERE id=?', (entry['service_id'],)).fetchone()
    counter = db.execute('SELECT * FROM counters WHERE id=?', (entry['counter_id'],)).fetchone()
    customer = db.execute('SELECT name FROM users WHERE id=?', (entry['customer_id'],)).fetchone()
    if entry['status'] in ('Waiting', 'Called', 'Serving'):
        ahead = db.execute("""
            SELECT COUNT(*) FROM queue_entries
            WHERE counter_id=? AND queue_date=? AND status='Waiting'
            AND ticket_number < ?
        """, (entry['counter_id'], today(), entry['ticket_number'])).fetchone()[0]
    else:
        ahead = 0
    current = db.execute("""
        SELECT ticket_number FROM queue_entries
        WHERE counter_id=? AND queue_date=? AND status IN ('Called','Serving')
        ORDER BY CASE status WHEN 'Serving' THEN 0 ELSE 1 END, ticket_number LIMIT 1
    """, (entry['counter_id'], today())).fetchone()
    average = service['average_service_time'] if service else 10
    return {
        'id': entry['id'], 'ticket_number': entry['ticket_number'], 'status': entry['status'],
        'customer_name': customer['name'], 'service_name': service['service_name'],
        'counter_name': counter['counter_name'], 'position': ahead + 1 if entry['status'] == 'Waiting' else 1,
        'people_ahead': ahead, 'estimated_wait': ahead * average,
        'currently_serving': current['ticket_number'] if current else '-',
        'average_service_time': average, 'joined_at': entry['joined_at'],
        'can_cancel': entry['status'] in ('Waiting', 'Called', 'Serving')
    }


@app.route('/api/customer/active-ticket')
def active_ticket():
    denied = login_required('customer')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    entry = db.execute("""
        SELECT * FROM queue_entries WHERE customer_id=? AND queue_date=?
        AND status IN ('Waiting','Called','Serving') ORDER BY joined_at DESC LIMIT 1
    """, (user['id'], today())).fetchone()
    if not entry:
        db.close()
        return jsonify({'active': False})
    result = ticket_details(db, entry)
    db.close()
    return jsonify({'active': True, 'ticket': result})


@app.route('/api/customer/ticket/<int:entry_id>')
def customer_ticket(entry_id):
    denied = login_required('customer')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    entry = db.execute('SELECT * FROM queue_entries WHERE id=?', (entry_id,)).fetchone()
    if not entry or entry['customer_id'] != user['id']:
        db.close()
        return jsonify({'error': 'Ticket not found'}), 404
    result = ticket_details(db, entry)
    db.close()
    return jsonify(result)


@app.route('/api/customer/history')
def customer_history():
    denied = login_required('customer')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    rows = db.execute("""
        SELECT q.*, s.service_name, c.counter_name
        FROM queue_entries q JOIN services s ON s.id=q.service_id
        JOIN counters c ON c.id=q.counter_id
        WHERE q.customer_id=? ORDER BY q.joined_at DESC LIMIT 30
    """, (user['id'],)).fetchall()
    db.close()
    return jsonify([dict(row) for row in rows])


@app.route('/api/queue/<int:entry_id>/cancel', methods=['POST'])
def cancel_ticket(entry_id):
    denied = login_required('customer')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    entry = db.execute('SELECT * FROM queue_entries WHERE id=?', (entry_id,)).fetchone()
    if not entry or entry['customer_id'] != user['id']:
        db.close()
        return jsonify({'error': 'Ticket not found'}), 404
    if entry['status'] not in ('Waiting', 'Called', 'Serving'):
        db.close()
        return jsonify({'error': 'This ticket cannot be cancelled'}), 400
    db.execute("UPDATE queue_entries SET status='Cancelled', completed_at=CURRENT_TIMESTAMP WHERE id=?", (entry_id,))
    db.commit()
    db.close()
    return jsonify({'message': 'Queue entry cancelled'})


@app.route('/api/provider/dashboard')
def provider_dashboard_api():
    denied = login_required('provider')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    today_date = today()
    base = "provider_id=?"
    service_ids = db.execute('SELECT id FROM services WHERE provider_id=?', (user['id'],)).fetchall()
    if not service_ids:
        db.close()
        return jsonify({'today': 0, 'waiting': 0, 'serving': 0, 'completed': 0, 'average_wait': 0,
                        'activity': [], 'counters': [], 'recent': []})
    in_clause = ','.join(str(row['id']) for row in service_ids)
    today_count = db.execute("SELECT COUNT(*) FROM queue_entries WHERE queue_date=? AND service_id IN (%s)" % in_clause, (today_date,)).fetchone()[0]
    waiting = db.execute("SELECT COUNT(*) FROM queue_entries WHERE status='Waiting' AND service_id IN (%s)" % in_clause).fetchone()[0]
    serving = db.execute("SELECT COUNT(*) FROM queue_entries WHERE status='Serving' AND service_id IN (%s)" % in_clause).fetchone()[0]
    completed = db.execute("SELECT COUNT(*) FROM queue_entries WHERE queue_date=? AND status='Completed' AND service_id IN (%s)" % in_clause, (today_date,)).fetchone()[0]
    average_wait_row = db.execute("""
        SELECT COALESCE(AVG((julianday(completed_at)-julianday(joined_at))*24*60), 0) AS average_wait
        FROM queue_entries
        WHERE queue_date=? AND status='Completed' AND completed_at IS NOT NULL AND service_id IN (%s)
    """ % in_clause, (today_date,)).fetchone()
    average_wait = round(average_wait_row['average_wait'] or 0)
    activity = db.execute("""
        SELECT strftime('%%H', joined_at) AS hour, COUNT(*) AS count
        FROM queue_entries WHERE queue_date=? AND service_id IN (%s)
        GROUP BY strftime('%%H', joined_at) ORDER BY hour
    """ % in_clause, (today_date,)).fetchall()
    counters = db.execute("""
        SELECT c.id, c.counter_name, c.status, s.service_name,
        (SELECT COUNT(*) FROM queue_entries q WHERE q.counter_id=c.id AND q.status='Waiting') AS waiting
        FROM counters c JOIN services s ON s.id=c.service_id
        WHERE c.provider_id=? ORDER BY c.counter_name
    """, (user['id'],)).fetchall()
    recent = db.execute("""
        SELECT q.ticket_number, q.status, q.joined_at, u.name, s.service_name
        FROM queue_entries q JOIN users u ON u.id=q.customer_id
        JOIN services s ON s.id=q.service_id
        WHERE q.service_id IN (%s) ORDER BY q.joined_at DESC LIMIT 8
    """ % in_clause).fetchall()
    db.close()
    return jsonify({'today': today_count, 'waiting': waiting, 'serving': serving, 'completed': completed,
                    'average_wait': average_wait, 'activity': [dict(row) for row in activity],
                    'counters': [dict(row) for row in counters], 'recent': [dict(row) for row in recent]})


@app.route('/api/provider/queue')
def provider_queue():
    denied = login_required('provider')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    rows = db.execute("""
        SELECT q.id, q.ticket_number, q.status, q.joined_at, q.queue_date,
               u.name AS customer_name, s.service_name, c.counter_name, c.status AS counter_status,
               s.average_service_time
        FROM queue_entries q JOIN users u ON u.id=q.customer_id
        JOIN services s ON s.id=q.service_id JOIN counters c ON c.id=q.counter_id
        WHERE s.provider_id=? AND q.queue_date=?
        ORDER BY q.joined_at DESC
    """, (user['id'], today())).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        waiting_ahead = db.execute("""
            SELECT COUNT(*) FROM queue_entries
            WHERE counter_id=(SELECT counter_id FROM queue_entries WHERE id=?)
            AND queue_date=? AND status='Waiting' AND ticket_number < ?
        """, (item['id'], today(), item['ticket_number'])).fetchone()[0]
        item['position'] = waiting_ahead + 1 if item['status'] == 'Waiting' else '-'
        result.append(item)
    db.close()
    return jsonify(result)


def provider_entry(entry_id):
    user = current_user()
    db = get_db()
    entry = db.execute("""
        SELECT q.*, s.provider_id, c.status AS counter_status
        FROM queue_entries q JOIN services s ON s.id=q.service_id
        JOIN counters c ON c.id=q.counter_id WHERE q.id=?
    """, (entry_id,)).fetchone()
    if not entry or entry['provider_id'] != user['id']:
        db.close()
        return None, db
    return entry, db


@app.route('/api/provider/queue/<int:entry_id>/<action>', methods=['POST'])
def queue_action(entry_id, action):
    denied = login_required('provider')
    if denied:
        return denied
    entry, db = provider_entry(entry_id)
    if not entry:
        return jsonify({'error': 'Queue entry not found'}), 404
    allowed = {'call': 'Called', 'start': 'Serving', 'complete': 'Completed', 'skip': 'Skipped', 'recall': 'Waiting'}
    if action not in allowed:
        db.close()
        return jsonify({'error': 'Invalid action'}), 400
    status = allowed[action]
    if action in ('call', 'start') and entry['counter_status'] == 'Paused':
        db.close()
        return jsonify({'error': 'Counter is paused'}), 400
    if action == 'recall' and entry['status'] != 'Skipped':
        db.close()
        return jsonify({'error': 'Only skipped customers can be recalled'}), 400
    if action == 'call' and entry['status'] != 'Waiting':
        db.close()
        return jsonify({'error': 'Only waiting customers can be called'}), 400
    if action == 'call':
        earliest = db.execute("""
            SELECT id FROM queue_entries
            WHERE counter_id=? AND queue_date=? AND status='Waiting'
            ORDER BY ticket_number LIMIT 1
        """, (entry['counter_id'], today())).fetchone()
        if not earliest or earliest['id'] != entry_id:
            db.close()
            return jsonify({'error': 'Call customers in ticket number order'}), 400
    if action == 'start' and entry['status'] != 'Called':
        db.close()
        return jsonify({'error': 'Only called customers can start service'}), 400
    if action == 'complete' and entry['status'] not in ('Serving', 'Called'):
        db.close()
        return jsonify({'error': 'Only called or serving customers can be completed'}), 400
    if action == 'skip' and entry['status'] not in ('Waiting', 'Called'):
        db.close()
        return jsonify({'error': 'Only waiting or called customers can be skipped'}), 400
    if action in ('complete', 'skip'):
        db.execute("UPDATE queue_entries SET status=?, completed_at=CURRENT_TIMESTAMP WHERE id=?", (status, entry_id))
    elif action == 'call':
        db.execute("UPDATE queue_entries SET status=?, called_at=CURRENT_TIMESTAMP WHERE id=?", (status, entry_id))
    else:
        db.execute('UPDATE queue_entries SET status=? WHERE id=?', (status, entry_id))
    db.commit()
    db.close()
    return jsonify({'message': 'Queue entry updated', 'status': status})


@app.route('/api/provider/history')
def provider_history():
    denied = login_required('provider')
    if denied:
        return denied
    user = current_user()
    db = get_db()
    rows = db.execute("""
        SELECT q.*, u.name AS customer_name, s.service_name, c.counter_name
        FROM queue_entries q JOIN users u ON u.id=q.customer_id
        JOIN services s ON s.id=q.service_id JOIN counters c ON c.id=q.counter_id
        WHERE s.provider_id=? ORDER BY q.joined_at DESC LIMIT 100
    """, (user['id'],)).fetchall()
    db.close()
    return jsonify([dict(row) for row in rows])


if __name__ == '__main__':
    app.run(debug=True)
