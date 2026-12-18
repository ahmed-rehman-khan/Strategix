import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("ANALYSE_ON_SAVE", "0")  # tests call the analysis endpoint explicitly
