import json
import os
from threading import Lock


class DB:
    def __init__(self, root):
        self.root = root
        os.makedirs(self.root, exist_ok=True)
        self.files = {
            'users': os.path.join(self.root, 'users.json'),
            'equipment': os.path.join(self.root, 'equipment.json'),
            'teams': os.path.join(self.root, 'teams.json'),
            'maintenance_requests': os.path.join(self.root, 'maintenance_requests.json')
        }
        self._lock = Lock()
        # ensure files exist
        for p in self.files.values():
            if not os.path.exists(p):
                with open(p, 'w', encoding='utf-8') as f:
                    json.dump([], f)

    def _read_file(self, collection):
        path = self.files[collection]
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)

    def _write_file(self, collection, data):
        path = self.files[collection]
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)

    def read(self, collection):
        return self._read_file(collection)

    def write(self, collection, data):
        with self._lock:
            self._write_file(collection, data)

    def _next_id(self, items):
        if not items:
            return 1
        return max(i.get('id', 0) for i in items) + 1

    def create(self, collection, obj):
        with self._lock:
            items = self._read_file(collection)
            obj = dict(obj)
            obj['id'] = self._next_id(items)
            items.append(obj)
            self._write_file(collection, items)
            return obj

    def get_by_id(self, collection, id_):
        items = self._read_file(collection)
        for i in items:
            if int(i.get('id')) == int(id_):
                return i
        return None

    def update(self, collection, id_, new_obj):
        with self._lock:
            items = self._read_file(collection)
            for idx, i in enumerate(items):
                if int(i.get('id')) == int(id_):
                    items[idx] = new_obj
                    self._write_file(collection, items)
                    return new_obj
        return None

    def delete(self, collection, id_):
        with self._lock:
            items = self._read_file(collection)
            items = [i for i in items if int(i.get('id')) != int(id_)]
            self._write_file(collection, items)

    # convenience queries
    def find_user_by_username(self, username):
        users = self._read_file('users')
        for u in users:
            if u.get('username') == username:
                return u
        return None

    def query_requests_for_user(self, user, for_kanban=False):
        reqs = self._read_file('maintenance_requests')
        if not user:
            return []
        role = user.get('role')
        if role == 'admin':
            return reqs
        if role == 'employee':
            return [r for r in reqs if int(r.get('created_by')) == int(user.get('id'))]
        if role == 'technician':
            # technician sees assigned requests and requests of their team
            team_name = user.get('team')
            allowed = []
            for r in reqs:
                if r.get('assigned_to') == user.get('id'):
                    allowed.append(r)
                    continue
                # check equipment owner/team association via teams
                # we'll consider request has 'team' field optionally
                if r.get('team') and r.get('team') == team_name:
                    allowed.append(r)
                    continue
                # also check equipment location team match (not implemented deeply)
            return allowed
        return []
