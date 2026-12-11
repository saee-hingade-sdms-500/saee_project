"""Runs before any test module is imported: point the app at a throwaway
database so tests never touch the real demo data."""
import os
import tempfile

os.environ["RESTO_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
