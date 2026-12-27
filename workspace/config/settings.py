import os
SECRET_KEY=os.environ.get("SECRET_KEY","dev-only-change-me")
DEBUG=False
ALLOWED_HOSTS=["*"]
INSTALLED_APPS=["django.contrib.contenttypes","django.contrib.auth","booking"]
MIDDLEWARE=[]
ROOT_URLCONF="config.urls"
USE_TZ=True
TIME_ZONE="UTC"
DEFAULT_AUTO_FIELD="django.db.models.BigAutoField"
MIGRATION_MODULES={"booking":None,"contenttypes":None,"auth":None}
if os.environ.get("POSTGRES_HOST"):
    DATABASES={"default":{"ENGINE":"django.db.backends.postgresql","NAME":os.environ.get("POSTGRES_DB","booking"),"USER":os.environ.get("POSTGRES_USER","booking"),"PASSWORD":os.environ.get("POSTGRES_PASSWORD","booking"),"HOST":os.environ["POSTGRES_HOST"],"PORT":os.environ.get("POSTGRES_PORT","5432")}}
else:
    DATABASES={"default":{"ENGINE":"django.db.backends.sqlite3","NAME":os.environ.get("SQLITE_PATH","db.sqlite3"),"OPTIONS":{"timeout":20}}}
