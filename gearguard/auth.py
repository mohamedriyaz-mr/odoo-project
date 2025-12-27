from functools import wraps
from flask import session, redirect, url_for, flash
import os
from json_db import DB

# separate DB instance used by auth helpers
db = DB(os.path.join(os.path.dirname(__file__), 'database'))


def current_user():
    user_id = session.get('user_id')
    if not user_id:
        return None
    return db.get_by_id('users', user_id)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user():
            flash('Please login to continue', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def role_required(role):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            user = current_user()
            if not user:
                flash('Please login', 'warning')
                return redirect(url_for('login'))
            if user.get('role') != role:
                flash('Access denied', 'danger')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return decorated
    return decorator
