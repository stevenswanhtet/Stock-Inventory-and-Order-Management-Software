from ecl_inventory.live import app_url, normalise_url


def test_normalise_cloud_url():
    assert normalise_url("postgresql://doadmin:p@db.example.com:25060/ecl_inventory") == \
        "postgresql+psycopg://doadmin:p@db.example.com:25060/ecl_inventory?sslmode=require"
    assert normalise_url("postgres://u:p@h/d?sslmode=verify-full") == \
        "postgresql+psycopg://u:p@h/d?sslmode=verify-full"


def test_app_url_swaps_login_and_escapes_password():
    owner = "postgresql+psycopg://doadmin:secret@db.example.com:25060/ecl_inventory?sslmode=require"
    assert app_url(owner, "a/b@c") == \
        "postgresql+psycopg://ecl_app:a%2Fb%40c@db.example.com:25060/ecl_inventory?sslmode=require"
