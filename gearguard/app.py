from flask import Flask, render_template, request, redirect, session, url_for, flash
from auth import login_required, role_required, current_user
from json_db import DB
import os

app = Flask(__name__)
app.secret_key = os.environ.get('GEARGUARD_SECRET', 'dev-secret-key')

# DB root -- uses 'database' folder in the project
db = DB(os.path.join(os.path.dirname(__file__), 'database'))


# make current_user available inside Jinja templates as a callable
@app.context_processor
def inject_current_user():
    return dict(current_user=current_user)


# Ensure there's at least one admin user (development convenience)
def ensure_default_admin():
    users = db.read('users')
    has_admin = any(u.get('role') == 'admin' for u in users)
    if not has_admin:
        # create a default admin account for initial access
        print("No admin account found — creating default admin (username: admin, password: admin123)")
        db.create('users', {'username': 'admin', 'password': 'admin123', 'name': 'Administrator', 'role': 'admin'})


ensure_default_admin()


def ensure_default_equipment():
    items = db.read('equipment')
    names = [i.get('name') for i in items]
    created = False
    if 'Acer Laptop' not in names:
        db.create('equipment', {'name': 'Acer Laptop', 'location': 'Office', 'is_scrapped': False})
        created = True
    if 'Samsung Monitor 15' not in names:
        db.create('equipment', {'name': 'Samsung Monitor 15', 'location': 'Office', 'is_scrapped': False})
        created = True
    if created:
        print('Added sample equipment: Acer Laptop and Samsung Monitor 15')


ensure_default_equipment()


