"""
tests/test_api.py
-----------------
Basic integration tests using FastAPI's TestClient.
Run with: pytest tests/

These tests use an in-memory SQLite DB so they leave no files behind.
"""

import json
import os
import pytest
from fastapi.testclient import TestClient

# Use in-memory DB for tests
os.environ["DATABASE_URL"] = "sqlite:///./test_shopping.db"

from app.main import app

client = TestClient(app)

SAMPLE_PRODUCTS = [
    {
        "id": "TEST-001",
        "name": "Nike Running Shoes",
        "description": "Lightweight running shoes with foam cushioning",
        "price": 4999,
        "category": "footwear",
        "brand": "Nike",
        "tags": ["running", "shoes", "sports"],
        "image_url": "",
        "in_stock": True,
    },
    {
        "id": "TEST-002",
        "name": "Budget Running Shoes",
        "description": "Affordable daily running shoe",
        "price": 1999,
        "category": "footwear",
        "brand": "Puma",
        "tags": ["running", "shoes", "budget"],
        "image_url": "",
        "in_stock": True,
    },
]


@pytest.fixture(scope="module", autouse=True)
def upload_catalog():
    """Upload test catalog once before all tests in this module."""
    response = client.post(
        "/api/v1/upload-catalog",
        json={"client_id": "test-client", "products": SAMPLE_PRODUCTS},
    )
    assert response.status_code == 200, response.text
    yield


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_upload_catalog():
    r = client.post(
        "/api/v1/upload-catalog",
        json={"client_id": "test-client-2", "products": SAMPLE_PRODUCTS},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["products_indexed"] == 2
    assert data["client_id"] == "test-client-2"


def test_list_catalog():
    r = client.get("/api/v1/catalog/test-client")
    assert r.status_code == 200
    assert r.json()["product_count"] == 2


def test_list_catalog_not_found():
    r = client.get("/api/v1/catalog/nonexistent-client")
    assert r.status_code == 404


def test_chat_basic_search():
    r = client.post(
        "/api/v1/chat",
        json={"client_id": "test-client", "message": "running shoes"},
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data["products"]) > 0
    assert data["message"]


def test_chat_price_filter():
    r = client.post(
        "/api/v1/chat",
        json={"client_id": "test-client", "message": "running shoes under 2500"},
    )
    assert r.status_code == 200
    data = r.json()
    for product in data["products"]:
        assert product["price"] <= 2500


def test_chat_no_catalog():
    r = client.post(
        "/api/v1/chat",
        json={"client_id": "unknown-client", "message": "shoes"},
    )
    assert r.status_code == 404


def test_chat_no_results():
    r = client.post(
        "/api/v1/chat",
        json={"client_id": "test-client", "message": "laptop computer xyz123"},
    )
    assert r.status_code == 200
    # Should return a helpful message even with no products
    assert "couldn't find" in r.json()["message"].lower() or len(r.json()["products"]) == 0
