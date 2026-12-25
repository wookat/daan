def test_health_contract(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert "rev" in body


def test_app_version_and_download_redirect(client):
    r = client.get("/api/app/version")
    assert r.status_code == 200
    body = r.json()
    android = body["android"]
    assert android["version"] == "1.1.0"
    assert android["version_code"] == 10100
    assert android["download_url"].startswith("https://daan-dl.zalize.com/")
    assert android["download_url"].endswith(".apk")

    dl = client.get("/download/android", follow_redirects=False)
    assert dl.status_code == 302
    assert dl.headers["location"] == android["download_url"]
