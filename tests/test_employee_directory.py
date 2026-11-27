"""HTTP + real SQL tests in isolated SQLite tables; never use the configured DB."""
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, MetaData
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.routers.employee_directory import router
from app.routers.core.users import router as users_router
from config import settings
from database import get_db
from model import AuthSession, Specialty, User, Seniority, UserRole
from security import hash_session_token

class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        # Clone the three tables, omitting PostgreSQL-only expression indexes.
        metadata=MetaData()
        for source in (Specialty.__table__,User.__table__,AuthSession.__table__):
            table=source.to_metadata(metadata)
            table.indexes.clear()
        metadata.create_all(self.engine)
        self.db=Session(self.engine)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.db.add_all([Specialty(id=1,name='Backend',is_active=True),Specialty(id=2,name='Design',is_active=True)])
        self.db.flush()
        people=[(1,'Abdul',1,Seniority.senior,True),(2,'Ahmad',1,Seniority.junior,True),(3,'Sara',2,Seniority.senior,True),(4,'Hidden',1,Seniority.senior,False),(5,'Ahmad',1,Seniority.senior,True)]
        for id,name,specialty,level,active in people:
            self.db.add(User(id=id,full_name=name,email=f'private{id}@example.com',password_hash='not-a-real-login-password',role=UserRole.employee,seniority=level,specialty_id=specialty,is_active=active))
        self.db.flush()
        self.token=secrets.token_urlsafe(32)
        self.db.add(AuthSession(user_id=1,token_hash=hash_session_token(self.token),expires_at=datetime.now(timezone.utc)+timedelta(hours=1)))
        self.db.commit()
        app=FastAPI();app.include_router(router);app.include_router(users_router)
        def db_override():yield self.db
        app.dependency_overrides[get_db]=db_override
        self.client=TestClient(app)
        self.addCleanup(self.client.close)
        self.client.cookies.set(settings.session_cookie_name,self.token)

    def test_exact_allowlist_and_hidden_inactive(self):
        response=self.client.get('/employees/directory')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers['cache-control'],'no-store')
        page=response.json();self.assertEqual(page['total'],4)
        for person in page['items']:
            self.assertEqual(set(person),{'id','full_name','role','seniority','specialty_id','specialty_name'})
        self.assertNotIn(4,[p['id'] for p in page['items']])

    def test_search_specialty_level_and_stable_pages(self):
        page=self.client.get('/employees/directory?q=backend&level=senior&limit=1').json()
        self.assertEqual(page['total'],2);self.assertEqual(page['items'][0]['id'],1)
        second=self.client.get('/employees/directory?q=backend&level=senior&limit=1&offset=1').json()
        self.assertEqual(second['items'][0]['id'],5)
        same_names=self.client.get('/employees/directory?q=Ahmad').json()
        self.assertEqual([p['id'] for p in same_names['items']],[2,5])
        self.assertEqual(self.client.get('/employees/directory?specialty=2').json()['total'],1)
        self.assertEqual(self.client.get('/employees/directory?q=%25').json()['total'],0)

    def test_employee_cannot_use_manager_user_list(self):
        self.assertEqual(self.client.get('/users').status_code,403)

    def test_no_session_and_inactive_session_are_rejected(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get('/employees/directory').status_code,401)
        self.client.cookies.set(settings.session_cookie_name,self.token)
        self.db.get(User,1).is_active=False;self.db.commit()
        self.assertEqual(self.client.get('/employees/directory').status_code,401)

    def test_directory_has_no_writes_and_validates_pagination(self):
        self.assertEqual(self.client.post('/employees/directory',json={}).status_code,405)
        self.assertEqual(self.client.get('/employees/directory?limit=101').status_code,422)
        self.assertEqual(self.client.get('/employees/directory?offset=-1').status_code,422)

if __name__=='__main__':unittest.main()
