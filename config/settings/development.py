from .base import *

DEBUG = env.bool("DJANGO_DEBUG", default=True)

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
