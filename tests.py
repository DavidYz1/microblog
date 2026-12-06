#!/usr/bin/env python
from datetime import datetime, timezone, timedelta
import os
import re
import shutil
import tempfile
import unittest
from urllib.parse import urlparse
import sqlalchemy as sa
import flask_migrate
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from flask import render_template
from app import create_app, db
from app.models import User, Post, favorites
from config import Config


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite://'
    ELASTICSEARCH_URL = None


class UserModelCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_password_hashing(self):
        u = User(username='susan', email='susan@example.com')
        u.set_password('cat')
        self.assertFalse(u.check_password('dog'))
        self.assertTrue(u.check_password('cat'))

    def test_avatar(self):
        u = User(username='john', email='john@example.com')
        self.assertEqual(u.avatar(128), ('https://www.gravatar.com/avatar/'
                                         'd4c74594d841139328695756648b6bd6'
                                         '?d=identicon&s=128'))

    def test_follow(self):
        u1 = User(username='john', email='john@example.com')
        u2 = User(username='susan', email='susan@example.com')
        db.session.add(u1)
        db.session.add(u2)
        db.session.commit()
        following = db.session.scalars(u1.following.select()).all()
        followers = db.session.scalars(u2.followers.select()).all()
        self.assertEqual(following, [])
        self.assertEqual(followers, [])

        u1.follow(u2)
        db.session.commit()
        self.assertTrue(u1.is_following(u2))
        self.assertEqual(u1.following_count(), 1)
        self.assertEqual(u2.followers_count(), 1)
        u1_following = db.session.scalars(u1.following.select()).all()
        u2_followers = db.session.scalars(u2.followers.select()).all()
        self.assertEqual(u1_following[0].username, 'susan')
        self.assertEqual(u2_followers[0].username, 'john')

        u1.unfollow(u2)
        db.session.commit()
        self.assertFalse(u1.is_following(u2))
        self.assertEqual(u1.following_count(), 0)
        self.assertEqual(u2.followers_count(), 0)

    def test_follow_posts(self):
        # create four users
        u1 = User(username='john', email='john@example.com')
        u2 = User(username='susan', email='susan@example.com')
        u3 = User(username='mary', email='mary@example.com')
        u4 = User(username='david', email='david@example.com')
        db.session.add_all([u1, u2, u3, u4])

        # create four posts
        now = datetime.now(timezone.utc)
        p1 = Post(body="post from john", author=u1,
                  timestamp=now + timedelta(seconds=1))
        p2 = Post(body="post from susan", author=u2,
                  timestamp=now + timedelta(seconds=4))
        p3 = Post(body="post from mary", author=u3,
                  timestamp=now + timedelta(seconds=3))
        p4 = Post(body="post from david", author=u4,
                  timestamp=now + timedelta(seconds=2))
        db.session.add_all([p1, p2, p3, p4])
        db.session.commit()

        # setup the followers
        u1.follow(u2)  # john follows susan
        u1.follow(u4)  # john follows david
        u2.follow(u3)  # susan follows mary
        u3.follow(u4)  # mary follows david
        db.session.commit()

        # check the following posts of each user
        f1 = db.session.scalars(u1.following_posts()).all()
        f2 = db.session.scalars(u2.following_posts()).all()
        f3 = db.session.scalars(u3.following_posts()).all()
        f4 = db.session.scalars(u4.following_posts()).all()
        self.assertEqual(f1, [p2, p4, p1])
        self.assertEqual(f2, [p2, p3])
        self.assertEqual(f3, [p3, p4])
        self.assertEqual(f4, [p4])


class FavoritesModelCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def _users_and_posts(self):
        u1 = User(username='john', email='john@example.com')
        u2 = User(username='susan', email='susan@example.com')
        db.session.add_all([u1, u2])
        now = datetime.now(timezone.utc)
        p1 = Post(body='post from john', author=u1,
                  timestamp=now + timedelta(seconds=1))
        p2 = Post(body='post from susan', author=u2,
                  timestamp=now + timedelta(seconds=2))
        db.session.add_all([p1, p2])
        db.session.commit()
        return u1, u2, p1, p2

    def _favorite_count(self):
        return db.session.scalar(
            sa.select(sa.func.count()).select_from(favorites))

    def _set_favorited_at(self, user, post, when):
        db.session.execute(
            favorites.update().where(sa.and_(
                favorites.c.user_id == user.id,
                favorites.c.post_id == post.id)).values(favorited_at=when))
        db.session.commit()

    def _favorited_at(self, user, post):
        return db.session.scalar(
            sa.select(favorites.c.favorited_at).where(sa.and_(
                favorites.c.user_id == user.id,
                favorites.c.post_id == post.id)))

    def test_favorite_and_unfavorite(self):
        u1, u2, p1, p2 = self._users_and_posts()
        self.assertFalse(u1.is_favorite(p1))
        self.assertEqual(self._favorite_count(), 0)

        u1.favorite(p1)
        db.session.commit()
        self.assertTrue(u1.is_favorite(p1))
        self.assertEqual(self._favorite_count(), 1)

        u1.unfavorite(p1)
        db.session.commit()
        self.assertFalse(u1.is_favorite(p1))
        self.assertEqual(self._favorite_count(), 0)

    def test_favorite_is_idempotent(self):
        u1, u2, p1, p2 = self._users_and_posts()
        u1.favorite(p1)
        u1.favorite(p1)
        db.session.commit()
        self.assertEqual(self._favorite_count(), 1)

        u1.unfavorite(p1)
        u1.unfavorite(p1)
        db.session.commit()
        self.assertEqual(self._favorite_count(), 0)

    def test_unfavorite_never_favorited(self):
        u1, u2, p1, p2 = self._users_and_posts()
        u1.unfavorite(p2)
        db.session.commit()
        self.assertEqual(self._favorite_count(), 0)
        self.assertFalse(u1.is_favorite(p2))

    def test_favorites_are_isolated_between_users(self):
        u1, u2, p1, p2 = self._users_and_posts()
        u1.favorite(p1)
        u2.favorite(p2)
        db.session.commit()

        self.assertTrue(u1.is_favorite(p1))
        self.assertFalse(u1.is_favorite(p2))
        self.assertTrue(u2.is_favorite(p2))
        self.assertFalse(u2.is_favorite(p1))
        self.assertEqual(self._favorite_count(), 2)

        u1.unfavorite(p1)
        db.session.commit()
        self.assertTrue(u2.is_favorite(p2))
        self.assertEqual(self._favorite_count(), 1)

    def test_favorite_records_utc_timestamp(self):
        u1, u2, p1, p2 = self._users_and_posts()
        before = datetime.now(timezone.utc).replace(tzinfo=None)
        u1.favorite(p1)
        db.session.commit()
        after = datetime.now(timezone.utc).replace(tzinfo=None)

        favorited_at = self._favorited_at(u1, p1)
        self.assertIsNotNone(favorited_at)
        self.assertGreaterEqual(favorited_at, before)
        self.assertLessEqual(favorited_at, after)

    def test_duplicate_favorite_preserves_original_timestamp(self):
        u1, u2, p1, p2 = self._users_and_posts()
        u1.favorite(p1)
        db.session.commit()
        original = self._favorited_at(u1, p1)

        # Simulate the association aging so a refresh would be detectable.
        older = datetime(2020, 1, 1, 12, 0, 0)
        self._set_favorited_at(u1, p1, older)

        u1.favorite(p1)
        db.session.commit()

        self.assertEqual(self._favorite_count(), 1)
        self.assertEqual(self._favorited_at(u1, p1), older)
        self.assertNotEqual(self._favorited_at(u1, p1), original)

    def test_duplicate_favorite_keeps_favorites_list_position(self):
        u1, u2, p1, p2 = self._users_and_posts()
        u1.favorite(p1)
        db.session.commit()
        self._set_favorited_at(u1, p1, datetime(2020, 1, 1, 12, 0, 0))
        u1.favorite(p2)
        db.session.commit()
        self._set_favorited_at(u1, p2, datetime(2020, 1, 2, 12, 0, 0))

        self.assertEqual(
            db.session.scalars(Post.favorites_of(u1)).all(), [p2, p1])

        # Re-favoriting the older association must not move it to the top.
        u1.favorite(p1)
        db.session.commit()
        self.assertEqual(self._favorite_count(), 2)
        self.assertEqual(
            db.session.scalars(Post.favorites_of(u1)).all(), [p2, p1])

    def test_refavorite_after_unfavorite_gets_new_timestamp(self):
        u1, u2, p1, p2 = self._users_and_posts()
        u1.favorite(p1)
        db.session.commit()
        old = datetime(2020, 1, 1, 12, 0, 0)
        self._set_favorited_at(u1, p1, old)

        u1.unfavorite(p1)
        db.session.commit()
        self.assertEqual(self._favorite_count(), 0)

        u1.favorite(p1)
        db.session.commit()
        self.assertEqual(self._favorite_count(), 1)
        self.assertNotEqual(self._favorited_at(u1, p1), old)
        self.assertGreater(self._favorited_at(u1, p1), old)

    def test_favorites_of_orders_by_favorite_time_not_post_time(self):
        u1, u2, p1, p2 = self._users_and_posts()
        # p1 is published earlier than p2.
        self.assertLess(p1.timestamp, p2.timestamp)

        u1.favorite(p2)
        db.session.commit()
        self._set_favorited_at(u1, p2, datetime(2020, 1, 1, 12, 0, 0))
        u1.favorite(p1)
        db.session.commit()
        self._set_favorited_at(u1, p1, datetime(2020, 1, 2, 12, 0, 0))

        self.assertEqual(
            db.session.scalars(Post.favorites_of(u1)).all(), [p1, p2])
        self.assertEqual(db.session.scalars(Post.favorites_of(u2)).all(), [])

    def test_favorites_of_breaks_ties_by_post_id_descending(self):
        u1, u2, p1, p2 = self._users_and_posts()
        u1.favorite(p1)
        u1.favorite(p2)
        db.session.commit()
        same = datetime(2020, 1, 1, 12, 0, 0)
        self._set_favorited_at(u1, p1, same)
        self._set_favorited_at(u1, p2, same)

        self.assertGreater(p2.id, p1.id)
        self.assertEqual(
            db.session.scalars(Post.favorites_of(u1)).all(), [p2, p1])


class FavoritesViewCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        self.client = self.app.test_client()

        self.u1 = User(username='john', email='john@example.com')
        self.u1.set_password('cat')
        self.u2 = User(username='susan', email='susan@example.com')
        self.u2.set_password('dog')
        db.session.add_all([self.u1, self.u2])
        now = datetime.now(timezone.utc)
        self.p1 = Post(body='first favorite candidate', author=self.u2,
                       timestamp=now + timedelta(seconds=1))
        self.p2 = Post(body='second favorite candidate', author=self.u2,
                       timestamp=now + timedelta(seconds=2))
        self.p3 = Post(body='unselected post body', author=self.u2,
                       timestamp=now + timedelta(seconds=3))
        db.session.add_all([self.p1, self.p2, self.p3])
        db.session.commit()
        self.p1_id = self.p1.id
        self.p2_id = self.p2.id
        self.p3_id = self.p3.id

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def _csrf_token(self, path='/auth/login'):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"',
                          response.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match.group(1)

    def _login(self, username='john', password='cat'):
        response = self.client.post('/auth/login', data={
            'username': username, 'password': password,
            'csrf_token': self._csrf_token()}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        return response

    def _favorite_count(self):
        return db.session.scalar(
            sa.select(sa.func.count()).select_from(favorites))

    def test_anonymous_requests_redirect_to_login(self):
        response = self.client.get('/favorites')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/auth/login', response.headers['Location'])

        token = self._csrf_token()
        for path in ('/favorite/%d' % self.p1_id,
                     '/unfavorite/%d' % self.p1_id):
            response = self.client.post(path, data={'csrf_token': token})
            self.assertEqual(response.status_code, 302)
            self.assertIn('/auth/login', response.headers['Location'])
        self.assertEqual(self._favorite_count(), 0)

    def test_favorite_creates_single_row(self):
        self._login()
        token = self._csrf_token('/index')
        response = self.client.post('/favorite/%d' % self.p1_id,
                                    data={'csrf_token': token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.headers['Location']).path, '/index')
        self.assertEqual(self._favorite_count(), 1)

        response = self.client.post('/favorite/%d' % self.p1_id,
                                    data={'csrf_token': token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.headers['Location']).path, '/index')
        self.assertEqual(self._favorite_count(), 1)

    def _favorited_at(self, post_id, user=None):
        user = user or self.u1
        return db.session.scalar(
            sa.select(favorites.c.favorited_at).where(sa.and_(
                favorites.c.user_id == user.id,
                favorites.c.post_id == post_id)))

    def _set_favorited_at(self, post_id, when, user=None):
        user = user or self.u1
        db.session.execute(
            favorites.update().where(sa.and_(
                favorites.c.user_id == user.id,
                favorites.c.post_id == post_id)).values(favorited_at=when))
        db.session.commit()

    def test_duplicate_favorite_post_keeps_original_timestamp(self):
        self._login()
        token = self._csrf_token('/index')
        self.client.post('/favorite/%d' % self.p1_id,
                         data={'csrf_token': token})
        self.client.post('/favorite/%d' % self.p2_id,
                         data={'csrf_token': token})
        self._set_favorited_at(self.p1_id, datetime(2020, 1, 1, 12, 0, 0))
        self._set_favorited_at(self.p2_id, datetime(2020, 1, 2, 12, 0, 0))

        # p2 was favorited later, so it must lead the list.
        html = self.client.get('/favorites').get_data(as_text=True)
        self.assertLess(html.index('id="post%d"' % self.p2_id),
                        html.index('id="post%d"' % self.p1_id))

        response = self.client.post('/favorite/%d' % self.p1_id,
                                    data={'csrf_token': token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._favorite_count(), 2)
        self.assertEqual(self._favorited_at(self.p1_id),
                         datetime(2020, 1, 1, 12, 0, 0))

        html = self.client.get('/favorites').get_data(as_text=True)
        self.assertLess(html.index('id="post%d"' % self.p2_id),
                        html.index('id="post%d"' % self.p1_id))

    def test_favorites_page_orders_by_favorite_time_not_post_time(self):
        self._login()
        token = self._csrf_token('/index')
        # p3 is published after p1; favoriting p1 last must rank it first.
        self.client.post('/favorite/%d' % self.p3_id,
                         data={'csrf_token': token})
        self.client.post('/favorite/%d' % self.p1_id,
                         data={'csrf_token': token})
        self._set_favorited_at(self.p3_id, datetime(2020, 1, 1, 12, 0, 0))
        self._set_favorited_at(self.p1_id, datetime(2020, 1, 2, 12, 0, 0))

        html = self.client.get('/favorites').get_data(as_text=True)
        self.assertLess(html.index('id="post%d"' % self.p1_id),
                        html.index('id="post%d"' % self.p3_id))

    def test_favorites_pagination_has_no_gaps_or_duplicates(self):
        self._login()
        token = self._csrf_token('/index')
        # Add enough posts so the favorites list spans several pages.
        now = datetime.now(timezone.utc)
        extra = []
        for i in range(4):
            extra.append(Post(body='extra post %d' % i, author=self.u2,
                              timestamp=now + timedelta(seconds=10 + i)))
        db.session.add_all(extra)
        db.session.commit()
        all_posts = [self.p1_id, self.p2_id, self.p3_id] + \
            [p.id for p in extra]
        for post_id in all_posts:
            self.client.post('/favorite/%d' % post_id,
                             data={'csrf_token': token})

        self.app.config['POSTS_PER_PAGE'] = 2
        seen = []
        page = 1
        while True:
            response = self.client.get('/favorites?page=%d' % page)
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            found = [int(m) for m in re.findall(r'id="post(\d+)"', html)]
            self.assertLessEqual(len(found), 2)
            seen.extend(found)
            if page == 1:
                # First page has no previous link, but a next link.
                self.assertIn('href="/favorites?page=2"', html)
            if 'href="/favorites?page=%d"' % (page + 1) not in html:
                break
            if page > 1:
                self.assertIn('href="/favorites?page=%d"' % (page - 1), html)
            page += 1
        self.assertGreater(page, 1)
        self.assertEqual(len(seen), len(all_posts))
        self.assertEqual(sorted(seen), sorted(all_posts))

        # Out-of-range pages keep the existing empty rendering behavior.
        response = self.client.get('/favorites?page=99')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(re.findall(r'id="post(\d+)"',
                                    response.get_data(as_text=True)), [])

    def test_unfavorite_removes_row_and_is_safe_to_repeat(self):
        self._login()
        token = self._csrf_token('/index')
        self.client.post('/favorite/%d' % self.p1_id,
                         data={'csrf_token': token})
        self.assertEqual(self._favorite_count(), 1)

        response = self.client.post('/unfavorite/%d' % self.p1_id,
                                    data={'csrf_token': token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.headers['Location']).path, '/index')
        self.assertEqual(self._favorite_count(), 0)

        response = self.client.post('/unfavorite/%d' % self.p1_id,
                                    data={'csrf_token': token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.headers['Location']).path, '/index')
        self.assertEqual(self._favorite_count(), 0)

    def test_favorite_missing_post_returns_404(self):
        self._login()
        token = self._csrf_token('/index')
        self.client.post('/favorite/%d' % self.p1_id,
                         data={'csrf_token': token})
        self.assertEqual(self._favorite_count(), 1)

        response = self.client.post('/favorite/99999',
                                    data={'csrf_token': token})
        self.assertEqual(response.status_code, 404)
        response = self.client.post('/unfavorite/99999',
                                    data={'csrf_token': token})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self._favorite_count(), 1)

    def test_invalid_csrf_is_rejected(self):
        self._login()
        token = self._csrf_token('/index')
        # Seed a real association so rejection has something to protect.
        self.client.post('/favorite/%d' % self.p1_id,
                         data={'csrf_token': token})
        self.assertEqual(self._favorite_count(), 1)

        # A tokenless/invalid favorite must not add another association.
        response = self.client.post('/favorite/%d' % self.p2_id,
                                    data={'csrf_token': 'invalid'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._favorite_count(), 1)
        self.assertFalse(self.u1.is_favorite(self.p2))

        # A tokenless unfavorite must leave the existing association intact.
        response = self.client.post('/unfavorite/%d' % self.p1_id,
                                    data={})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._favorite_count(), 1)
        self.assertTrue(self.u1.is_favorite(self.p1))

    def test_get_on_mutation_endpoints_is_not_allowed(self):
        self._login()
        self.assertEqual(self.client.get('/favorite/%d' % self.p1_id)
                         .status_code, 405)
        self.assertEqual(self.client.get('/unfavorite/%d' % self.p1_id)
                         .status_code, 405)
        self.assertEqual(self._favorite_count(), 0)

    def test_favorites_page_renders_only_current_user_favorites(self):
        self._login()
        token = self._csrf_token('/index')
        self.client.post('/favorite/%d' % self.p1_id,
                         data={'csrf_token': token})
        self.client.post('/favorite/%d' % self.p2_id,
                         data={'csrf_token': token})
        self.u2.favorite(self.p3)
        db.session.commit()

        response = self.client.get('/favorites')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="post%d"' % self.p1_id, html)
        self.assertIn('id="post%d"' % self.p2_id, html)
        self.assertNotIn('id="post%d"' % self.p3_id, html)
        self.assertNotIn('unselected post body', html)
        self.assertLess(html.index('id="post%d"' % self.p2_id),
                        html.index('id="post%d"' % self.p1_id))

        self.client.post('/unfavorite/%d' % self.p1_id,
                         data={'csrf_token': token})
        html = self.client.get('/favorites').get_data(as_text=True)
        self.assertNotIn('id="post%d"' % self.p1_id, html)
        self.assertIn('id="post%d"' % self.p2_id, html)

    def test_post_pages_still_render_favorite_controls(self):
        self._login()
        response = self.client.get('/explore')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="post%d"' % self.p3_id, html)
        self.assertIn('/favorite/%d' % self.p3_id, html)

        response = self.client.get('/user/susan')
        self.assertEqual(response.status_code, 200)
        self.assertIn('id="post%d"' % self.p3_id,
                      response.get_data(as_text=True))

    def test_favorite_form_does_not_replace_index_or_follow_forms(self):
        self.u1.follow(self.u2)
        db.session.commit()
        self._login()
        html = self.client.get('/index').get_data(as_text=True)
        # The index still renders its own PostForm alongside favorite controls.
        self.assertIn('name="post"', html)
        self.assertIn('id="post%d"' % self.p1_id, html)
        self.assertIn('/favorite/%d' % self.p1_id, html)

        # The user page's follow form keeps its own action and CSRF field.
        self.u1.unfollow(self.u2)
        db.session.commit()
        html = self.client.get('/user/susan').get_data(as_text=True)
        self.assertIn('/follow/susan', html)
        self.assertIn('/favorite/%d' % self.p3_id, html)

    def test_favorite_control_toggles_on_shared_post_pages(self):
        self._login()
        token = self._csrf_token('/index')

        response = self.client.post('/favorite/%d' % self.p3_id,
                                    data={'csrf_token': token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._favorite_count(), 1)

        for path in ('/explore', '/user/susan'):
            html = self.client.get(path).get_data(as_text=True)
            self.assertIn('id="post%d"' % self.p3_id, html)
            self.assertIn('/unfavorite/%d' % self.p3_id, html)
            self.assertNotIn('/favorite/%d"' % self.p3_id, html)

        response = self.client.post('/unfavorite/%d' % self.p3_id,
                                    data={'csrf_token': token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._favorite_count(), 0)

        for path in ('/explore', '/user/susan'):
            html = self.client.get(path).get_data(as_text=True)
            self.assertIn('id="post%d"' % self.p3_id, html)
            self.assertIn('/favorite/%d' % self.p3_id, html)
            self.assertNotIn('/unfavorite/%d' % self.p3_id, html)

    def test_favorite_state_lookup_is_batched(self):
        self._login()
        token = self._csrf_token('/index')
        for post_id in (self.p1_id, self.p2_id):
            self.client.post('/favorite/%d' % post_id,
                             data={'csrf_token': token})
        self.assertEqual(self._favorite_count(), 2)

        favorite_selects = []

        def count_favorite_queries(conn, cursor, statement, parameters,
                                   context, executemany):
            if statement.lstrip().upper().startswith('SELECT') and \
                    'favorites' in statement:
                favorite_selects.append(statement)

        sa.event.listen(db.engine, 'before_cursor_execute',
                        count_favorite_queries)
        try:
            response = self.client.get('/explore')
        finally:
            sa.event.remove(db.engine, 'before_cursor_execute',
                            count_favorite_queries)

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        # All three posts are on the page, and their state must be resolved
        # without issuing one favorites query per post.
        for post_id in (self.p1_id, self.p2_id, self.p3_id):
            self.assertIn('id="post%d"' % post_id, html)
        self.assertEqual(len(favorite_selects), 1, favorite_selects)


class FavoritesBackgroundRenderCase(unittest.TestCase):
    """Templates rendered outside a request must not touch ``current_user``.

    ``app.tasks.export_posts`` renders the export email templates with only an
    application context, so the main blueprint's context processor has to stay
    inert (or return defaults) when there is no request.
    """

    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        self.user = User(username='john', email='john@example.com')
        db.session.add(self.user)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_export_email_templates_render_without_request_context(self):
        text = render_template('email/export_posts.txt', user=self.user)
        html = render_template('email/export_posts.html', user=self.user)
        self.assertIn('Dear john,', text)
        self.assertIn('Dear john,', html)

    def test_favorite_context_is_empty_without_request(self):
        from app.main.routes import inject_favorite_context
        context = inject_favorite_context()
        self.assertEqual(context['favorite_post_ids'], set())
        self.assertIsNone(context['favorite_form'])

    def test_favorite_context_inside_request_is_populated(self):
        with self.app.test_request_context('/'):
            from app.main.routes import inject_favorite_context
            context = inject_favorite_context()
        self.assertEqual(context['favorite_post_ids'], set())
        self.assertIsNotNone(context['favorite_form'])


class FavoritesMigrationCase(unittest.TestCase):
    """Exercise the Alembic migration rather than metadata-created tables."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmpdir, 'migration.db')
        basedir = os.path.abspath(os.path.dirname(__file__))

        class MigrationConfig(TestConfig):
            SQLALCHEMY_DATABASE_URI = 'sqlite:///' + self.db_path

        self.app = create_app(MigrationConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        self.migrations_dir = os.path.join(basedir, 'migrations')

    def tearDown(self):
        db.session.remove()
        self.app_context.pop()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _inspect(self):
        engine = sa.create_engine(self.app.config['SQLALCHEMY_DATABASE_URI'])
        try:
            return sa.inspect(engine)
        finally:
            engine.dispose()

    def _engine(self):
        return sa.create_engine(self.app.config['SQLALCHEMY_DATABASE_URI'])

    def _script_directory(self):
        cfg = AlembicConfig(os.path.join(self.migrations_dir, 'alembic.ini'))
        cfg.set_main_option('script_location', self.migrations_dir)
        return ScriptDirectory.from_config(cfg)

    def _heads(self):
        return self._script_directory().get_heads()

    def test_migration_graph_has_a_single_head(self):
        heads = self._heads()
        self.assertEqual(len(heads), 1, heads)
        # The new timestamp migration must extend the existing favorites one.
        self.assertEqual(self._script_directory().get_current_head(),
                         '5c8d1e2f3a4b')

    def test_upgrade_and_downgrade_manage_favorites_table(self):
        flask_migrate.upgrade(directory=self.migrations_dir)
        inspector = self._inspect()
        upgraded_tables = set(inspector.get_table_names())
        self.assertIn('favorites', upgraded_tables)
        # Guard against the migration dropping unrelated feature tables.
        self.assertTrue(
            {'user', 'post', 'followers', 'message', 'notification',
             'task'}.issubset(upgraded_tables),
            upgraded_tables)

        primary_key = inspector.get_pk_constraint('favorites')
        self.assertEqual(sorted(primary_key['constrained_columns']),
                         ['post_id', 'user_id'])

        foreign_keys = inspector.get_foreign_keys('favorites')
        self.assertEqual(
            sorted((fk['constrained_columns'][0], fk['referred_table'])
                   for fk in foreign_keys),
            [('post_id', 'post'), ('user_id', 'user')])

        # The timestamp column is non-null and indexed at the final revision.
        columns = {c['name']: c for c in inspector.get_columns('favorites')}
        self.assertIn('favorited_at', columns)
        self.assertFalse(columns['favorited_at']['nullable'])
        indexes = {i['name']: i['column_names']
                   for i in inspector.get_indexes('favorites')}
        self.assertEqual(indexes.get('ix_favorites_favorited_at'),
                         ['favorited_at'])

        flask_migrate.downgrade(directory=self.migrations_dir,
                                revision='9f1c2d3e4a5b')
        inspector = self._inspect()
        downgraded_tables = set(inspector.get_table_names())
        self.assertIn('favorites', downgraded_tables)
        self.assertTrue(
            {'user', 'post', 'followers', 'message', 'notification',
             'task'}.issubset(downgraded_tables),
            downgraded_tables)
        downgraded_columns = {c['name']
                              for c in inspector.get_columns('favorites')}
        self.assertEqual(downgraded_columns, {'user_id', 'post_id'})
        downgraded_indexes = {i['name']
                              for i in inspector.get_indexes('favorites')}
        self.assertNotIn('ix_favorites_favorited_at', downgraded_indexes)
        self.assertEqual(
            sorted(inspector.get_pk_constraint('favorites')
                   ['constrained_columns']),
            ['post_id', 'user_id'])

        # Back to the very first revision: only favorites should disappear.
        flask_migrate.downgrade(directory=self.migrations_dir,
                                revision='834b1a697901')
        inspector = self._inspect()
        downgraded_tables = set(inspector.get_table_names())
        self.assertNotIn('favorites', downgraded_tables)
        # The downgrade must remove only the favorites table.
        self.assertEqual(downgraded_tables,
                         upgraded_tables - {'favorites'},
                         upgraded_tables ^ downgraded_tables)

    def test_upgrade_backfills_legacy_associations(self):
        flask_migrate.upgrade(directory=self.migrations_dir,
                              revision='9f1c2d3e4a5b')

        engine = self._engine()
        try:
            with engine.begin() as conn:
                conn.execute(sa.text(
                    "INSERT INTO user (username, email) "
                    "VALUES ('john', 'john@example.com')"))
                conn.execute(sa.text(
                    "INSERT INTO post (body, timestamp, user_id) "
                    "VALUES ('legacy post', '2023-01-01 00:00:00', 1)"))
                conn.execute(sa.text(
                    "INSERT INTO favorites (user_id, post_id) VALUES (1, 1)"))
        finally:
            engine.dispose()

        flask_migrate.upgrade(directory=self.migrations_dir)

        engine = self._engine()
        try:
            with engine.connect() as conn:
                rows = conn.execute(sa.text(
                    "SELECT user_id, post_id, favorited_at "
                    "FROM favorites")).fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0][0], rows[0][1]), (1, 1))
            self.assertIsNotNone(rows[0][2])
            self.assertEqual(str(rows[0][2]).split(' ')[0], '2023-12-06')
        finally:
            engine.dispose()

        inspector = self._inspect()
        self.assertEqual(
            sorted((fk['constrained_columns'][0], fk['referred_table'])
                   for fk in inspector.get_foreign_keys('favorites')),
            [('post_id', 'post'), ('user_id', 'user')])

        # Downgrading keeps the association but drops the timestamp artifact.
        flask_migrate.downgrade(directory=self.migrations_dir,
                                revision='9f1c2d3e4a5b')
        engine = self._engine()
        try:
            with engine.connect() as conn:
                self.assertEqual(
                    conn.execute(sa.text(
                        "SELECT user_id, post_id FROM favorites"))
                    .fetchall(), [(1, 1)])
        finally:
            engine.dispose()
        self.assertNotIn('favorited_at', {c['name'] for c in
                                          self._inspect().get_columns(
                                              'favorites')})


if __name__ == '__main__':
    unittest.main(verbosity=2)