@app.route('/')
def index():
    if current_user():
        role = current_user().get('role')
        if role == 'admin':
            return redirect(url_for('admin_dashboard'))
        else:
            return redirect(url_for('user_dashboard'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = db.find_user_by_username(username)
        if user and user.get('password') == password:
            session['user_id'] = user['id']
            if user['role'] == 'admin':
                return redirect('/admin/dashboard')
            else:
                return redirect('/user/dashboard')
        flash('Invalid credentials', 'danger')
    return render_template('login.html')


@app.route('/register', methods=['POST'])
def register():
    # basic registration endpoint: creates an 'employee' user and logs them in
    name = request.form.get('name')
    email = request.form.get('email')
    password = request.form.get('password')
    if not email or not password:
        flash('Email and password are required', 'danger')
        return redirect(url_for('login'))
    # use email as username
    username = email
    # check existing
    if db.find_user_by_username(username):
        flash('User already exists', 'warning')
        return redirect(url_for('login'))
    new_user = db.create('users', {'username': username, 'password': password, 'name': name or '', 'role': 'employee'})
    session['user_id'] = new_user['id']
    flash('Account created and logged in', 'success')
    return redirect(url_for('user_dashboard'))


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


# ----------------- Admin routes -----------------
@app.route('/admin/dashboard')
@login_required
@role_required('admin')
def admin_dashboard():
    users = db.read('users')
    equipment = db.read('equipment')
    requests = db.read('maintenance_requests')
    return render_template('admin/dashboard.html', users=users, equipment=equipment, requests=requests)


@app.route('/admin/equipment', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def admin_equipment():
    if request.method == 'POST':
        name = request.form.get('name')
        location = request.form.get('location')
        db.create('equipment', {'name': name, 'location': location, 'is_scrapped': False})
        flash('Equipment added', 'success')
        return redirect(url_for('admin_equipment'))
    equipment = db.read('equipment')
    return render_template('admin/equipment.html', equipment=equipment)


@app.route('/admin/equipment/<int:equipment_id>/scrap', methods=['POST'])
@login_required
@role_required('admin')
def admin_scrap_equipment(equipment_id):
    eq = db.get_by_id('equipment', equipment_id)
    if eq:
        eq['is_scrapped'] = True
        db.update('equipment', equipment_id, eq)
        flash('Equipment scrapped', 'warning')
    return redirect(url_for('admin_equipment'))


@app.route('/admin/requests')
@login_required
@role_required('admin')
def admin_requests():
    requests_ = db.read('maintenance_requests')
    return render_template('admin/requests.html', requests=requests_)


@app.route('/admin/teams', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def admin_teams():
    if request.method == 'POST':
        name = request.form.get('name')
        db.create('teams', {'name': name})
        flash('Team created', 'success')
        return redirect(url_for('admin_teams'))
    teams = db.read('teams')
    return render_template('admin/teams.html', teams=teams)


@app.route('/admin/users', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def admin_users():
    if request.method == 'POST':
        name = request.form.get('name')
        username = request.form.get('username')
        password = request.form.get('password')
        role = request.form.get('role') or 'employee'
        team = request.form.get('team') or None
        if not username or not password:
            flash('Username and password required', 'danger')
            return redirect(url_for('admin_users'))
        if db.find_user_by_username(username):
            flash('User already exists', 'warning')
            return redirect(url_for('admin_users'))
        user_obj = {'username': username, 'password': password, 'name': name or '', 'role': role}
        if team:
            user_obj['team'] = team
        db.create('users', user_obj)
        flash('User created', 'success')
        return redirect(url_for('admin_users'))
    users = db.read('users')
    teams = db.read('teams')
    return render_template('admin/users.html', users=users, teams=teams)


# ----------------- User routes -----------------
@app.route('/user/dashboard')
@login_required
def user_dashboard():
    user = current_user()
    if user['role'] == 'admin':
        return redirect(url_for('admin_dashboard'))
    # gather metrics for dashboard
    requests_ = db.query_requests_for_user(user)
    # enrich requests with display names for template
    users = {u['id']: u for u in db.read('users')}
    equipment_map = {e['id']: e for e in db.read('equipment')}
    for r in requests_:
        # employee
        cb = r.get('created_by')
        try:
            r['employee_name'] = users.get(int(cb), {}).get('name') if cb is not None else ''
        except Exception:
            r['employee_name'] = ''
        # technician
        at = r.get('assigned_to')
        try:
            r['technician_name'] = users.get(int(at), {}).get('name') if at is not None else ''
        except Exception:
            r['technician_name'] = ''
        # equipment
        eqid = r.get('equipment_id')
        # prefer stored equipment_name (for free-text options), else resolve numeric id
        if r.get('equipment_name'):
            r['equipment_name'] = r.get('equipment_name')
        else:
            try:
                r['equipment_name'] = equipment_map.get(int(eqid), {}).get('name') if eqid is not None else ''
            except Exception:
                r['equipment_name'] = ''
    # critical: open requests with no assigned technician
    critical_count = len([r for r in requests_ if r.get('status') == 'open' and not r.get('assigned_to')])
    # maintenance load: requests assigned to this technician (if technician)
    maintenance_load = 0
    if user.get('role') == 'technician':
        maintenance_load = len([r for r in requests_ if int(r.get('assigned_to') or 0) == int(user.get('id'))])
    # open requests total
    open_count = len([r for r in requests_ if r.get('status') == 'open'])
    equipment = db.read('equipment')
    return render_template('user/dashboard.html', requests=requests_, critical_count=critical_count, maintenance_load=maintenance_load, open_count=open_count, equipment=equipment)


@app.route('/user/requests', methods=['GET', 'POST'])
@login_required
def user_requests():
    user = current_user()
    if request.method == 'POST':
        equipment_id = int(request.form.get('equipment_id'))
        summary = request.form.get('summary')
        equipment = db.get_by_id('equipment', equipment_id)
        if equipment and equipment.get('is_scrapped'):
            flash('Cannot create request: equipment scrapped', 'danger')
            return redirect(url_for('user_requests'))
        new = db.create('maintenance_requests', {
            'equipment_id': equipment_id,
            'summary': summary,
            'created_by': user['id'],
            'status': 'open',
            'assigned_to': None,
            'duration_minutes': 0
        })
        flash('Request created', 'success')
        return redirect(url_for('user_requests'))
    equipment = db.read('equipment')
    user_requests = db.query_requests_for_user(current_user())
    return render_template('user/requests.html', equipment=equipment, requests=user_requests)


@app.route('/maintenance/new', methods=['GET', 'POST'])
@login_required
def maintenance_new():
    user = current_user()
    # only allow employees/technicians/admins to create
    equipment = db.read('equipment')
    users = db.read('users')
    technicians = [u for u in users if u.get('role') == 'technician']
    if request.method == 'POST':
        summary = request.form.get('summary')
        equipment_id = request.form.get('equipment_id')
        assigned_to = request.form.get('assigned_to')
        category = request.form.get('category')
        status = request.form.get('status') or 'open'
        company = request.form.get('company')
        # normalize: equipment_id may be numeric id or a preset numeric mapping
        eq_id_val = None
        eq_name_val = None
        if equipment_id:
            try:
                eq_id_val = int(equipment_id)
            except Exception:
                # treat as name
                eq_name_val = equipment_id
        assigned_to = int(assigned_to) if assigned_to else None
        new = db.create('maintenance_requests', {
            'equipment_id': eq_id_val,
            'equipment_name': eq_name_val,
            'summary': summary,
            'created_by': user['id'],
            'status': status,
            'assigned_to': assigned_to,
            'category': category,
            'company': company,
            'duration_minutes': 0
        })
        flash('Maintenance request created', 'success')
        return redirect(url_for('user_dashboard'))
    return render_template('maintenance/new.html', equipment=equipment, technicians=technicians)


@app.route('/user/kanban', methods=['GET', 'POST'])
@login_required
def user_kanban():
    user = current_user()
    if user['role'] == 'employee':
        flash('Employees don\'t have a kanban view', 'info')
        return redirect(url_for('user_dashboard'))
    # statuses: open, in_progress, done, scrap
    requests_ = db.query_requests_for_user(user, for_kanban=True)
    columns = {'open': [], 'in_progress': [], 'done': [], 'scrap': []}
    for r in requests_:
        columns.get(r['status'], columns['open']).append(r)

    # handle move
    if request.method == 'POST':
        req_id = int(request.form.get('req_id'))
        new_status = request.form.get('status')
        req = db.get_by_id('maintenance_requests', req_id)
        if not req:
            flash('Request not found', 'danger')
            return redirect(url_for('user_kanban'))
        # permission: admin can move any, technician can move only assigned or team ones
        if user['role'] == 'technician':
            allowed_reqs = [r['id'] for r in db.query_requests_for_user(user, for_kanban=True)]
            if req_id not in allowed_reqs:
                flash('Not allowed to move this request', 'danger')
                return redirect(url_for('user_kanban'))
        req['status'] = new_status
        db.update('maintenance_requests', req_id, req)
        flash('Request moved', 'success')
        return redirect(url_for('user_kanban'))

    return render_template('user/kanban.html', columns=columns)


@app.route('/user/calendar')
@login_required
def user_calendar():
    # renders calendar page; events are loaded via /api/events
    return render_template('user/calendar.html')


@app.route('/equipment/tools')
@login_required
def equipment_tools():
    # show equipment list and recent maintenance for each item
    equipment = db.read('equipment')
    requests_ = db.read('maintenance_requests')
    users = {u['id']: u for u in db.read('users')}
    # attach recent requests per equipment
    eq_map_reqs = {e['id']: [] for e in equipment}
    for r in requests_:
        eid = r.get('equipment_id')
        if eid is None:
            continue
        try:
            eq_map_reqs.setdefault(int(eid), []).append(r)
        except Exception:
            continue
    return render_template('equipment.html', equipment=equipment, eq_reqs=eq_map_reqs, users=users)

@app.route('/equipment/<int:equipment_id>', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def equipment_detail(equipment_id):
    eq = db.get_by_id('equipment', equipment_id)
    if not eq:
        flash('Equipment not found', 'danger')
        return redirect(url_for('equipment_tools'))
    # handle edit
    if request.method == 'POST':
        if request.form.get('_action') == 'delete':
            db.delete('equipment', equipment_id)
            flash('Equipment deleted', 'success')
            return redirect(url_for('equipment_tools'))
        # update fields
        eq['name'] = request.form.get('name')
        eq['location'] = request.form.get('location')
        eq['is_scrapped'] = True if request.form.get('is_scrapped') == 'on' else False
        db.update('equipment', equipment_id, eq)
        flash('Equipment updated', 'success')
        return redirect(url_for('equipment_detail', equipment_id=equipment_id))

    # gather recent requests for this equipment
    reqs = [r for r in db.read('maintenance_requests') if r.get('equipment_id') == equipment_id]
    users = {u['id']: u for u in db.read('users')}
    return render_template('equipmentdes.html', equipment=eq, requests=reqs, users=users)

@app.route('/equipment/categories')
@login_required
def equipment_categories():
    # render equipment categories page (static for now)
    return render_template('equipcatagoris.html')

@app.route('/workcentre')
@login_required
def workcentre():
    # show workcentre list page
    return render_template('workcentre.html')


@app.route('/api/events')
@login_required
def api_events():
    user = current_user()
    reqs = db.query_requests_for_user(user)
    events = []
    for r in reqs:
        start = r.get('start')
        end = r.get('end')
        if not start:
            continue
        events.append({
            'id': r['id'],
            'title': f"#{r['id']} {r.get('summary','')}",
            'start': start,
            'end': end,
            'status': r.get('status')
        })
    return {'events': events}


@app.route('/api/event', methods=['POST'])
@login_required
def api_create_event():
    # expects JSON: {"request_id": 1, "start": "2025-12-18T10:00:00", "end": "2025-12-18T12:00:00"}
    data = request.get_json() or {}
    req_id = data.get('request_id')
    start = data.get('start')
    end = data.get('end')
    if not req_id or not start:
        return {'error': 'request_id and start are required'}, 400
    req = db.get_by_id('maintenance_requests', int(req_id))
    if not req:
        return {'error': 'request not found'}, 404
    # permission: ensure user can modify this request
    user = current_user()
    allowed_ids = [r['id'] for r in db.query_requests_for_user(user, for_kanban=True)]
    if user.get('role') != 'admin' and int(req_id) not in allowed_ids:
        return {'error': 'not allowed'}, 403
    req['start'] = start
    req['end'] = end
    # update status to scheduled when scheduled by admin/technician
    if user.get('role') in ('admin', 'technician'):
        req['status'] = 'scheduled'
    db.update('maintenance_requests', int(req_id), req)
    return {'ok': True}


@app.route('/api/event/<int:req_id>', methods=['PUT'])
@login_required
def api_update_event(req_id):
    data = request.get_json() or {}
    start = data.get('start')
    end = data.get('end')
    req = db.get_by_id('maintenance_requests', req_id)
    if not req:
        return {'error': 'request not found'}, 404
    user = current_user()
    allowed_ids = [r['id'] for r in db.query_requests_for_user(user, for_kanban=True)]
    if user.get('role') != 'admin' and int(req_id) not in allowed_ids:
        return {'error': 'not allowed'}, 403
    if start:
        req['start'] = start
    if end:
        req['end'] = end
    db.update('maintenance_requests', req_id, req)
    return {'ok': True}


if __name__ == '__main__':
    app.run(debug=True)
